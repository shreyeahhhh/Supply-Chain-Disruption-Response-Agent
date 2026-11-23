# T7 report: Groq integration and scenario generation

Status: complete and awaiting review. T8 and T9 have not been started.

## 1. Scope delivered

| Requirement | Where implemented | How it is verified |
|---|---|---|
| Model fixed to `openai/gpt-oss-120b` via `GROQ_MODEL`, with no fallback, no automatic switching and no hard-coded scenarios | `config/settings.py`, `services/llm_service.py` | `test_request_uses_strict_json_schema_and_configured_model`, `test_provider_failure_propagates_without_any_fallback`; live: every call reports `model = openai/gpt-oss-120b` |
| Strict JSON Schema output (`response_format.json_schema.strict = true`) | `GroqStructuredClient.complete_json` | unit tests plus 5/5 live calls returning schema-valid JSON |
| Integration with the T6 `ProposalInput` contract | `ScenarioGenerator.generate` → `validate_proposals` → `ProposalInput.from_wire` | `test_valid_output_becomes_proposal_inputs_and_t6_decides`; live: every proposal went through `validate_scenario` (T6) |
| The LLM proposes only supplier/option IDs, quantities and evidence references | wire schema from `models/llm_schemas.build_wire_schema` (T2), with no cost, lead-time, feasibility or score fields | `test_prompt_states_case_figures_but_requests_no_computed_fields` |
| T6 evidence and supplier constraints enforced at three layers | (1) only eligible IDs are offered, as schema enums; (2) Python post-validation; (3) T6 validation | see §3 |
| At least two distinct scenarios | schema `minItems 2`; `_require_distinct` | `test_invalid_output_gets_one_reask_then_succeeds` plus live (2–3 distinct per call) |
| Rate limits, timeouts, malformed output, API errors and retry budget | `llm_service.py`, typed errors in `services/errors.py` | §5 |
| Token budget: no truncation and no reduction of top-3; overflow goes to the controlled path | pre-flight estimate → `ContextBudgetExceeded` (`context_budget_exceeded`) | `test_prompt_over_budget_is_never_sent`, `test_context_budget_outcome_is_persisted` |
| The LLM never chooses the final scenario | system prompt rule plus no selection field in the schema; choice remains with T6 comparison and the T9 manager | schema inspection test, live |

## 2. Changed files

Modified:
- `backend/config/settings.py`: `GROQ_MAX_PROMPT_TOKENS` (default 6000) and `GROQ_MAX_COMPLETION_TOKENS` (default 3000), both in `public_dict`.
- `backend/services/errors.py`: `GenerationError` hierarchy (`ModelProviderError` with kind `provider_error|timeout|auth|rate_limited`; `ModelOutputError`; `ContextBudgetExceeded`; `GenerationPreconditionError`), each mapped to a manual-review reason.
- `backend/services/evidence_validator.py`: public `supporting_chunks(...)`, reusing the existing T6 `_supports` rule, so the generator offers exactly what T6 will accept.
- `backend/.env.example`: placeholders for the two new token settings (the key remains a placeholder).

New:
- `backend/services/llm_service.py`: `GroqStructuredClient` (strict schema, retry and pre-flight logic, header filtering, key scrubbing).
- `backend/services/scenario_generator.py`: eligibility filtering, prompt construction, generation with a single re-ask, distinctness check and outcome persistence (`record_generation_outcome`).
- `backend/tests/llm/conftest.py`, `test_llm_service.py`, `test_scenario_generator.py`: 65 offline tests using a scripted fake client.
- `backend/tests/live/test_groq_live.py`: 6 live tests (marker `live_llm`, excluded by default).
- `backend/scripts/benchmark_llm.py`: offline measurement comparing 120b and 20b.
- `backend/docs/t7_report.md`: this report.

No schema, migration, repository-interface or graph changes were made.

## 3. Constraint enforcement (generated proposals)

1. **Offer layer (before the call).** `ScenarioGenerator.allowed_options` offers a supplier only if it is approved, has case capacity > 0, and is either the affected supplier or covered by alternate-sourcing evidence (the contract allows SUP-BRIGHTON/SUP-CALDERA only). It offers a logistics option only with mode evidence valid at the case severity, so air is offered only for high or critical. On-hand stock is offered only with H > 0 and inventory evidence. The schema's `enum` lists contain only these IDs and the usable chunk IDs.
2. **Post-validation.** `validate_proposals` (T2) rechecks IDs, evidence references and duplicates, and `_require_distinct` rejects identical scenarios. This catches anything if the schema were bypassed (`test_air_returned_for_low_severity_is_rejected_even_if_schema_bypassed`).
3. **T6.** Every proposal is computed and judged by `validate_scenario`: four checks plus evidence. The generator never sets feasibility.
4. **Preconditions.** If retrieval is not fully evidenced (for example DEMO-006, where the evidence is stale), or no supplier or logistics option is eligible, generation is refused with `GenerationPreconditionError` and **no model call is made**. This is verified both offline and live.

## 4. Live Groq results (rotated key; model `openai/gpt-oss-120b`)

Command (from `backend/`):

```
.venv/Scripts/python.exe -m pytest -p no:cacheprovider -q -s -m live_llm tests/live/test_groq_live.py
```

Result: **6 passed in 204 s**. The final run was on 2026-11-23.

| Case | Prompt tok (est.) | Completion tok | Request latency | Scenarios | T6 result | Notes |
|---|---|---|---|---|---|---|
| Model list | – | – | – | – | – | 120b, 20b and safeguard-20b are available |
| DEMO-001 (high) | 3,499 (4,079) | 1,638 | 6.69 s | 2 | 2/2 feasible | IDs limited to BRIGHTON/CALDERA; evidence refs ⊆ usable chunks |
| DEMO-001 forced to **low** | 3,462 (4,038) | 1,467 | 4.70 s | 2 | 2/2 feasible | **no `LOG-AIR-01`** (not offered and not proposed) |
| DEMO-002 (stock impossible) | 3,499 (4,080) | 1,509 | 4.64 s | 2 | **0/2 feasible, both fail `stock`** | T6 rejects the generated proposals; `next_step(0,1,2) = REGENERATE` |
| DEMO-005 (allowlist) | 3,498 (4,079) | 1,710 | 5.39 s | 2 | 1 feasible, 1 fails `lead_time` | **no DUNMORE/EASTLAKE proposed**; at most one feasible plan, as designed in T4 |
| DEMO-006 (stale evidence) | – | – | – | – | – | precondition refusal; **no request sent** (rate headers unchanged) |

Earlier live runs in this milestone gave the same picture. For example, one low-severity run proposed `BRIGHTON 600 + on_hand 200` (800 < 1000) and T6 correctly marked it infeasible on `stock`. Across all runs: 0 schema-invalid responses, 0 re-asks needed and 0 unapproved supplier IDs.

**Structured output and parsing.** Every response parsed as JSON, passed post-validation and converted to `ProposalInput` without a re-ask.

## 5. Tokens, latency and rate limits (observed)

- **Account limits** (response headers): `x-ratelimit-limit-tokens: 8000` per minute, `x-ratelimit-limit-requests: 1000`. A single generation uses about 5,000–5,600 tokens (prompt about 3,500 plus completion 1,400–2,200, reasoning included), so **only one generation fits per minute**.
- **Request latency** 4.6–7.5 s (median about 5.4 s). The highest completion seen was 2,192 tokens, against the 3,000 cap.
- **Estimate calibration.** chars/2.5 gives estimate/actual ≈ 1.17 (4,079 vs 3,499), which errs on the safe side. tiktoken is not installed and was not added.
- **Rate-limit behaviour verified live:**
  - When the earlier pre-flight reserved prompt tokens only, the request that followed a full-window wait was rejected with a real **429**. The client did not retry blindly, reported `rate_limited`, and kept the headers in its diagnostics. This exposed that Groq admits requests against prompt **plus** `max_completion_tokens`, so the pre-flight now reserves both.
  - The pre-flight originally waited for a full window (`reset-tokens`, about 42 s), which, plus about 5 s for the call, exceeded the 45 s budget. It now waits only for the token deficit (linear refill): measured live waits were 21.4 s and 21.9 s, after which the call succeeded with **0 × 429**.
  - With only 690 tokens left, the required wait was 47.9 s, more than the remaining budget. The client **refused before sending**: `ModelProviderError(kind=rate_limited)`, which becomes the manual-review reason `rate_limited`, and diagnostics showed only `x-ratelimit-*` headers. This is the intended controlled path.
- The final live run uses **test-only pacing** (`LIVE_PACING`, 37–42 s between cases). The cases run back to back on one 8K TPM account, whereas a real run makes one generation call. Product code is unaffected by this pacing.

## 6. Failure handling (offline evidence, `tests/llm`)

| Failure | Behaviour | Test |
|---|---|---|
| 429 with `retry-after` inside the budget | waits exactly once, then retries | `test_429_with_retry_after_inside_budget_waits_once_then_succeeds` |
| 429 whose wait exceeds the budget | no retry → `rate_limited` | `test_429_wait_beyond_budget_is_not_retried` |
| 429 without `retry-after` | uses `x-ratelimit-reset-*` | `test_429_uses_reset_header_when_no_retry_after` |
| 429 with no timing information | not retried | `test_429_without_any_timing_information_is_not_retried` |
| second 429 | the single allowed wait is exhausted | `test_second_429_exhausts_the_single_wait` |
| timeout, connection, 5xx, 400, auth | typed errors, never retried, no fallback | `test_provider_errors_are_typed_and_never_retried` |
| `json_validate_failed`, or content that is not JSON | `ModelOutputError` | `test_json_validate_failed_is_an_output_error`, `test_non_json_content_is_an_output_error` |
| invalid or duplicate proposals | one re-ask with errors, then `model_output_invalid` | `test_invalid_output_gets_one_reask_then_succeeds`, `test_two_invalid_outputs_raise_model_output_error` |
| prompt over budget | nothing sent → `context_budget_exceeded` | `test_prompt_over_budget_is_never_sent` |
| time budget exhausted | nothing sent → `timeout` | `test_exhausted_time_budget_sends_nothing` |
| pre-flight token window | waits for the deficit or full reset, or refuses if it does not fit | the three `test_preflight_*` tests |
| secrets | the key never appears in errors, logs, headers or persisted rows | `test_api_key_never_appears_in_errors_or_logs`, `test_success_metrics_are_persisted_without_secrets` |
| outcome persistence | success metrics and failure reasons are written to the generation attempt | `test_failure_outcomes_are_persisted`, `test_context_budget_outcome_is_persisted` |

SDK retries are disabled (`max_retries=0`, `test_real_sdk_client_has_retries_disabled`).

## 7. Model comparison (120b vs 20b, DEMO-001)

Command: `.venv/Scripts/python.exe scripts/benchmark_llm.py --runs 3`. This is measurement only; the runtime model is unchanged.

| Model | Run | Scenarios | T6 feasible | Re-asks | Prompt / completion tok | Request latency | 429 |
|---|---|---|---|---|---|---|---|
| gpt-oss-120b | 1 | 2 | 2 | 0 | 3,499 / 1,669 | 5.22 s | 0 |
| gpt-oss-120b | 2 | 3 | 3 | 0 | 3,499 / 2,026 | 5.73 s | 0 |
| gpt-oss-120b | 3 | 2 | 2 | 0 | 3,499 / 1,625 | 4.53 s | 0 |
| gpt-oss-20b | 1 | 3 | **0** | 0 | 3,499 / 1,921 | 3.61 s | 0 |
| gpt-oss-20b | 2 | 3 | **0** | 0 | 3,499 / 1,921 | 4.83 s | 0 |
| gpt-oss-20b | 3 | 3 | 3 | 0 | 3,499 / 1,795 | 3.73 s | 0 |

**Finding.** Both models produced schema-valid output every time. 120b produced feasible proposals in 3/3 runs (7/7 scenarios). 20b is about 1.2 s faster but produced 0 feasible scenarios in 2 of 3 runs (3/9 overall) on a case where feasible plans exist. **The decision to keep `openai/gpt-oss-120b` is confirmed.** 20b is not used and is never switched to automatically. The sample is small (n=3 per model), so it indicates a trend rather than a statistical result.

## 8. Test counts and commands (run from `backend/`)

| Suite | Command | Result |
|---|---|---|
| Default (T1–T7, offline) | `.venv/Scripts/python.exe -m pytest -p no:cacheprovider -q` | **576 passed**, 34 deselected (T6: 511, plus 65 new T7 tests) |
| Integration | `.venv/Scripts/python.exe -m pytest -p no:cacheprovider -q -m integration` | **28 passed** |
| T7 offline | `.venv/Scripts/python.exe -m pytest -p no:cacheprovider -q tests/llm` | **65 passed** |
| T7 live | `.venv/Scripts/python.exe -m pytest -p no:cacheprovider -q -s -m live_llm tests/live/test_groq_live.py` | **6 passed** |

All T1–T6 tests still pass within the default and integration suites.

## 9. Deviations and notes

1. **The groq SDK is used directly instead of `ChatGroq`.** `groq` 1.7.0 is already pinned in the lock (installed with `langchain-groq`). Its `with_raw_response` exposes the rate-limit headers that the budget-aware handling needs. No new dependency was added.
2. **Token estimate.** tiktoken is unavailable, so a calibrated chars/2.5 heuristic is used, which over-estimates by about 17%.
3. **The account limit is 8,000 TPM.** This allows one generation per minute. A regeneration within the same minute (T8 `REGENERATE`) will normally go through the pre-flight wait (about 20–35 s) and still fit the 45 s budget. If not, it is routed to manual review as `rate_limited`. A higher-tier account would remove this constraint without code changes.
4. **The proactive pre-flight wait is separate from the single post-429 wait** (`GROQ_MAX_RATE_LIMIT_WAITS = 1`). Both are bounded by the same generation time budget.
5. **`GROQ_MAX_PROMPT_TOKENS` is 6000.** The current prompt is about 3,500 tokens, roughly 4,080 estimated.
6. **Eligible IDs are restricted with schema enums per run.** This is stricter than the T2 base schema; the shape is unchanged.
7. The live suite and the benchmark pace themselves between calls. This is test and tool code only.

## 10. Security

- The key lives only in the gitignored `backend/.env` (`git check-ignore` confirms this). `.env.example` contains only a placeholder.
- Logs, errors, diagnostics and persisted rows keep only `x-ratelimit-*` and `retry-after` headers. Error text is scrubbed of the key.
- A key-pattern scan of the staged diff and of the live output was run before committing (§11).

## 11. Commit

Committed as "T7: Groq structured-output integration and scenario generation" (hash: `git log -1 --format=%H -- backend/docs/t7_report.md`). Pre-commit scan: 0 matches for the key value or a `gsk_` pattern in the staged diff and the saved live/benchmark output; `backend/.env` was not staged.
