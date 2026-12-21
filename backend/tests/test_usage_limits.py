"""Accounts and the whole app have a daily AI budget; an interview that is already running never stops."""

import asyncio
import time
from types import SimpleNamespace

import pytest
from sqlalchemy import text

from interview_app.retention import remove_expired
from interview_app.usage_limits import PER_INTERVIEW, UsageLimits
from interview_core.config import CoreSettings
from interview_core.contracts import Principal, SessionConfig
from interview_core.errors import CoreError
from interview_core.service import CoreDependencies, CoreService

ANA, BO = Principal(owner_id="ana"), Principal(owner_id="bo")
ADMIN = Principal(owner_id="root", role="admin")


def take(limits, *uses):
    """The outcome of each use: None or the error code."""
    async def one(principal, kind):
        try:
            return await limits.take(principal, kind)
        except CoreError as exc:
            assert exc.status == 429
            return exc.code

    async def run():
        return [await one(*use) for use in uses]

    return asyncio.run(run())


def age(engine, hours):
    with engine.begin() as db:
        db.execute(text("UPDATE ai_usage SET created_at = created_at - make_interval(hours => :h)"), {"h": hours})


def test_each_account_and_the_whole_app_have_a_limit_but_admins_do_not(memory_store):
    limits = UsageLimits(memory_store.engine, per_account=2, whole_app=3)
    assert take(limits, (ANA, "interview"), (ANA, "interview"), (ANA, "interview"), (BO, "interview"),
                (BO, "interview"), (ADMIN, "interview")) == [
        None, None, "ACCOUNT_LIMIT_REACHED", None, "APP_LIMIT_REACHED", None]


def test_documents_are_refused_when_no_interview_can_follow(memory_store):
    limits = UsageLimits(memory_store.engine, per_account=1, whole_app=10)
    uploads = PER_INTERVIEW["upload"]
    assert take(limits, *[(ANA, "upload")] * (uploads + 1)) == [None] * uploads + ["ACCOUNT_LIMIT_REACHED"]
    assert take(limits, (BO, "interview"), (BO, "upload"), (BO, "prepare")) == [None, "ACCOUNT_LIMIT_REACHED", None]


def test_speech_that_runs_out_tells_the_candidate_to_write(memory_store):
    limits = UsageLimits(memory_store.engine, per_account=1)
    allowed = PER_INTERVIEW["speech"]
    assert take(limits, *[(ANA, "speech")] * (allowed + 1))[-2:] == [None, "SPEECH_RATE_LIMITED"]


def test_room_returns_after_24_hours_and_the_message_says_when(memory_store):
    limits = UsageLimits(memory_store.engine, per_account=1)
    assert take(limits, (ANA, "interview")) == [None]
    age(memory_store.engine, 23)
    with pytest.raises(CoreError) as refused:
        asyncio.run(limits.take(ANA, "interview"))
    public = refused.value.public()
    assert "Có lượt mới lúc" in public["message"]
    assert 3500 < public["available_at"] - time.time() <= 3600  # For the interface in English.
    age(memory_store.engine, 2)
    assert take(limits, (ANA, "interview")) == [None]
    assert remove_expired(memory_store.engine)["usage"] == 1


def test_deleting_an_account_does_not_refill_the_app(memory_store):
    limits = UsageLimits(memory_store.engine, per_account=5, whole_app=1)
    assert take(limits, (ANA, "interview")) == [None]
    memory_store.delete_owner("ana")
    assert take(limits, (BO, "interview")) == ["APP_LIMIT_REACHED"]


def test_simultaneous_requests_cannot_share_the_last_place(memory_store):
    limits = UsageLimits(memory_store.engine, per_account=3)

    async def run():
        return await asyncio.gather(*(limits.take(ANA, "interview") for _ in range(8)), return_exceptions=True)

    assert sum(result is None for result in asyncio.run(run())) == 3


def test_zero_means_no_limit_and_the_environment_sets_both(memory_store, monkeypatch):
    assert take(UsageLimits(memory_store.engine, per_account=0, whole_app=0), *[(ANA, "interview")] * 60) == [None] * 60
    monkeypatch.setenv("INTERVIEWS_PER_ACCOUNT_PER_DAY", "0")
    monkeypatch.setenv("INTERVIEWS_PER_DAY", "")
    limits = UsageLimits.from_env(memory_store.engine)
    assert (limits.per_account, limits.whole_app) == (0, 50)


def test_a_repeated_request_counts_once_and_an_existing_session_stays_open(memory_store):
    async def allow(*_args):
        return True

    service = CoreService(CoreSettings(mode="demo"), CoreDependencies(
        store=memory_store, privacy=SimpleNamespace(check_consent=allow), clock=SimpleNamespace(now=lambda: 1.0),
        usage=UsageLimits(memory_store.engine, per_account=1)))
    config = SessionConfig(cv_id="cv", jd_id="jd", role="Backend Engineer", level="junior", consent_ref="c")

    async def run():
        first = await service.create(ANA, config, "k")
        again = await service.create(ANA, config, "k")
        with pytest.raises(CoreError, match="ACCOUNT_LIMIT_REACHED"):
            await service.create(ANA, config, "k2")
        return first, again, await service.get(ANA, first.body["session_id"])

    first, again, view = asyncio.run(run())
    assert (first.body, view.status) == (again.body, "PREPARING")
