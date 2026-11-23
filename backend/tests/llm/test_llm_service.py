"""GroqStructuredClient: request shape, strict schema, rate-limit/timeout/error handling, budgets, secrecy."""

from __future__ import annotations

import logging

import groq
import pytest

from models.llm_schemas import ProposalContext, build_wire_schema
from services.errors import ContextBudgetExceeded, ModelOutputError, ModelProviderError
from services.llm_service import GroqStructuredClient, estimate_prompt_tokens, parse_duration_s, rate_headers
from tests.llm.conftest import REQ, SENTINEL_KEY, FakeGroq, Payloads, headers, ok, rate_limited, status_error

SCHEMA = build_wire_schema(ProposalContext(("SUP-BRIGHTON", "SUP-CALDERA"), "ITEM-VALVE-200",
                                           ("LOG-AIR-01", "LOG-ROAD-01"), ("c1", "c2"), True))
MESSAGES = [{"role": "system", "content": "rules"}, {"role": "user", "content": "case"}]


def client(settings, clock, script):
    fake = FakeGroq(script)
    return GroqStructuredClient(settings, client=fake, sleep=clock.sleep, clock=clock), fake


def call(c, clock, budget=45.0):
    return c.complete_json(MESSAGES, SCHEMA, schema_name="ScenarioProposalSet", deadline=clock() + budget)


def test_real_sdk_client_has_retries_disabled(settings):
    real = GroqStructuredClient(settings)
    assert real._client.max_retries == 0
    assert real.model == "openai/gpt-oss-120b"


def test_request_uses_strict_json_schema_and_configured_model(settings, clock):
    c, fake = client(settings, clock, [ok(Payloads.valid)])
    result = call(c, clock)
    sent = fake.calls[0]
    assert sent["model"] == "openai/gpt-oss-120b"
    assert sent["response_format"] == {"type": "json_schema",
                                       "json_schema": {"name": "ScenarioProposalSet", "schema": SCHEMA, "strict": True}}
    assert sent["reasoning_effort"] == "low" and sent["temperature"] == 0
    assert sent["max_completion_tokens"] == settings.groq_max_completion_tokens
    assert sent["timeout"] <= settings.groq_timeout_s
    assert result.parsed == Payloads.valid and result.model == "openai/gpt-oss-120b"
    assert (result.prompt_tokens, result.completion_tokens) == (3500, 1200)
    assert "authorization" not in result.rate_limit_headers and "content-type" not in result.rate_limit_headers
    assert result.rate_limit_headers["x-ratelimit-limit-tokens"] == "8000"


def test_429_with_retry_after_inside_budget_waits_once_then_succeeds(settings, clock):
    c, fake = client(settings, clock, [rate_limited(**{"retry-after": "5"}), ok(Payloads.valid)])
    result = call(c, clock)
    assert clock.sleeps == [5.0] and len(fake.calls) == 2
    assert (result.rate_limit_429_count, result.rate_limit_wait_ms) == (1, 5000)


def test_429_wait_beyond_budget_is_not_retried(settings, clock):
    c, fake = client(settings, clock, [rate_limited(**{"retry-after": "60"})])
    with pytest.raises(ModelProviderError) as exc:
        call(c, clock)
    assert exc.value.kind == "rate_limited" and exc.value.manual_review_reason == "rate_limited"
    assert clock.sleeps == [] and len(fake.calls) == 1
    assert exc.value.diagnostics["retry_wait_s"] == 60.0


def test_429_uses_reset_header_when_no_retry_after(settings, clock):
    c, _ = client(settings, clock, [rate_limited(**{"x-ratelimit-reset-tokens": "7.5s"}), ok(Payloads.valid)])
    call(c, clock)
    assert clock.sleeps == [7.5]


def test_429_without_any_timing_information_is_not_retried(settings, clock):
    c, fake = client(settings, clock, [rate_limited()])
    with pytest.raises(ModelProviderError, match="no retry-after"):
        call(c, clock)
    assert len(fake.calls) == 1 and clock.sleeps == []


def test_second_429_exhausts_the_single_wait(settings, clock):
    c, fake = client(settings, clock, [rate_limited(**{"retry-after": "2"}), rate_limited(**{"retry-after": "2"})])
    with pytest.raises(ModelProviderError, match="retry budget exhausted"):
        call(c, clock)
    assert clock.sleeps == [2.0] and len(fake.calls) == 2


@pytest.mark.parametrize(("error", "kind"), [
    (groq.APITimeoutError(request=REQ), "timeout"),
    (status_error(groq.AuthenticationError, 401), "auth"),
    (status_error(groq.PermissionDeniedError, 403), "auth"),
    (status_error(groq.InternalServerError, 500), "provider_error"),
    (groq.APIConnectionError(request=REQ), "provider_error"),
    (status_error(groq.BadRequestError, 400, "model does not support this parameter"), "provider_error"),
])
def test_provider_errors_are_typed_and_never_retried(settings, clock, error, kind):
    c, fake = client(settings, clock, [error])
    with pytest.raises(ModelProviderError) as exc:
        call(c, clock)
    assert exc.value.kind == kind and exc.value.manual_review_reason == "provider_error"
    assert len(fake.calls) == 1 and clock.sleeps == []


def test_json_validate_failed_is_an_output_error(settings, clock):
    c, _ = client(settings, clock, [status_error(groq.BadRequestError, 400, "json_validate_failed: schema mismatch")])
    with pytest.raises(ModelOutputError) as exc:
        call(c, clock)
    assert exc.value.manual_review_reason == "model_output_invalid"


def test_non_json_content_is_an_output_error(settings, clock):
    c, _ = client(settings, clock, [ok(None, raw_content="{not json")])
    with pytest.raises(ModelOutputError, match="not valid JSON"):
        call(c, clock)


def test_prompt_over_budget_is_never_sent(settings, clock):
    c, fake = client(settings, clock, [])
    huge = [{"role": "user", "content": "x" * (settings.groq_max_prompt_tokens * 3)}]
    with pytest.raises(ContextBudgetExceeded) as exc:
        c.complete_json(huge, SCHEMA, schema_name="S", deadline=clock() + 45)
    assert fake.calls == [] and exc.value.manual_review_reason == "context_budget_exceeded"


def test_exhausted_time_budget_sends_nothing(settings, clock):
    c, fake = client(settings, clock, [])
    with pytest.raises(ModelProviderError) as exc:
        call(c, clock, budget=0.5)
    assert exc.value.kind == "timeout" and fake.calls == []


def test_preflight_waits_for_token_window_reset_when_it_fits(settings, clock):
    c, fake = client(settings, clock, [ok(Payloads.valid)])
    c.last_rate_headers = {"x-ratelimit-remaining-tokens": "100", "x-ratelimit-reset-tokens": "20s"}
    result = call(c, clock)
    assert clock.sleeps == [20.0] and len(fake.calls) == 1 and result.rate_limit_wait_ms == 20000


def test_preflight_waits_only_for_the_token_deficit_when_limit_is_known(settings, clock):
    c, fake = client(settings, clock, [ok(Payloads.valid)])
    # window 8000, 2000 left, 60s to full; request needs estimate + max_completion_tokens
    c.last_rate_headers = {"x-ratelimit-limit-tokens": "8000", "x-ratelimit-remaining-tokens": "2000",
                           "x-ratelimit-reset-tokens": "60s"}
    result = call(c, clock)
    assert len(clock.sleeps) == 1 and 0 < clock.sleeps[0] < 60.0 and len(fake.calls) == 1
    assert result.rate_limit_wait_ms == int(clock.sleeps[0] * 1000)


def test_preflight_refuses_when_reset_does_not_fit(settings, clock):
    c, fake = client(settings, clock, [])
    c.last_rate_headers = {"x-ratelimit-remaining-tokens": "100", "x-ratelimit-reset-tokens": "59s"}
    with pytest.raises(ModelProviderError) as exc:
        call(c, clock)
    assert exc.value.kind == "rate_limited" and fake.calls == [] and clock.sleeps == []


def test_api_key_never_appears_in_errors_or_logs(settings, clock, caplog):
    caplog.set_level(logging.DEBUG)
    c, _ = client(settings, clock, [status_error(groq.BadRequestError, 400, f"bad key {SENTINEL_KEY}"),
                                    ok(Payloads.valid)])
    with pytest.raises(ModelProviderError) as exc:
        call(c, clock)
    assert SENTINEL_KEY not in str(exc.value)
    call(c, clock)
    assert SENTINEL_KEY not in caplog.text


def test_missing_key_is_reported_without_a_call(tmp_path):
    from config.settings import load_settings

    with pytest.raises(ModelProviderError) as exc:
        GroqStructuredClient(load_settings({"SUPPLY_CHAIN_STORAGE_DIR": str(tmp_path)}))
    assert exc.value.kind == "auth"


@pytest.mark.parametrize(("text", "seconds"), [("7.66s", 7.66), ("1m3.2s", 63.2), ("2m0s", 120.0), ("450ms", 0.45),
                                               ("12", 12.0), ("1h1m", 3660.0), ("", None), ("soon", None),
                                               (None, None)])
def test_duration_parsing(text, seconds):
    assert parse_duration_s(text) == pytest.approx(seconds) if seconds is not None else parse_duration_s(text) is None


def test_rate_header_filter_keeps_only_rate_limit_keys():
    assert set(rate_headers(headers(**{"retry-after": "3"}))) == {
        "x-ratelimit-limit-tokens", "x-ratelimit-remaining-tokens", "x-ratelimit-reset-tokens",
        "x-ratelimit-limit-requests", "x-ratelimit-remaining-requests", "x-ratelimit-reset-requests", "retry-after"}


def test_estimate_is_conservative_against_live_sample():
    # Live T7 sample: 3,499 Groq prompt tokens for a prompt whose estimate was 4,079 (report §4).
    msgs = [{"role": "user", "content": "a" * 10_000}]
    assert estimate_prompt_tokens(msgs, {}) >= 10_000 / 2.86
