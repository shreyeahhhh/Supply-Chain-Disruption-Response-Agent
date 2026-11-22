from __future__ import annotations

import pytest

from config.settings import EMBEDDING_MODEL_NAME, TOP_K, SettingsError, load_settings

SENTINEL_KEY = "gsk_TEST_SENTINEL_DO_NOT_LEAK_1234567890"


def test_defaults_match_approved_plan():
    s = load_settings({})
    assert s.groq_model == "openai/gpt-oss-120b"
    assert s.groq_reasoning_effort == "low"
    assert s.max_scenario_attempts == 2
    assert s.max_manual_review_retries == 2
    assert s.max_upload_bytes == 65_536
    assert (s.chunk_size, s.chunk_overlap) == (700, 80)
    assert TOP_K == 3
    assert EMBEDDING_MODEL_NAME == "sentence-transformers/all-MiniLM-L6-v2"
    assert s.groq_api_key_configured is False


def test_groq_model_is_configurable():
    assert load_settings({"GROQ_MODEL": "openai/gpt-oss-20b"}).groq_model == "openai/gpt-oss-20b"


@pytest.mark.parametrize("provider", ["openai", "anthropic", "ollama"])
def test_only_groq_provider_is_accepted(provider):
    with pytest.raises(SettingsError, match="LLM_PROVIDER"):
        load_settings({"LLM_PROVIDER": provider})


def test_wildcard_cors_origin_is_dropped():
    s = load_settings({"SUPPLY_CHAIN_CORS_ORIGINS": "*,http://localhost:3000"})
    assert s.cors_origins == ("http://localhost:3000",)


@pytest.mark.parametrize(
    "env",
    [
        {"CHUNK_SIZE": "499"},
        {"CHUNK_SIZE": "801"},
        {"CHUNK_OVERLAP": "49"},
        {"CHUNK_OVERLAP": "101"},
        {"MAX_SCENARIO_ATTEMPTS": "0"},
        {"GROQ_REASONING_EFFORT": "extreme"},
        {"GROQ_MAX_RATE_LIMIT_WAITS": "2"},
    ],
)
def test_out_of_range_values_are_rejected(env):
    with pytest.raises(SettingsError):
        load_settings(env)


def test_api_key_never_appears_in_repr_or_public_dict():
    s = load_settings({"GROQ_API_KEY": SENTINEL_KEY})
    assert s.groq_api_key_configured is True
    assert SENTINEL_KEY not in repr(s)
    assert SENTINEL_KEY not in str(s.public_dict())
    assert s.public_dict()["groq_api_key_configured"] is True
