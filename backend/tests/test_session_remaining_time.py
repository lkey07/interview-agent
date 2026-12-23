from types import SimpleNamespace

from interview_core.config import CoreSettings
from interview_core.contracts import SessionConfig, SessionState
from interview_core.service import CoreService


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
