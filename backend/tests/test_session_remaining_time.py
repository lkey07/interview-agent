import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace

import httpx

from interview_app.adapters.identity.local import LocalIdentity, LocalPrivacy
from interview_app.main import create_application
from interview_core.config import CoreSettings
from interview_core.contracts import (
    Question,
    Scenario,
    Section,
    SessionConfig,
    SessionState,
)
from interview_core.errors import CoreError
from interview_core.service import CoreService
from interview_core.telemetry import MemoryTraceSink


def test_session_view_counts_down_only_while_active():
    clock = SimpleNamespace(now=lambda: 150.0)
    service = CoreService(CoreSettings(mode="demo"), SimpleNamespace(clock=clock))
    state = SessionState(
        session_id="session",
        owner_id="owner",
        config=SessionConfig(
            cv_id="cv", jd_id="jd", role="Backend Engineer", level="junior",
            duration_min=5, consent_ref="consent",
        ),
        status="ACTIVE",
        elapsed_seconds=15,
        active_since=130.0,
    )

    assert service.view(state).remaining_seconds == 265

    state.status = "PAUSED"
    state.elapsed_seconds = 35
    state.active_since = None
    assert service.view(state).remaining_seconds == 265


class _MutableClock:
    def __init__(self, now: float = 1_700_000_000.0) -> None:
        self.current = now

    def now(self) -> float:
        return self.current


class _InMemoryStore:
    demo_only = False

    def __init__(self) -> None:
        self.sessions: dict[str, SessionState] = {}
        self.receipts: dict[tuple[str, str], object] = {}

    async def get_owned(self, session_id: str, owner_id: str) -> SessionState:
        state = self.sessions.get(session_id)
        if state is None or state.owner_id != owner_id:
            raise CoreError("SESSION_NOT_FOUND", status=404)
        return state.model_copy(deep=True)

    @asynccontextmanager
    async def operation(self, owner_id: str, session_id: str | None, action: str, key: str, fp: str, expected_rev: int | None):
        cached = self.receipts.get((owner_id, key))
        if cached is not None:
            yield SimpleNamespace(cached_result=cached, state=None, operation_id="op-cached")
            return
        state = None
        if session_id is not None:
            state = await self.get_owned(session_id, owner_id)
            if expected_rev is not None and state.revision != expected_rev:
                raise CoreError("REVISION_CONFLICT", status=409)

        async def commit(new_state: SessionState, result):
            self.sessions[new_state.session_id] = new_state.model_copy(deep=True)
            self.receipts[(owner_id, key)] = result

        yield SimpleNamespace(
            cached_result=None,
            state=state,
            base_revision=state.revision if state else 0,
            operation_id="op-1",
            commit=commit,
        )


def test_resume_link_ttl_ownership_and_rejection_logging():
    clock = _MutableClock(1_700_000_000.0)
    identity = LocalIdentity()
    privacy = LocalPrivacy(identity)
    store = _InMemoryStore()
    trace = MemoryTraceSink()

    owner_issued = identity.issue_for("cand-owner", ttl_seconds=7 * 86400)
    other_issued = identity.issue_for("cand-other", ttl_seconds=7 * 86400)
    session_id = "sess-resume-1"
    store.sessions[session_id] = SessionState(
        session_id=session_id,
        owner_id="cand-owner",
        config=SessionConfig(
            cv_id="cv",
            jd_id="jd",
            role="Backend Engineer",
            level="junior",
            duration_min=30,
            consent_ref=str(owner_issued["consent_ref"]),
        ),
        status="PAUSED",
        revision=3,
        elapsed_seconds=120,
        scenario=Scenario(
            role="Backend Engineer",
            level="junior",
            duration_min=30,
            sections=[
                Section(
                    competency_id="BEJ-API",
                    time_budget_min=30,
                    questions=[
                        Question(
                            question_id="Q1",
                            competency_id="BEJ-API",
                            source="manual",
                            text="Explain REST.",
                        )
                    ],
                )
            ],
        ),
        question_index=0,
        pending_question="Explain REST.",
    )

    app = create_application(
        store=store,
        identity=identity,
        privacy=privacy,
        clock=clock,
        trace=trace,
        settings=CoreSettings(mode="demo"),
    )

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            issued = await client.post(
                f"/api/v1/sessions/{session_id}/resume-link",
                headers={"Authorization": f"Bearer {owner_issued['token']}"},
            )
            assert issued.status_code == 200
            link_data = issued.json()
            assert link_data["ttl_seconds"] == 86400
            token = link_data["resume_token"]

            # 1. Wrong candidate attempting to use owner's resume link -> 403 + logged
            wrong = await client.post(
                f"/api/v1/sessions/{session_id}/resume-via-link",
                headers={"Authorization": f"Bearer {other_issued['token']}"},
                json={"resume_token": token, "expected_revision": 3},
            )
            assert wrong.status_code == 403
            assert wrong.json()["code"] == "RESUME_LINK_FORBIDDEN"

            # 2. Tampered token -> 403 + logged
            tampered = await client.post(
                f"/api/v1/sessions/{session_id}/resume-via-link",
                headers={"Authorization": f"Bearer {owner_issued['token']}"},
                json={"resume_token": token[:-4] + "0000", "expected_revision": 3},
            )
            assert tampered.status_code == 403
            assert tampered.json()["code"] == "RESUME_LINK_INVALID"

            # 3. Valid link before 24h expiry -> resumes session
            ok = await client.post(
                f"/api/v1/sessions/{session_id}/resume-via-link",
                headers={"Authorization": f"Bearer {owner_issued['token']}"},
                json={"resume_token": token, "expected_revision": 3},
            )
            assert ok.status_code == 200
            assert ok.json()["status"] == "ACTIVE"

            # 4. Expired link (>24h) -> 410 + logged
            clock.current += 25 * 3600
            expired = await client.post(
                f"/api/v1/sessions/{session_id}/resume-via-link",
                headers={"Authorization": f"Bearer {owner_issued['token']}"},
                json={"resume_token": token, "expected_revision": 4},
            )
            assert expired.status_code == 410
            assert expired.json()["code"] == "RESUME_LINK_EXPIRED"

            rejected_events = [e for e in trace.events if e.name == "resume_link_rejected"]
            assert [e.error for e in rejected_events] == [
                "RESUME_LINK_FORBIDDEN",
                "RESUME_LINK_INVALID",
                "RESUME_LINK_EXPIRED",
            ]

    asyncio.run(run())
