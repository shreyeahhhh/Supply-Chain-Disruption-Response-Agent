# NEXUS: judge evaluation (27 Nov 2026, updated after administration and knowledge approval)

**Basis:** BRD v1.3 (`Supply_Chain_Disruption_Response_Agent_BRD5.pdf`). Its §12 weights are the only official criteria available; the scores are my mapping onto them, not an official TCS score. Comparison points: the morning version (commit `7ce318d`) and the Notice Reader version (commit `12bcb06`).

**Evidence (all run on commit `13195f2`, this evening):**
- **Tests:** backend 930 passed (default suite, incl. 11 governance tests); integration 37 passed; frontend 168 passed (24 files); typecheck clean.
- **Postman: the full collection in one pass, 68/68 requests, 119/119 assertions** (7 min, scratch backend, live model). This closes the open item from the last evaluation.
- **Live product:** on the scratch environment the Domain Expert approved SOP-DISR-001 v2 in the browser (19 s, new index build, v1 superseded). The Users screen works as the Administrator. Official (DEMO-001 awaiting approval, DEMO-002–005 in further review) and walkthrough (WALK-101–104) datasets are in their expected state with migration 0005 applied; no draft approved there.

---

## 1. Verdict

| | Morning | After Notice Reader | Now |
|---|---|---|---|
| BRD-weighted score (my mapping) | ≈ 87.5 | ≈ 89.5 | **≈ 91 / 100** |
| Weighted BRD compliance (40 requirements) | 95.1% | 96.3% | **98.8%** (strict: 97.5%) |
| Mandatory items missing | None | None | **None** |
| BRD §4 stakeholder duties in the product | 3 of 5 roles fully | 3 of 5 | **5 of 5** |

**In one sentence:** every BRD duty now exists in the product, every model output is checked by code, and the full API journey passes in one run; what separates this from a near-perfect score is still that nobody has *measured* how good the AI is, and that anyone can claim any identity.

---

## 2. BRD compliance

| # | Requirement (BRD §) | Status | Evidence / what changed |
|---|---|---|---|
| 1–29, 33–40 | Workflow, RAG, checks, routing, interrupt, approval, reporting, persistence, rules, stack, tests, docs, demo | F | Unchanged and re-verified by today's suites and the full Postman pass. Rows 2, 20 and 26 were verified live this afternoon |
| 30 | Least-privilege access (9, 10) | P | Roles enforced on every route and in database triggers (only the Domain Expert decides knowledge, only the Administrator changes users and settings). Identity is still an unauthenticated header |
| 31 | Administrator manages users, configuration and approved model settings (4) | **F** (was P) | *System → Users / Settings / History*: add, change role, deactivate or reactivate (never delete; no self-changes; last Administrator and last Manager protected); five approved settings saved as versions for new runs only; append-only history with reasons. Tested (API, triggers, UI), Postman folder 10, seen live |
| 32 | Domain Expert approves reference knowledge (4) | **F** (was P) | *Knowledge → Awaiting approval*: preview the extracted sections, approve (checksum verified, index rebuilt, decision recorded only after the new build is active), reject, retire; four eyes. Seen live. Scope: drafts are registered on disk, not uploaded in the app |

**Compliance:** 39 F, 0 PV, 1 P → (39 + 0.5) ÷ 40 = **98.8%**; strictly 39 / 40 = 97.5%. The one partial item is authentication, which BRD decision A9 accepts for a local synthetic prototype and the README discloses.

---

## 3. Scores on the BRD §12 weights (my mapping)

| Area | Weight | Notice Reader | Now | Why it moved |
|---|---|---|---|---|
| RAG pipeline and evidence retrieval | 25 | 20 | **20.5** | A real document lifecycle: draft → expert approval → re-index → stale cases can search again. Corpus still small and unmeasured |
| Agentic AI with LangGraph | 20 | 18.5 | **18.5** | Unchanged |
| Core functional workflow | 15 | 14.5 | **15** | All five stakeholder roles do their BRD duty in the product |
| Evidence-grounded domain output | 15 | 14 | **14** | Unchanged |
| Safety, privacy and human control | 10 | 8.5 | **9** | Four eyes, mandatory reasons, append-only governance records, settings never touch running cases, secrets and evidence settings not editable. Held back by unauthenticated admin actions |
| Testing and error handling | 10 | 9.5 | **9.5** | Full collection green in one pass; governance tested at API, trigger and UI level |
| Documentation and demonstration | 5 | 4.5 | **4.5** | README, architecture and design doc current; **the presentation pack is not** (see §5) |
| **Total** | 100 | 89.5 | **≈ 91** | |

---

## 4. Strengths a judge will notice

1. **Every model output is verified by code before a person sees it** (plans, recovery assessments, notices, Q&A).
2. **The model does genuine language work in four places**, each where language understanding is actually needed.
3. **Governance is end to end, not a slide.** Who may approve a document, who may change a setting, what a running case keeps, and every change with who, when and why, all enforced in the database as well as the API.
4. **Clear separation of authority:** the supplier describes, the buyer decides, the model proposes, rules decide eligibility, the manager approves, the Domain Expert owns the knowledge, IT runs the platform.
5. **Restart-safe human-in-the-loop** with a static, fail-closed graph, and a full API journey that passes in one run.

## 5. Weaknesses, most important first

| # | Weakness | Impact | Response |
|---|---|---|---|
| 1 | **AI quality is asserted, not measured.** No held-out labelled set, no published metric | High (RAG is 25%; "how accurate is it?") | The feature in §6 |
| 2 | **No authentication, now with admin powers behind it.** Anyone who can reach the API can pick the Administrator and change users or settings | Medium–high (a judge will ask) | Say it first: identification by design for a local synthetic demo (BRD A9); every change is recorded with a reason; production puts SSO in front of the same role model |
| 3 | ~~**Presentation pack lags the product.**~~ **Done:** checklist (schema 5, draft not yet approved), guide (roles, screens, three new judge questions), recovery plan and a governance moment at the end of script section 10. The checklist still expects schema version 4 (now 5); the guide says the Domain Expert "doesn't decide" (they now approve documents); the script has no governance moment | Medium (easy points lost, and a contradiction on stage) | Update the three files (≈ 30 min) |
| 4 | **The approval demo conflicts with WALK-102** if done early: approving changes the knowledge fingerprint, so WALK-102 would offer *Search documents again* instead of the scripted *Draft new plans* | Medium, avoidable | Show the approval **last**, after the WALK-102 sections, or on the scratch environment |
| 5 | **Small knowledge base** (3 documents + 1 draft, 15 chunks) | Medium | Honest framing: governance-first MVP within BRD scope |
| 6 | **One provider's quota drives demo risk** | Medium | Walkthrough as the primary environment; prepared states |

---

## 6. The one feature I would add next: an AI Quality Report (measured evaluation)

Unchanged recommendation. A small evaluation suite, written separately from the knowledge pack and the code, and one page (*System Health → AI quality*, for Compliance and Administrators):

| Component | Test set (synthetic, labelled) | Metrics shown |
|---|---|---|
| Retrieval | 30–40 questions labelled with the passage(s) that answer them | Hit rate @3, mean reciprocal rank |
| Document Q&A | The same questions plus 10 the documents don't cover | Correct status rate, citation precision, correct "Not Evidenced" |
| Notice Reader | 12–15 notices in varied wording, two with injected instructions | Field precision and recall, injection resistance |
| Recovery Advisor | The four official failure cases | Exact figures, policy-status consistency over 3 runs, citation validity |

**Why:** it answers "how do you know it works?" with numbers on the largest criterion; BRD §8 names RAGAS/DeepEval as the optional testing extension and §15 asks for a labelled dataset for advanced targets. Labels are written from the business question, metrics are computed deterministically (no model grades itself), the page shows date, model, index build, dataset size and the failures. Run by `python cli.py evaluate`; the page reads the stored report. **Effort:** about 2 days.

---

## 7. Before the presentation

1. ~~Update the presentation pack~~ (done): checklist (schema version **5**), guide role table (Domain Expert approves documents; Administrator manages users and settings), and a ≈ 45-second governance moment at the **end** of the script (Domain Expert approves SOP v2; Administrator's history shows who changed what).
2. ~~Run the full Postman collection in one pass~~ (done: 68/68, 119/119).
3. Don't approve the draft in the walkthrough before the WALK-102 sections; reset the walkthrough after a rehearsal that approved it.
4. Prepare a one-line answer on authentication (weakness #2).
