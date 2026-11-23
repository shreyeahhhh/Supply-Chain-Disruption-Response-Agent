"""Groq structured-output client (T7; plan §5.1, §5.1a, §5.5a).

* One provider (Groq) and one configured model (``GROQ_MODEL``, default ``openai/gpt-oss-120b``).
  No fallback model, no response cache, no hard-coded output.
* Strict JSON Schema output: ``response_format={"type": "json_schema", "json_schema": {..., "strict": True}}``.
* The SDK's automatic retries are disabled (``max_retries=0``). A 429 is retried at most
  ``GROQ_MAX_RATE_LIMIT_WAITS`` times, only after waiting the server-indicated time
  (``retry-after`` or ``x-ratelimit-reset-*``) and only if that wait plus an expected call still
  fits the generation time budget. Otherwise the call fails as ``rate_limited``.
* Timeouts, connection failures, 5xx and auth errors are never retried here.
* A pre-flight estimate (conservative chars/2.5) refuses prompts above ``GROQ_MAX_PROMPT_TOKENS``
  before anything is sent. Prompts are never truncated.
* Implemented on the official ``groq`` SDK (pinned 1.7.0, installed with ``langchain-groq``) because
  its raw-response API exposes the rate-limit headers needed for budget-aware handling.
* The API key is never logged, returned or embedded in error messages.
"""

from __future__ import annotations

import json
import logging
import math
import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable

import groq

from config.settings import Settings
from services.errors import ContextBudgetExceeded, ModelOutputError, ModelProviderError

logger = logging.getLogger("supply_chain_agent.llm")

RATE_HEADER_PREFIXES = ("x-ratelimit-", "retry-after")
EXPECTED_CALL_S_DEFAULT = 10.0
_DURATION_RE = re.compile(r"(?:(\d+(?:\.\d+)?)h)?(?:(\d+(?:\.\d+)?)m(?!s))?(?:(\d+(?:\.\d+)?)s)?(?:(\d+(?:\.\d+)?)ms)?$")


def parse_duration_s(value: str | None) -> float | None:
    """'7.66s', '1m3.2s', '2h1m', '450ms', '12' -> seconds; None if absent or unparseable."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        return max(float(text), 0.0)
    except ValueError:
        pass
    match = _DURATION_RE.fullmatch(text)
    if not match or not any(match.groups()):
        return None
    h, m, s, ms = (float(g) if g else 0.0 for g in match.groups())
    return h * 3600 + m * 60 + s + ms / 1000


def rate_headers(headers: Any) -> dict[str, str]:
    """Only rate-limit headers (never auth or other headers)."""
    if headers is None:
        return {}
    return {k.lower(): str(v) for k, v in dict(headers).items()
            if k.lower().startswith(RATE_HEADER_PREFIXES)}


CHARS_PER_TOKEN_ESTIMATE = 2.5  # live calibration (T7): actual ~2.86 chars/token, so 2.5 over-estimates by ~14%


def estimate_prompt_tokens(messages: list[dict[str, str]], schema: dict) -> int:
    """Conservative estimate of prompt plus JSON schema tokens (calibrated against Groq usage, report §4)."""
    chars = sum(len(m["content"]) for m in messages) + len(json.dumps(schema, separators=(",", ":")))
    return math.ceil(chars / CHARS_PER_TOKEN_ESTIMATE) + 16 * len(messages)


@dataclass
class LlmCallResult:
    content: str
    parsed: Any
    model: str
    prompt_tokens: int | None
    completion_tokens: int | None
    total_tokens: int | None
    request_latency_ms: int
    total_latency_ms: int
    rate_limit_headers: dict[str, str] = field(default_factory=dict)
    rate_limit_429_count: int = 0
    rate_limit_wait_ms: int = 0
    prompt_tokens_estimate: int = 0


class GroqStructuredClient:
    def __init__(self, settings: Settings, *, client: Any = None, sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.monotonic):
        if client is None:
            if not settings.groq_api_key_configured:
                raise ModelProviderError("GROQ_API_KEY is not configured", kind="auth")
            client = groq.Groq(api_key=settings.groq_api_key.get_secret_value(), max_retries=0,
                               timeout=settings.groq_timeout_s)
        self._client = client
        self._settings = settings
        self._sleep = sleep
        self._clock = clock
        self._secret = settings.groq_api_key.get_secret_value() if settings.groq_api_key_configured else None
        self._latencies: list[float] = []
        self.last_rate_headers: dict[str, str] = {}
        self._headers_at = clock()

    @property
    def model(self) -> str:
        return self._settings.groq_model

    @property
    def expected_call_s(self) -> float:
        if not self._latencies:
            return EXPECTED_CALL_S_DEFAULT
        ordered = sorted(self._latencies)
        return ordered[len(ordered) // 2]

    def complete_json(self, messages: list[dict[str, str]], schema: dict, *, schema_name: str,
                      deadline: float) -> LlmCallResult:
        """One strict-schema completion within ``deadline`` (monotonic seconds). Raises typed errors only."""
        estimate = estimate_prompt_tokens(messages, schema)
        if estimate > self._settings.groq_max_prompt_tokens:
            raise ContextBudgetExceeded(
                f"estimated prompt {estimate} tokens exceeds GROQ_MAX_PROMPT_TOKENS="
                f"{self._settings.groq_max_prompt_tokens}; nothing was sent")
        started = self._clock()
        waits = 0
        count_429 = 0
        waited_ms = 0
        # Pre-flight against the last observed token window (avoids a predictable 429). Groq admits a request
        # against prompt + max_completion_tokens, so both are reserved. The reset time is aged by the time
        # elapsed since those headers were received. This proactive wait is separate from the single
        # post-429 retry; both are bounded by the same time budget.
        needed = estimate + self._settings.groq_max_completion_tokens
        remaining_tokens = parse_duration_s(self.last_rate_headers.get("x-ratelimit-remaining-tokens"))
        if remaining_tokens is not None and remaining_tokens < needed:
            reset = parse_duration_s(self.last_rate_headers.get("x-ratelimit-reset-tokens"))
            if reset is not None:
                reset = max(reset - (self._clock() - self._headers_at), 0.0)
                # Groq's token window refills continuously; reset-tokens is the time to a FULL window.
                # With the limit known, wait only for the deficit (linear refill), never longer than reset.
                limit = parse_duration_s(self.last_rate_headers.get("x-ratelimit-limit-tokens"))
                if limit is not None and limit > remaining_tokens:
                    reset = min(reset, reset * (needed - remaining_tokens) / (limit - remaining_tokens))
            fits = reset is not None and reset + self.expected_call_s <= deadline - started
            if not fits:
                raise ModelProviderError(
                    f"token window has {int(remaining_tokens)} tokens left, request needs ~{needed}; "
                    "reset does not fit the time budget", kind="rate_limited",
                    diagnostics={"rate_limit_headers": dict(self.last_rate_headers), "rate_limit_429_count": 0,
                                 "rate_limit_wait_ms": 0, "retry_wait_s": reset})
            if reset > 0:
                logger.warning("Token window too small (%d < %d): waiting %.2fs for reset", remaining_tokens, needed,
                               reset)
                self._sleep(reset)
                waited_ms += int(reset * 1000)
        while True:
            remaining = deadline - self._clock()
            if remaining <= 1.0:
                raise ModelProviderError("generation time budget exhausted before the request", kind="timeout",
                                         diagnostics={"rate_limit_429_count": count_429, "rate_limit_wait_ms": waited_ms})
            request_started = self._clock()
            try:
                raw = self._client.chat.completions.with_raw_response.create(
                    model=self._settings.groq_model,
                    messages=messages,
                    response_format={"type": "json_schema",
                                     "json_schema": {"name": schema_name, "schema": schema, "strict": True}},
                    reasoning_effort=self._settings.groq_reasoning_effort,
                    max_completion_tokens=self._settings.groq_max_completion_tokens,
                    temperature=0,
                    timeout=min(self._settings.groq_timeout_s, remaining),
                )
            except groq.RateLimitError as exc:
                count_429 += 1
                headers = rate_headers(getattr(exc.response, "headers", None))
                self.last_rate_headers, self._headers_at = headers, self._clock()
                wait = parse_duration_s(headers.get("retry-after"))
                if wait is None:
                    resets = [parse_duration_s(headers.get(k)) for k in
                              ("x-ratelimit-reset-tokens", "x-ratelimit-reset-requests")]
                    resets = [r for r in resets if r is not None]
                    wait = max(resets) if resets else None
                fits = wait is not None and (self._clock() - started) + wait + self.expected_call_s <= (deadline - started)
                diagnostics = {"rate_limit_headers": headers, "rate_limit_429_count": count_429,
                               "rate_limit_wait_ms": waited_ms, "retry_wait_s": wait}
                if waits < self._settings.groq_max_rate_limit_waits and fits:
                    waits += 1
                    logger.warning("Groq 429: waiting %.2fs before one retry (model=%s)", wait, self.model)
                    self._sleep(wait)
                    waited_ms += int(wait * 1000)
                    continue
                raise ModelProviderError(
                    "Groq rate limit: " + ("no retry-after information" if wait is None else
                                           f"wait {wait:.1f}s does not fit the time budget" if not fits
                                           else "retry budget exhausted"),
                    kind="rate_limited", diagnostics=diagnostics) from None
            except groq.APITimeoutError:
                raise ModelProviderError("Groq request timed out", kind="timeout") from None
            except (groq.AuthenticationError, groq.PermissionDeniedError):
                raise ModelProviderError("Groq rejected the credentials", kind="auth") from None
            except groq.BadRequestError as exc:
                text = self._scrub(str(exc))
                if "json_validate_failed" in text:
                    raise ModelOutputError("Groq could not produce schema-valid output",
                                           errors=[text[:500]]) from None
                raise ModelProviderError(f"Groq rejected the request: {text[:300]}") from None
            except groq.APIConnectionError:
                raise ModelProviderError("cannot reach Groq") from None
            except groq.APIStatusError as exc:
                raise ModelProviderError(f"Groq error HTTP {exc.status_code}") from None
            request_s = self._clock() - request_started
            self._latencies.append(request_s)
            headers = rate_headers(raw.headers)
            self.last_rate_headers, self._headers_at = headers, self._clock()
            completion = raw.parse()
            content = completion.choices[0].message.content or ""
            usage = getattr(completion, "usage", None)
            try:
                parsed = json.loads(content)
            except json.JSONDecodeError as exc:
                raise ModelOutputError("model output is not valid JSON", errors=[str(exc)],
                                       diagnostics={"content_chars": len(content)}) from None
            logger.info("Groq call ok model=%s prompt_tokens=%s completion_tokens=%s latency_ms=%d",
                        completion.model, getattr(usage, "prompt_tokens", None),
                        getattr(usage, "completion_tokens", None), int(request_s * 1000))
            return LlmCallResult(
                content=content, parsed=parsed, model=completion.model,
                prompt_tokens=getattr(usage, "prompt_tokens", None),
                completion_tokens=getattr(usage, "completion_tokens", None),
                total_tokens=getattr(usage, "total_tokens", None),
                request_latency_ms=int(request_s * 1000), total_latency_ms=int((self._clock() - started) * 1000),
                rate_limit_headers=headers, rate_limit_429_count=count_429, rate_limit_wait_ms=waited_ms,
                prompt_tokens_estimate=estimate)

    def _scrub(self, text: str) -> str:
        return text.replace(self._secret, "***") if self._secret else text
