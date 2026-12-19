import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from interview_core.config import CoreSettings
from interview_core.llm import LLMClient


@pytest.fixture(autouse=True)
def clean_chat_env(monkeypatch):
    for name in ("LLM_BASE_URL", "LLM_API_KEY", "LLM_MODEL"):
        monkeypatch.delenv(name, raising=False)


def test_blank_base_url_uses_native_gemini_with_llm_credentials(monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "")
    monkeypatch.setenv("LLM_MODEL", "chat-model")
    monkeypatch.setenv("LLM_API_KEY", "chat-key")
    sdk = Mock()
    monkeypatch.setitem(sys.modules, "langchain_google_genai", SimpleNamespace(ChatGoogleGenerativeAI=sdk))

    settings = CoreSettings.from_chat_env()
    LLMClient(settings)

    assert settings.model_id == "chat-model"
    assert sdk.call_args.kwargs["api_key"] == "chat-key"


def test_custom_chat_config_uses_matching_url_key_and_model(monkeypatch):
    monkeypatch.setenv("GEMINI_EMBEDDING_API_KEY", "embedding-key")
    monkeypatch.setenv("LLM_BASE_URL", "http://router.example/v1")
    monkeypatch.setenv("LLM_API_KEY", "router-key")
    monkeypatch.setenv("LLM_MODEL", "router-model")
    sdk = Mock()
    monkeypatch.setitem(sys.modules, "langchain_openai", SimpleNamespace(ChatOpenAI=sdk))

    settings = CoreSettings.from_chat_env()
    client = LLMClient(settings)

    assert client.provider is sdk.return_value
    assert sdk.call_args.kwargs["base_url"] == "http://router.example/v1"
    assert sdk.call_args.kwargs["api_key"] == "router-key"
    assert sdk.call_args.kwargs["model"] == "router-model"


def test_partial_chat_config_fails_without_using_google_key(monkeypatch):
    monkeypatch.setenv("GEMINI_EMBEDDING_API_KEY", "embedding-key")
    monkeypatch.setenv("LLM_BASE_URL", "http://router.example/v1")

    with pytest.raises(ValueError, match="LLM_API_KEY, LLM_MODEL"):
        CoreSettings.from_chat_env()
