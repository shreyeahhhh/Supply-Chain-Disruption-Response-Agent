# NEXUS: judge evaluation (27 Nov 2026)

**Basis:** BRD v1.3 (`Supply_Chain_Disruption_Response_Agent_BRD5.pdf`). Its §12 weights are the only official criteria available; the scores below are my mapping onto them, not an official TCS score. Earlier evaluations (25 Nov) are the comparison point.

**Evidence gathered today:**
- **Tests:** backend 904 passed (default suite), 37 passed (integration: real MiniLM, FAISS, PyMuPDF, restart-and-resume subprocess), live Recovery Advisor test passed; frontend 158 passed, typecheck and build clean.
- **Live runs:** official dataset reloaded through the real workflow; WALK-102 recovery analysis (assessed in 4.2 s, cited, no re-ask).
- **Not re-run today:** the Postman collection (56 requests) since its last update, and the other `live_llm` tests.

---

## 1. Verdict

| | 25 Nov | Today |
|---|---|---|
| BRD-weighted score (my mapping) | ≈ 84 / 100 | **≈ 88 / 100** |
| Weighted BRD compliance (40 requirements) | 92–95% | **95.1%** (strict: 85%) |
| Mandatory items missing | Postman, documentation | **None** |

**In one sentence:** a governed, verifiable agentic RAG system whose engineering is clearly above the typical submission. The remaining question a judge will ask is still "how much does the AI actually reason?", and the Recovery Advisor now gives a good answer to part of it.

---

## 2. BRD compliance, requirement by requirement

**Statuses:** F = implemented and verified · PV = implemented, partly verified · P = partial · M = missing.

| # | Requirement (BRD §) | Status | Evidence |
|---|---|---|---|
| 1 | Signal intake: type, size, schema; invalid → controlled error (5.2) | F | 422 for `.txt`, malformed JSON, > 64 KB, unknown supplier, extra fields; rejected signals recorded as failed runs |
| 2 | Supplier context; flag missing/inconsistent data (5.2) | PV | `graph/nodes/supplier_context.py`; the flagging branch is covered by `tests/graph/test_supplier_context.py`, not seen live |
| 3 | Up to three approved documents; PyMuPDF; pandas for structured data (5, 8) | F | 3 PDFs indexed today; CSV master data via pandas |
| 4 | Chunking 500–800 / 50–100 (15) | F | 700 / 80; 15 chunks |
| 5 | Embeddings + one vector store (5, 8, 15) | F | all-MiniLM-L6-v2 (fixed), FAISS `IndexFlatIP` |
| 6 | Top-3 per query with source metadata (5.2) | F | `TOP_K = 3`; document, version, page, section, chunk and score stored and shown |
| 7 | Stale/missing evidence flagged → manual review (5.2, 13) | F | `stale_source`, `not_evidenced`, `insufficient_evidence` routes; DEMO-006 fixture |
| 8 | Not Evidenced / Insufficient Evidence handling (5) | F | Workflow reasons; Q&A statuses (warranty question → Not Evidenced) |
| 9 | ≥ 2 scenarios with actions, cost, lead time, risk, assumptions, trade-offs, references (5.1, 5.2) | F | Live runs: 2–4 plans; figures from `scenario_calculator.py` |
| 10 | Model output schema-validated before storage/display (7) | F | Strict JSON schema with per-run enums, re-validated in Python; invalid → `model_output_invalid` |
| 11 | Four deterministic checks with input, threshold, pass/fail per check per scenario (5.1, 5.2) | F | `constraint_service.py`, fail closed; observed and threshold persisted |
| 12 | Feasible = all checks pass AND evidence-supported (5.1) | F | Python, API and a database trigger |
| 13 | < 2 feasible → regenerate or manual review (5.2, 6) | F | Live today: DEMO-003/004 redrafted then `insufficient_feasible_scenarios` |
| 14 | Ranked comparison with rationale, no selection (5.2) | F | 0.4 / 0.3 / 0.3; DB check forbids "selected" in the ranking |
| 15 | Predefined LangGraph with the 8 nodes, typed shared state (5, 15) | F | `build_graph`; static `EDGES`; no dynamic agents |
| 16 | Conditional routing and exception paths (5) | F | Unknown route → `controlled_error`; routing never reads model text |
| 17 | Human-review interrupt; resume only after a decision (5.2) | F | `interrupt()`; restart-and-resume integration test passed today |
| 18 | No selection without approval (5.1, 13) | F | 403/409/422 probes; DB trigger |
| 19 | Rejection → regeneration or manual review (5.2, 13) | F | `manager_rejected` route; Postman folder 6 |
| 20 | Request changes → regeneration or manual review (5.2, 13) | PV | Both branches tested (`test_request_changes_regenerates_with_comments_then_exhausts_the_budget`); only the budget-exhausted branch was seen live |
| 21 | Manual review by the manager: retry or close; reason, reviewer, timestamp; nothing selected or reported meanwhile (6, 13) | F | Recorded decisions; report 404 during review; DB trigger |
| 22 | Domain Expert consulted in manual review (4, 6) | F | Consultation endpoint and expert workspace |
| 23 | Persist evidence, node status, validation, decision, model/embedding config, timestamps (5, 9) | F | 30 tables, append-only triggers, per-run configuration |
| 24 | Report only after approval, with scenario, citations, validation, decision (5.2) | F | 404 before approval; full report after |
| 25 | Every material recommendation evidence-backed (7) | F | Per-claim evidence checks with permission tags and severity rules |
| 26 | Untrusted content cannot change instructions or workflow (7) | PV | Delimited untrusted blocks, strict enums, text-independent routing, an injection fixture; **no adversarial evaluation set** |
| 27 | Graph cannot bypass validation or human review (7) | F | Static edge table plus DB triggers |
| 28 | API keys only in backend env (7) | F | `SecretStr`; never in responses, logs or commits (scanned before every commit) |
| 29 | Synthetic data only (7) | F | All data and documents labelled synthetic |
| 30 | Least-privilege access with roles (9, 10) | **P** | Roles enforced on every route, but identity is an **unauthenticated header** |
| 31 | Administrator manages users, configuration, model settings (4) | **P** | Read-only System Health; users from CSV, configuration from `.env` |
| 32 | Domain Expert approves reference knowledge and rules (4) | **P** | Approval exists as manifest metadata used by ingestion; no in-product approval workflow |
| 33 | Plan within 60 s (10, 13) | F | Today: DEMO-001 reached approval in **18.7 s** on a freshly started backend; earlier runs 7–45 s. Further-review cases 45–50 s |
| 34 | Invalid input and model/retrieval failure without crashing (10) | F | Today: a network failure (DEMO-002) and a token-window shortfall (DEMO-005) both stopped safely in manual review |
| 35 | Explainability (10) | F | Evidence drawer, per-check values, decision record, report, Activity History |
| 36 | Mandatory stack incl. Pytest **and Postman** (8) | F | `backend/postman/` (56 requests, 8 folders) |
| 37 | Required test categories (11) | F | All present and passing |
| 38 | Source deliverables incl. DB script and `.env.example` (11) | F | Migrations 0001–0004; placeholder `.env.example` |
| 39 | Documentation: README, architecture, RAG flow, graph flow, schema, setup, assumptions, limitations (11) | F | `README.md`, `ARCHITECTURE.md` (system, state, sequence and ER diagrams) |
| 40 | Demonstration (11) | F | Walkthrough environment, script, checklist, recovery plan |

**Compliance:** 34 F, 3 PV, 3 P, 0 M → (34 + 3 × 0.85 + 3 × 0.5) ÷ 40 = **95.1%**; strictly fully verified 34 / 40 = 85%.

**Nothing mandatory in the workflow is missing.** The three partial items are stakeholder-administration duties (authentication, user/config management, knowledge approval) that the MVP deliberately leaves to seed files and governed ingestion; they are disclosed in the README.

---

## 3. Scores on the BRD §12 weights (my mapping)

| Area | Weight | Score | Why |
|---|---|---|---|
| RAG pipeline and evidence retrieval | 25 | **20** | Governed retrieval is excellent (validity dates, versions, permission tags, severity conditions, citations). Held back by a tiny self-authored corpus (15 chunks), no held-out evaluation, no reranking or hybrid search (both optional) |
| Agentic AI with LangGraph | 20 | **18.5** | Typed state, static fail-closed routing, two interrupts, checkpointed resume after restart, bounded loops. Deliberately not autonomous, as the BRD requires |
| Core functional workflow | 15 | **14** | Complete input-to-report path with every branch; duplicate protection; Recovery Advisor for dead ends |
| Evidence-grounded domain output | 15 | **13.5** | Per-claim evidence, exact figures, cited policy reasoning in recovery analyses. Risk model is simple (static ratings) |
| Safety, privacy and human control | 10 | **8** | Triple enforcement (Python, API, DB), no selection without approval, secret hygiene. Identification without authentication |
| Testing and error handling | 10 | **9** | 904 + 37 + live tests, Postman, safe failure paths seen live today |
| Documentation and demonstration | 5 | **4.5** | README, ARCHITECTURE, walkthrough, script, guide; Postman not re-run since its last update |
| **Total** | 100 | **≈ 87.5** | |

---

## 4. Strengths a judge will notice

1. **Rules decide, people approve, the model proposes.** Feasibility is enforced three times (Python, API, database triggers), so no wording trick can make an infeasible plan approvable.
2. **Evidence is first-class.** Every action cites a usable, current, approved passage with the right permission; severity rules (air freight only for high/critical) are enforced per claim.
3. **The Recovery Advisor** turns a dead end into an answer: exact minimum changes ($41,500 instead of $30,000; 800 of 1,000 units), cited policy judgements, number guard, rule overrides, and no state change.
4. **Restart-safe human-in-the-loop:** a paused run resumes correctly after a backend restart (integration-tested).
5. **Professional product surface:** role workspaces, explanations behind "i" buttons, visual Recovery cards, an audit-grade Activity History.

## 5. Weaknesses, most important first

| # | Weakness | Impact | Smallest response |
|---|---|---|---|
| 1 | **The model's reasoning role is still narrow** in the main workflow (choosing among pre-filtered combinations) | High with AI-focused judges | Lead with the Recovery Advisor; add the feature in §6 |
| 2 | **RAG quality is not independently measured** (15 self-authored chunks, templated queries) | Medium (RAG is 25%) | A small held-out evaluation set (see §6, option B) |
| 3 | **Live demo depends on one provider's quota.** Today 2 of 5 official cases stopped safely (network error, token window) | Medium (demo risk) | Reload with 120 s pacing before the talk; keep the walkthrough as the primary environment |
| 4 | **No authentication** (spoofable `X-User-Id`) | Medium, disclosed | Say so plainly; production needs SSO in front of the same role model |
| 5 | **Stakeholder administration partial** (users/config, knowledge approval) | Low–medium | Explain governed ingestion as the approval path |
| 6 | **Simple risk model** (static ratings) | Low (forecasting is optional) | Present as transparent by design; forecasting as future work |
| 7 | **Official dataset currently inconsistent** (DEMO-002 provider error, DEMO-005 rate limited) | Low if fixed | Reset and reload once more with longer pauses |

---

## 6. The one feature I would add: the Disruption Notice Reader

**What it is.** Today a disruption enters NEXUS as a form or a JSON file. In reality it arrives as a supplier's letter or email. The Notice Reader lets a user drop in the supplier's notice (text-based PDF or pasted email); the model extracts the disruption signal, and **every extracted value is tied to the exact words in the notice that support it**. The user reviews a pre-filled form with each field's source highlighted, corrects anything, and submits it through the unchanged Signal Intake.

**Why it impresses and fits the BRD.**
- It adds a genuine language-understanding job where AI is clearly needed (unstructured → structured), answering weakness #1 more directly than any other feature.
- **BRD §5** already asks to "parse text-based PDF or structured CSV/JSON input as appropriate"; §7 requires schema validation and that untrusted content cannot change instructions. The feature exercises both visibly.
- It's a strong 60-second demo moment: drop Aurora's shutdown letter and watch the fields fill in with highlighted sources.

**How it stays safe (same pattern as the Recovery Advisor).**
1. **Strict schema with enums:** supplier and item can only be IDs from master data; severity only the four allowed values; dates and quantities typed.
2. **Span grounding verified in Python:** for every field the model returns the quoted text; Python checks the quote occurs verbatim in the notice and that the value parses from it (numbers, dates, supplier name → ID by deterministic match). A value without a verifiable quote is left blank and flagged "Not found in the notice", never guessed.
3. **Untrusted input:** the notice sits in a delimited untrusted block; injection text is ignored by construction (enums, no free routing), and an injection test notice is added.
4. **Nothing bypasses the workflow:** the result only pre-fills the form; the user confirms; Signal Intake validates exactly as today. Approved spend limit and required date are never taken from the supplier's notice (they are the buyer's decisions) unless the user enters them.

**Effort:** about 2 days (backend service, endpoint, migration-free; frontend upload with highlights; tests incl. injection and missing-field cases; one live test; script segment). No change to the graph or the BRD boundaries.

**Alternatives, if you prefer a different emphasis:**
- **B · RAG evaluation harness (best for the 25% RAG weight):** 30–40 questions written separately from the documents, labelled with the correct passages; measure context recall@3, citation precision and answer faithfulness (claim-level verification), shown on the System Health page. BRD §8 lists RAGAS/DeepEval as the optional testing extension. Credible rather than flashy.
- **C · Hybrid search with reranking:** BM25 + embeddings and a cross-encoder reranker (an optional extension in BRD §8). Improves retrieval on paper, but with 15 chunks the visible benefit is small.

**My recommendation:** build the **Notice Reader** first (visible AI depth and a memorable demo), then the **evaluation harness** if time remains (credibility on the most heavily weighted criterion).

---

## 7. Before the presentation

1. Reset and reload the official dataset with `--pace-seconds 120`, so DEMO-002 and DEMO-005 show the expected route.
2. Re-run the Postman collection against the scratch backend once (it changed since the last full run).
3. Keep the walkthrough environment as the primary demo; WALK-102's recovery analysis is prepared and assessed.
