# NEXUS: judge evaluation (27 Nov 2026, updated after the Notice Reader)

**Basis:** BRD v1.3 (`Supply_Chain_Disruption_Response_Agent_BRD5.pdf`). Its §12 weights are the only official criteria available; the scores are my mapping onto them, not an official TCS score. The earlier version of this report (commit `7ce318d`) is the comparison point.

**Evidence (latest runs, no code change since):**
- **Tests:** backend 919 passed (default suite, incl. 15 Notice Reader tests); integration 37 passed (real MiniLM, FAISS, PyMuPDF, restart-and-resume, injection fixture); live: Recovery Advisor 1 passed, Notice Reader 2 passed; frontend 163 passed; typecheck and build clean.
- **Postman:** full collection 97/97 assertions (56 requests) before the Notice Reader; folder 9 (Notice Reader) 8/8 live. The 59-request collection has not been run end to end in one pass.
- **Live product:** official dataset reloaded (DEMO-001 awaiting approval, DEMO-002–005 expected route); WALK-102 recovery analysis assessed and cited; notice read in the browser in 2.5 s.

---

## 1. Verdict

| | Morning | Now |
|---|---|---|
| BRD-weighted score (my mapping) | ≈ 87.5 / 100 | **≈ 89.5 / 100** |
| Weighted BRD compliance (40 requirements) | 95.1% | **96.3%** (strict: 92.5%) |
| Mandatory items missing | None | **None** |
| Distinct, verified model jobs | 3 (drafting, Q&A, recovery policy) | **4** (+ notice reading) |

**In one sentence:** a governed agentic RAG system where every model output is checked by code before anyone sees it; it is now clearly competitive on engineering *and* shows the model doing real language work in four places. The largest remaining gap is that nobody has *measured* how good the AI is.

---

## 2. BRD compliance

Unchanged rows are summarised; the full row-by-row evidence is in the earlier version (commit `7ce318d`).

| # | Requirement (BRD §) | Status | What changed |
|---|---|---|---|
| 1, 3–19, 21–25, 27–29, 33–40 | Workflow, RAG, checks, routing, interrupt, approval, reporting, persistence, rules, stack, tests, docs, demo | F | Still verified. §5 "parse text-based PDF … input" is now exercised for *input* too (supplier notices via PyMuPDF), not only for the knowledge pack |
| 2 | Supplier context: flag missing/inconsistent data (5.2) | **F** (was PV) | Seen live on the scratch backend: a blocking inconsistency (remaining capacity 2,500 > recorded 2,000) stopped the run at Supplier Context with no model call; a warning flag (contract not an approved document) was recorded and the case continued to approval. **Fixed during this check:** blocking flags' details were kept only in the error message; they are now also stored in the case's `data_flags` and the node event (test added) |
| 20 | Request changes → regeneration or manual review (5.2, 13) | **F** (was PV) | Seen live: the manager's change request ("prefer road freight…") was passed to the redraft (attempt 2, trigger `manager_request_changes`), which came back to approval with 2 new eligible plans. The budget-exhausted branch was seen live earlier |
| 26 | Untrusted content cannot change instructions or workflow (7) | **F** (was PV) | Now tested on three channels: an injected knowledge document (integration, real embeddings), Q&A, and supplier notices (unit and live). The Notice Reader also detects instruction-like text and rejects values quoted from it |
| 30 | Least-privilege access (9, 10) | P | Roles enforced on every route; identity is an unauthenticated header |
| 31 | Administrator manages users, configuration, model settings (4) | P | Read-only System Health; users from CSV, configuration from `.env` |
| 32 | Domain Expert approves reference knowledge and rules (4) | P | Approval via manifest metadata and governed ingestion; no in-product workflow |

**Compliance:** 37 F, 0 PV, 3 P → (37 + 3 × 0.5) ÷ 40 = **96.3%**; strictly fully verified 37 / 40 = 92.5%. The three partial items have a design awaiting approval: `docs/design/admin_and_expert.md`. **Nothing mandatory is missing.** The three partial items are administration duties the MVP deliberately leaves to seed files and governed ingestion; they are disclosed in the README.

---

## 3. Scores on the BRD §12 weights (my mapping)

| Area | Weight | Morning | Now | Why it moved |
|---|---|---|---|---|
| RAG pipeline and evidence retrieval | 25 | 20 | **20** | Unchanged: excellent governance, but a 15-chunk self-authored corpus and no independent measurement |
| Agentic AI with LangGraph | 20 | 18.5 | **18.5** | Unchanged |
| Core functional workflow | 15 | 14 | **14.5** | Realistic intake: a supplier's letter becomes a verified report in seconds |
| Evidence-grounded domain output | 15 | 13.5 | **14** | Span-grounded extraction: every intake value is tied to the source's own words |
| Safety, privacy and human control | 10 | 8 | **8.5** | Injection detection and rejection; buyer decisions can never come from a supplier's text |
| Testing and error handling | 10 | 9 | **9.5** | Injection tested on three channels; live tests for every model job; Postman green |
| Documentation and demonstration | 5 | 4.5 | **4.5** | Up to date; demo script not yet updated for the Notice Reader |
| **Total** | 100 | 87.5 | **≈ 89.5** | |

---

## 4. Strengths a judge will notice

1. **Every model output is verified by code before a person sees it.** Plans: four checks and per-claim evidence. Recovery: number guard and rule overrides. Notices: quote-or-nothing. Q&A: citations from offered passages only.
2. **The model does genuine language work in four places**, each where language understanding is actually needed: drafting plans, answering policy questions, judging policy for a calculated change, and reading a supplier's letter.
3. **Clear separation of authority.** The supplier describes; the buyer decides; the model proposes; rules decide eligibility; only a manager approves. Visible in the UI ("Your decisions", "Hypothetical options").
4. **Restart-safe human-in-the-loop** with a static, fail-closed graph.
5. **A professional, uncluttered product** with explanations behind "i" buttons, visual Recovery cards and an audit-grade Activity History.

## 5. Weaknesses, most important first

| # | Weakness | Impact | Response |
|---|---|---|---|
| 1 | **AI quality is asserted, not measured.** Retrieval "golden" cases, notices and policy judgements were all written by the same team; there is no held-out set and no published metric | High (RAG is 25%; judges ask "how accurate is it?") | The feature in §6 |
| 2 | **Small knowledge base** (3 documents, 15 chunks) | Medium | Honest framing: governance-first MVP within BRD scope |
| 3 | **One provider's quota drives demo risk** (timeouts and token limits seen today, always handled safely) | Medium | Walkthrough as the primary environment; prepared states |
| 4 | **No authentication** | Medium, disclosed | Production: SSO in front of the same role model |
| 5 | **Administration duties partial** | Low–medium | Governed ingestion as the approval path |
| 6 | ~~Demo script lacks the Notice Reader~~ | Done | Section 2 now starts from the Aurora letter (≈ 40 s), with the typed form as backup |

---

## 6. The one feature I would add next: an AI Quality Report (measured evaluation)

**What it is.** A small, honest evaluation suite and one page in the product (*System Health → AI quality*, visible to Compliance and Administrators) that shows, with numbers, how well each AI component performs on test data **written separately from the knowledge pack and the code**:

| Component | Test set (synthetic, labelled) | Metrics shown |
|---|---|---|
| Retrieval | 30–40 questions, each labelled with the passage(s) that answer it | Hit rate @3, mean reciprocal rank, share of answers whose cited passages include a labelled one |
| Document Q&A | The same questions, plus 10 that the documents don't cover | Correct status rate (Evidenced / Not Evidenced), citation precision, no-answer correctness on the uncovered questions |
| Notice Reader | 12–15 notices in varied wording (formal letter, short email, partial information, two with injected instructions) | Field-level precision and recall, "not in the notice" correctness, injection resistance (share of injected values rejected) |
| Recovery Advisor | The four official failure cases | Calculated figures exact (deterministic), policy status consistency over 3 runs, citation validity |

**Why it wins points.**
- It answers the question judges always ask an AI project, "how do you know it works?", with numbers instead of claims, directly on the most heavily weighted criterion (RAG, 25%).
- BRD §8 lists *RAGAS/DeepEval* as the optional testing extension and §15 says advanced targets need a labelled dataset; this provides exactly that, in a transparent form.
- It turns weakness #1 into a strength and makes every earlier safeguard measurable (e.g. "injected values rejected: 100% of 18").

**How to keep it credible.**
- Labels are written from the *business question*, not by looking at retrieval output; the files are versioned under `backend/evaluation/`.
- Metrics are computed deterministically (label matching, field comparison); no model grades itself.
- The page shows the date, model, index build, dataset size and the **failures**, not just averages. Small numbers are labelled as such.
- Runs on demand by a CLI (`python cli.py evaluate`) and stores a JSON report; the page reads the latest report. No live model calls when the page opens.

**Effort:** about 2 days: datasets (0.5–1 day, the most important part), runner and metrics (0.5 day), page and tests (0.5 day). No workflow or BRD-boundary change.

**Alternatives:**
- **Hybrid search with reranking** (BRD §8 optional): improves retrieval on paper, but with 15 chunks the visible gain is small, and without measurement it can't be shown.
- **Multi-notice intake** (several emails about one disruption merged into one report): impressive, but more surface for little additional scoring.

**My recommendation:** build the **AI Quality Report**. It is the only remaining feature that raises both perceived AI depth and the score on the largest criterion, and it makes everything already built more convincing.

---

## 7. Before the presentation

1. ~~Add a Notice Reader moment to section 2 of the script~~ (done).
2. Run the full 59-request Postman collection once in a single pass.
3. Keep the walkthrough environment as the primary demo; the official dataset is in its expected state.
