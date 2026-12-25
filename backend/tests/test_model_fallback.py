"""Another model answers when one is busy, and the application waits only when waiting can help."""

import asyncio
import time
from types import SimpleNamespace

import pytest

from interview_core import llm as llm_module
from interview_core.errors import CoreError
from interview_core.llm import Budget, LLMClient, overload_cooldown


class _Provider:
    def __init__(self, name, failures):
        self.name, self.failures, self.calls = name, list(failures), 0

    def with_structured_output(self, **_kwargs):
        return self

    async def ainvoke(self, messages, config=None):
        self.calls += 1
        if self.failures:
            raise self.failures.pop(0)
        return {"raw": None, "parsed": {"ok": self.name}, "parsing_error": None}


OVERLOADED = Exception("503 UNAVAILABLE. This model is currently experiencing high demand.")


@pytest.fixture(autouse=True)
def _fresh_cooldowns(monkeypatch):
    monkeypatch.setattr(llm_module, "_cooldown_until", {})


def test_overload_switches_to_the_fallback_model():
    primary, fallback = _Provider("primary", [OVERLOADED]), _Provider("fallback", [])
    client = LLMClient(provider=primary, fallback_providers=[fallback])
    result, model = asyncio.run(client._invoke(lambda p: p, [], Budget(max_requests=8)))
    assert result["parsed"] == {"ok": "fallback"} and model == "fallback-0"
    assert (primary.calls, fallback.calls) == (1, 1)


def gave_up_waiting():
    """What the provider answers when the model did not get to a request in time."""
    exc = Exception("504 DEADLINE_EXCEEDED")
    exc.code = 504
    return exc


def test_a_model_that_hangs_until_the_provider_ends_the_request_is_left_for_another():
    primary, fallback = _Provider("primary", [gave_up_waiting()]), _Provider("fallback", [])
    client = LLMClient(provider=primary, fallback_providers=[fallback])
    for _ in range(2):
        asyncio.run(client._invoke(lambda p: p, [], Budget(max_requests=8)))
    assert (primary.calls, fallback.calls) == (1, 2)


def test_a_hanging_model_is_asked_again_when_there_is_no_other():
    primary = _Provider("primary", [gave_up_waiting()])
    asyncio.run(LLMClient(provider=primary, retry_delay=0)._invoke(lambda p: p, [], Budget(max_requests=8)))
    assert primary.calls == 2


def test_an_overloaded_model_is_skipped_by_the_next_call():
    primary, fallback = _Provider("primary", [OVERLOADED]), _Provider("fallback", [])
    client = LLMClient(provider=primary, fallback_providers=[fallback])
    asyncio.run(client._invoke(lambda p: p, [], Budget(max_requests=8)))
    asyncio.run(client._invoke(lambda p: p, [], Budget(max_requests=8)))
    assert (primary.calls, fallback.calls) == (1, 2)


def test_budget_spent_on_an_outage_is_retryable():
    primary = _Provider("primary", [Exception("503 UNAVAILABLE")] * 5)
    client = LLMClient(provider=primary, retry_delay=0)
    with pytest.raises(CoreError) as error:
        asyncio.run(client._invoke(lambda p: p, [], Budget(max_requests=2, timeout=5)))
    assert error.value.code == "MODEL_UNAVAILABLE" and error.value.retryable


@pytest.fixture
def waits(monkeypatch):
    """The pauses the client made; time only passes during them."""
    now, made = [time.monotonic()], []

    async def sleep(seconds):
        made.extend([round(seconds)] if seconds else [])
        now[0] += seconds
    monkeypatch.setattr(llm_module, "time", SimpleNamespace(monotonic=lambda: now[0], time=time.time))
    monkeypatch.setattr(llm_module.asyncio, "sleep", sleep)
    return made


PER_MINUTE = Exception("429 RESOURCE_EXHAUSTED {'retryDelay': '37s'}")
PER_DAY = Exception("429 RESOURCE_EXHAUSTED {'retryDelay': '65767s'}")


def test_busy_models_are_asked_again_when_the_provider_says_so(waits):
    primary, fallback = _Provider("primary", [PER_MINUTE]), _Provider("fallback", [PER_DAY] * 9)
    client = LLMClient(provider=primary, fallback_providers=[fallback])
    result, _ = asyncio.run(client._invoke(lambda p: p, [], Budget(max_requests=8)))
    assert result["parsed"] == {"ok": "primary"}
    assert waits == [37] and (primary.calls, fallback.calls) == (2, 1)


@pytest.mark.parametrize("seconds, pause", [(25, 4), (240, 15)])  # An answer in the interview, and the grading.
def test_a_pause_takes_only_a_part_of_the_time_there_is(waits, seconds, pause):
    providers = [_Provider(name, [OVERLOADED]) for name in "abcd"]
    client = LLMClient(provider=providers[0], fallback_providers=providers[1:])
    asyncio.run(client._invoke(lambda p: p, [], Budget(timeout=seconds)))
    assert waits == [pause]


@pytest.mark.parametrize("limit, seconds, says_when", [(PER_DAY, 240, True), (PER_MINUTE, 25, False)])
def test_nobody_waits_for_models_that_cannot_answer_in_time(waits, limit, seconds, says_when):
    primary, fallback = _Provider("primary", [limit] * 9), _Provider("fallback", [limit] * 9)
    client = LLMClient(provider=primary, fallback_providers=[fallback])
    with pytest.raises(CoreError) as error:
        asyncio.run(client._invoke(lambda p: p, [], Budget(timeout=seconds)))
    assert error.value.code == "MODEL_UNAVAILABLE" and error.value.retryable
    assert waits == [] and (primary.calls, fallback.calls) == (1, 1)
    assert ("Có lượt mới lúc" in error.value.public()["message"]) is says_when


def test_daily_quota_cooldown_follows_the_provider_retry_delay():
    assert overload_cooldown(Exception("429 RESOURCE_EXHAUSTED {'retryDelay': '65767s'}")) == 65767
    assert overload_cooldown(Exception("503 UNAVAILABLE")) == llm_module.OVERLOAD_COOLDOWN_S


def test_thinking_level_only_for_full_gemini_3_models():
    settings = SimpleNamespace(thinking_level="low")
    assert llm_module._thinking_level(settings, "gemini-3.5-flash") == "low"
    assert llm_module._thinking_level(settings, "gemini-3.5-flash-lite") is None
    assert llm_module._thinking_level(settings, "gemini-2.5-flash") is None


def test_fallback_list_excludes_the_model_itself():
    settings = SimpleNamespace(fallback_models="a, b ,a,c")
    assert llm_module.fallback_model_ids("b", settings) == ["a", "c"]


def test_an_agent_with_its_own_model_falls_back_to_the_main_one_first(monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "main")
    monkeypatch.setenv("LLM_FALLBACK_MODELS", "spare, grader")
    assert llm_module.fallback_model_ids("grader") == ["main", "spare"]
    assert llm_module.fallback_model_ids("main") == ["spare", "grader"]
