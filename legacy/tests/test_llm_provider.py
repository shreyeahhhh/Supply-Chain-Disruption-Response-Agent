"""LLM provider selection (Groq / OpenAI) with fake chat classes - no network."""

from __future__ import annotations

import pytest

pytest.importorskip("langgraph")

import services.llm_service as agent  # noqa: E402

if not agent._LANGCHAIN_CORE_AVAILABLE:
    pytest.skip("LangChain dependencies not available", allow_module_level=True)


class FakeChat:
    def __init__(self, **kwargs):
        self.kwargs = kwargs
        self.fallbacks: list = []

    def with_fallbacks(self, fallbacks):
        self.fallbacks = fallbacks
        return self


class FakeGroq(FakeChat):
    provider = "groq"


class FakeOpenAI(FakeChat):
    provider = "openai"


@pytest.fixture(autouse=True)
def clean_env(monkeypatch):
    for name in (
        "LLM_PROVIDER",
        "GROQ_API_KEY",
        "GROQ_MODEL",
        "GROQ_FALLBACK_MODEL",
        "OPENAI_API_KEY",
        "OPENAI_MODEL",
        "OPENAI_FALLBACK_MODEL",
        "OPENAI_TEMPERATURE",
        "OPENAI_TIMEOUT",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(agent, "ChatGroq", FakeGroq)
    monkeypatch.setattr(agent, "ChatOpenAI", FakeOpenAI)
    agent.get_llm.cache_clear()
    yield
    agent.get_llm.cache_clear()


class TestProviderSelection:
    def test_explicit_openai(self, monkeypatch):
        monkeypatch.setenv("LLM_PROVIDER", "openai")
        assert agent.get_llm().provider == "openai"

    def test_explicit_groq_wins_over_openai_key(self, monkeypatch):
        monkeypatch.setenv("LLM_PROVIDER", "groq")
        monkeypatch.setenv("OPENAI_API_KEY", "x")
        assert agent.get_llm().provider == "groq"

    def test_explicit_value_is_case_insensitive(self, monkeypatch):
        monkeypatch.setenv("LLM_PROVIDER", " OpenAI ")
        assert agent.resolve_llm_provider() == "openai"

    def test_auto_detects_openai_from_key(self, monkeypatch):
        monkeypatch.setenv("OPENAI_API_KEY", "x")
        assert agent.resolve_llm_provider() == "openai"

    def test_auto_detects_groq_from_key(self, monkeypatch):
        monkeypatch.setenv("GROQ_API_KEY", "x")
        assert agent.resolve_llm_provider() == "groq"

    def test_groq_wins_when_both_keys_set(self, monkeypatch):
        monkeypatch.setenv("GROQ_API_KEY", "x")
        monkeypatch.setenv("OPENAI_API_KEY", "y")
        assert agent.resolve_llm_provider() == "groq"

    def test_defaults_to_groq_with_no_keys(self):
        assert agent.resolve_llm_provider() == "groq"

    def test_unknown_provider_is_rejected(self, monkeypatch):
        monkeypatch.setenv("LLM_PROVIDER", "grok")
        with pytest.raises(RuntimeError, match="Unsupported LLM_PROVIDER"):
            agent.get_llm()


class TestOpenAIConfig:
    def test_no_temperature_by_default(self, monkeypatch):
        monkeypatch.setenv("LLM_PROVIDER", "openai")
        llm = agent.get_llm()
        assert "temperature" not in llm.kwargs
        assert llm.kwargs["model"] == "gpt-4o-mini"
        assert llm.kwargs["timeout"] == 90.0

    def test_model_temperature_and_timeout_from_env(self, monkeypatch):
        monkeypatch.setenv("LLM_PROVIDER", "openai")
        monkeypatch.setenv("OPENAI_MODEL", "gpt-6-luna")
        monkeypatch.setenv("OPENAI_TEMPERATURE", "0")
        monkeypatch.setenv("OPENAI_TIMEOUT", "30")
        llm = agent.get_llm()
        assert llm.kwargs["model"] == "gpt-6-luna"
        assert llm.kwargs["temperature"] == 0.0
        assert llm.kwargs["timeout"] == 30.0

    def test_fallback_model_attached(self, monkeypatch):
        monkeypatch.setenv("LLM_PROVIDER", "openai")
        monkeypatch.setenv("OPENAI_FALLBACK_MODEL", "gpt-4o-mini")
        llm = agent.get_llm()
        assert [f.kwargs["model"] for f in llm.fallbacks] == ["gpt-4o-mini"]

    def test_works_without_groq_package(self, monkeypatch):
        monkeypatch.setattr(agent, "ChatGroq", None)
        monkeypatch.setenv("LLM_PROVIDER", "openai")
        assert agent.get_llm().provider == "openai"

    def test_missing_openai_package_has_clear_error(self, monkeypatch):
        monkeypatch.setattr(agent, "ChatOpenAI", None)
        monkeypatch.setenv("LLM_PROVIDER", "openai")
        with pytest.raises(RuntimeError, match="langchain-openai"):
            agent.get_llm()


class TestGroqConfig:
    def test_defaults_and_temperature_zero(self, monkeypatch):
        monkeypatch.setenv("GROQ_API_KEY", "key")
        llm = agent.get_llm()
        assert llm.kwargs["model"] == agent.DEFAULT_GROQ_MODEL
        assert llm.kwargs["temperature"] == 0
        assert llm.kwargs["api_key"] == "key"

    def test_fallback_model_attached(self, monkeypatch):
        monkeypatch.setenv("GROQ_API_KEY", "key")
        monkeypatch.setenv("GROQ_FALLBACK_MODEL", "llama-3.1-8b-instant")
        llm = agent.get_llm()
        assert [f.kwargs["model"] for f in llm.fallbacks] == ["llama-3.1-8b-instant"]

    def test_works_without_openai_package(self, monkeypatch):
        monkeypatch.setattr(agent, "ChatOpenAI", None)
        monkeypatch.setenv("GROQ_API_KEY", "key")
        assert agent.get_llm().provider == "groq"

    def test_missing_groq_package_has_clear_error(self, monkeypatch):
        monkeypatch.setattr(agent, "ChatGroq", None)
        monkeypatch.setenv("GROQ_API_KEY", "key")
        with pytest.raises(RuntimeError, match="langchain-groq"):
            agent.get_llm()
