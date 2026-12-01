# NEXUS: the complete presentation guide

*Everything you need to present NEXUS and answer any question about it, from the business problem down to the formulas. Read it once from start to finish, then use the parts as reference.*

**How to study this guide (about 3 hours in total)**
1. **Hour 1: the story.** Parts 1–4. You should be able to explain NEXUS to a non-technical person in two minutes, without notes.
2. **Hour 2: the machine.** Parts 5–11. Know the workflow, the four checks, the formulas and the routes. Work through the worked example in Part 8 with a pen.
3. **Hour 3: roles, defence and rehearsal.** Parts 12–17. Learn what each role does and doesn't do, and why. Practise the judge questions aloud. Then run the [presentation script](presentation_script.md) twice on the walkthrough environment.

The single idea that answers most questions:
> **The model proposes, deterministic rules decide what's eligible, a person decides what happens, and everything is recorded with its evidence.**

---

## Part 1 · The problem

**The situation.** A manufacturer depends on suppliers. When one fails (plant fire, port closure, strike, quality hold), someone has to work out how to still get the parts in time. That means:
- finding alternative suppliers that are actually approved;
- checking whether stock can help without dropping below the safety minimum;
- choosing freight that arrives on time;
- staying within the budget someone has approved;
- following the company's contracts and procedures.

**Why it's hard today.**
- **It's slow.** People search contracts, procedures and spreadsheets by hand while the deadline approaches.
- **It's error-prone.** A plan can look good but quietly break a rule: an unapproved supplier, over budget, or arriving a day late.
- **It's hard to audit.** Later nobody can show why a decision was made, or which document justified it.

**Why not just ask a chatbot?** A general AI model can write a convincing plan that's wrong. It may invent a supplier, miscount, or cite a clause that doesn't exist. In supply chain, a confident wrong answer costs money. NEXUS is designed so the AI can't make that mistake count: it only proposes, and everything it proposes is checked.

## Part 2 · What NEXUS is, in one paragraph

NEXUS is a **disruption response and decision platform**. A business user reports a disruption. NEXUS then:
- gathers the supplier, stock and logistics data;
- retrieves the relevant passages from **approved, currently valid** company documents;
- asks a language model to draft **several alternative response plans**;
- **recalculates every figure itself** and runs **four deterministic checks** on each plan: stock, delivery date, spend limit and approved supplier;
- checks that every material claim is **backed by a cited document passage**;
- ranks the eligible plans for information;
- hands the decision to a **Supply-Chain Manager**, who must give a reason.

An approved plan produces a **final report** with its evidence. Every step is recorded for **audit**. When the data can't support at least two good options, NEXUS doesn't lower the bar. It redrafts once automatically, then sends the case to **further review** by a person.

**What NEXUS is not:**
- not an autonomous agent that places orders;
- not a chatbot;
- not a forecasting tool;
- not a replacement for the manager.

## Part 3 · The 30-second and 2-minute pitches

**30 seconds:**
> "When a supplier fails, a company has hours to find a response that's on time, within budget, uses approved suppliers and follows its own contracts. NEXUS drafts several response plans with AI, but it never trusts them. It recalculates every number, checks four hard business rules, and requires every claim to be backed by an approved document. A manager makes the final call, with a reason, and the whole decision is recorded for audit."

**2 minutes:** the 30-second version, then:
> "A business user reports the disruption in four short steps. NEXUS gathers the supplier capacity, stock and freight options, and retrieves passages from the approved supplier contract, disruption procedure and supplier policy. A language model drafts alternative plans, but it only chooses suppliers, quantities and freight, and cites passages. NEXUS computes the cost, delivery date and risk itself. Each plan must pass four deterministic checks and have every claim backed by evidence. If at least two distinct plans pass, they're compared and the manager decides. If not, NEXUS redrafts once and then hands the case to a manager for further review, where a Domain Expert can be consulted. The approved plan becomes a final report with citations. Compliance can inspect every decision and event, read-only."

## Part 4 · The journey, step by step (who, what, AI or rules)

| # | Step | Who / what | AI or deterministic? | Where you show it |
|---|---|---|---|---|
| 1 | Report the disruption | Business User (or manager), guided form | Deterministic validation of the input | Report a disruption |
| 2 | Signal intake | Checks the report against master data | Deterministic | Progress: "Check the report" |
| 3 | Supplier context | Supplier capacity, stock and reorder level, logistics options | Deterministic | Summary tab |
| 4 | Policy retrieval | Searches the approved documents per topic | Vector search (MiniLM + FAISS) with validity rules | Supporting documents tab |
| 5 | Scenario generation | Drafts alternative plans | **Language model (Groq)**: IDs, quantities, citations only | Response plans tab |
| 6 | Constraint validation | Recomputes figures; 4 checks; evidence per claim | Deterministic | Response plans: check results |
| 7 | Risk comparison | Ranks eligible plans (information only) | Deterministic formula | Comparison rank |
| 8 | Manager approval | Approve one, reject, or request changes, with a reason | **Human** | Decisions tab |
| 9 | Reporting | Final report from the approved plan | Deterministic assembly | Final report tab |
| (control) | Manual review | Further review when it can't proceed safely | **Human** | Further review tab |
| (control) | Controlled error | Stops safely on an invalid report or failure | Deterministic | Case "Could not be processed" |

**Memorise this:** there are eight business nodes and two control nodes, the language model appears **once**, and humans appear at **approval** and **further review**.

---

## Part 5 · Architecture and technology

```
Browser (React 18 + TypeScript, Vite)          one page per role workspace
   │  /api/*  (dev proxy, X-User-Id header)
   ▼
FastAPI backend (Python)  ── role checks on every request (403 if not allowed)
   │
   ├── LangGraph workflow (8 BRD nodes + 2 control nodes)
   │      └── SQLite checkpointer (checkpoints.db): pause at approval/review, resume later
   ├── SQLite application database (app.db): cases, runs, scenarios, checks, evidence,
   │      decisions, review cases, consultations, reports, node events
   ├── Knowledge: approved PDFs → chunks (700 chars, 80 overlap) → MiniLM-L6-v2 (384-dim)
   │      → FAISS index, top-k 3, min similarity 0.30, validity evaluated per date
   └── Groq API (openai/gpt-oss-120b, reasoning "low"): scenario drafting and document Q&A only
```

| Choice | Why |
|---|---|
| **FastAPI** | Typed request and response models (Pydantic), automatic validation, clear error contracts |
| **LangGraph** | The workflow is a real state machine with branches, loops (bounded redrafts) and **human interrupts**. A checkpointer lets a run pause for days at approval and resume exactly |
| **SQLite** (two files) | Zero-setup, transactional, enough for the MVP. One database for business records, one for workflow checkpoints |
| **all-MiniLM-L6-v2 + FAISS** | A small local embedding model and a local vector index. No external service for retrieval, so it's fast, cheap and reproducible. Fixed by the BRD (one embedding model, one vector store) |
| **Groq, gpt-oss-120b** | A fast hosted open-weight model. Reasoning set to "low" for speed. Used only where language understanding helps |
| **React + TypeScript + TanStack Query** | A typed client, cached server data, polling for live progress |
| **CSS Modules + design tokens** | A consistent NEXUS identity (navy, teal, Inter), no UI framework lock-in |

**Key settings:**
- Model time budget: 45 s; request timeout: 30 s.
- At most 1 wait for a rate limit.
- Prompt budget: 6,000 tokens (the account limit is 8,000 tokens a minute); completion budget: 3,000 tokens.
- **Max 2 drafting attempts** per budget; **max 2 further-review retries**.
- Upload limit: 64 KB.

---

## Part 6 · Knowledge and evidence: how NEXUS knows what's allowed

**The approved knowledge pack** has three synthetic documents:

| Document | What it says (in short) |
|---|---|
| **CTR-AURORA-2026 v2**: Master Supply Agreement, Aurora | If Aurora declares a disruption, the buyer may source V200 from the **alternate suppliers Brighton and Caldera** (force majeure and alternate sourcing, §3) |
| **SOP-DISR-001 v1**: Supply Disruption Response Procedure | Approved responses: allocating on-hand stock above the reorder level, standard freight, and **expedited air freight only for high or critical** disruptions (§3–§5) |
| **POL-SUPPLIER-003 v3**: Approved Supplier and Spend Control Policy | Which suppliers are approved, and spend control |

**Ingestion (`cli.py ingest`):**
1. Validate the register and manifest (document ID, version, approval, dates).
2. Extract the PDF text.
3. Split it into chunks (700 characters, 80 overlap); 15 chunks in total.
4. Embed with MiniLM.
5. Write the FAISS index.
6. Activate the index build. The index records exactly which document versions it contains.

**Validity is judged by the backend for a date**, never by the frontend. A document is usable evidence only if it is:
- approved;
- the current version (not superseded);
- in effect (not "not yet effective");
- not expired;
- within its review date (not "stale: review overdue").

Retrieved passages below the 0.30 similarity threshold are kept but marked as not counting.

**Evidence is checked per claim, not per plan.** Each material part of a plan carries a **required permission tag** and must cite at least one usable passage that carries that tag:
- each supplier action, for example `alternate_supplier_sourcing`;
- each freight mode: `standard_freight` or `expedited_air_freight`;
- using on-hand stock: `use_on_hand_inventory`;
- assumptions and trade-offs: membership only, meaning the cited passage must be among the retrieved evidence.

Failure reasons include:
- no cited evidence;
- passage not in this run's evidence;
- passage not usable;
- wrong document type;
- tag missing;
- severity not permitted (for example, air freight on a medium disruption);
- supplier or mode out of scope.

**Why this matters:** the model can't cite a document that wasn't retrieved, or a passage that doesn't permit what it claims. Hallucinated citations fail.

---

## Part 7 · Scenario generation: what the AI does, and doesn't do

- **Input to the model:** the case, the supplier context and the retrieved passages, within a token budget checked before the call is made.
- **Output from the model:** a structured proposal per plan. A title, how much on-hand stock to use, and for each action a supplier ID, a quantity, a logistics option ID and evidence references. Plus assumptions, trade-offs and a risk narrative.
- **The model does NOT:**
  - compute cost, delivery date or risk;
  - decide feasibility or rank plans;
  - choose the plan or approve anything.

  The risk narrative is labelled "written by the language model; display only".
- **Why:** language models are good at proposing combinations, but unreliable at arithmetic and rule compliance. So NEXUS lets the model do the creative part and keeps every consequential number and rule deterministic.
- **Distinctness:** plans that are the same in substance count as one. For example, "Brighton 600 by air" and "Brighton 300 + 300 by air". This stops the model padding the count with duplicates.
- **Failures are safe:**
  - invalid model output → further review (`model_output_invalid`);
  - provider error → `provider_error`;
  - rate limit → `rate_limited`;
  - prompt too large → `context_budget_exceeded`, and the prompt is never sent.

### The Recovery Advisor: the model's second reasoning job

When a case is in further review because fewer than two plans passed the checks (reason *insufficient feasible scenarios*), a Supply-Chain Manager can click **Analyse recovery options**. It answers the manager's next question: *what would it take, and does policy allow it?*

1. **Deterministic search (no model).** NEXUS takes the suppliers and freight options that this run's documents back up (the same eligibility rule as drafting). It builds every combination: on-hand stock first, then each supplier either unused or with one freight option, units filled cheapest first. Each combination runs through the calculator and the four checks on a **hypothetical copy** of the case. From that it finds the **smallest** change that gives at least two compliant plans:
   - a higher spend limit;
   - a later required date;
   - a smaller quantity;
   - date and limit together (only if neither alone works);
   - plus a diagnostic: plans that would pass only with a non-approved supplier.
2. **Policy assessment (the model).** For each change, the model reads the run's approved passages and returns one of four statuses: *permitted*, *needs new authorisation*, *not permitted* or *not addressed by the documents*. It adds a short explanation and citations. The schema allows only this case's option IDs and passage IDs.
3. **Python checks the model:**
   - citations must be usable passages of the run, and every status except *not addressed* needs one;
   - **number guard:** any number in an explanation must appear in the calculated facts, the case or the passages, or the explanation is rejected (one re-ask, then *Policy check unavailable*);
   - **rule overrides:** a non-approved supplier is always *not permitted*; a change to a value fixed by the disruption report (limit, date, quantity) is never *permitted*. The model's original answer and the override reason are both stored.

**WALK-102 / DEMO-004 ($30,000 limit), calculated on the walkthrough data:**
- cheapest compliant plan **$38,000**;
- two compliant plans need **$41,500**: 200 on hand + Brighton 600 by road + Caldera 200 by road ($38,000), or the same with Caldera by air ($41,500);
- or **800 of 1,000 units** within $30,000 (two plans: Brighton 600 by road or by air);
- no later date helps, because the spend limit is the constraint;
- **2 plans** would pass only with **Dunmore**, which is *not permitted* (failed quality audit).

**What it never does:** approve, select or mark anything eligible; change the case, its limits or its dates; use a further-review retry; or run unasked. The options are labelled *hypothetical*. To act on one, the manager closes the case and submits a revised report (*Prepare revised report* pre-fills it). The revised report goes through the full workflow again. Every analysis is stored (append-only) and appears in the activity history.

## Part 8 · The four deterministic checks, figures and a worked example

**Figures** (computed by NEXUS, never by the model):
- **Cost** = Σ (quantity × supplier unit price) + Σ (cost of each logistics option used, per shipment).
- **Lead time** for an action = supplier lead time + transit days. **Latest delivery** = signal date + the longest lead time.
- **Risk (1–5)** = the quantity-weighted mean of (supplier risk + freight risk) ÷ 2. On-hand stock carries no supply risk.

**The four checks** (BRD 5.1; all fail closed, so missing data fails):

| Check | Passes when | Violation codes |
|---|---|---|
| **Stock** | Planned units cover demand. On-hand use ≤ stock above the reorder level. Each supplier's quantity ≤ its capacity. The item matches | `SHORTFALL`, `ON_HAND_EXCEEDS_AVAILABLE`, `CAPACITY_EXCEEDED`, `ITEM_MISMATCH` |
| **Delivery date** (lead time) | Every action arrives on or before the required date | `LATE_DELIVERY` |
| **Spend limit** | Total cost ≤ the approved spend limit | `OVER_LIMIT` |
| **Approved supplier** | Every supplier is approved (on the allowlist) | `NOT_ALLOWLISTED` |

**Eligible for approval** (technically "feasible") = **all four checks pass AND every material claim is evidence-supported.** Both conditions, separately. The UI always shows them separately.

**Master data (synthetic):**

| Supplier | Status | Lead time | Capacity | Unit price | Risk |
|---|---|---|---|---|---|
| Aurora (the failed supplier) | approved | 6 d | 2,000 | $35 | 3 |
| Brighton | approved | 5 d | **600** | $40 | 2 |
| Caldera | approved | 7 d | **500** | $45 | 2 |
| Dunmore | **not approved** | 3 d | 2,000 | $30 | 4 |
| Eastlake | **suspended** | 4 d | 800 | $38 | 3 |

| Freight | Cost per shipment | Transit | Risk |
|---|---|---|---|
| Air (LOG-AIR-01) | $6,000 | 2 d | 1 |
| Road (LOG-ROAD-01) | $2,500 | 4 d | 2 |
| Sea (LOG-SEA-01) | $1,500 | 12 d | 3 |

V200 valve stock: **250**, reorder level **50**, so **200 usable**. Demand: **1,000**.

**Worked example (the core case: 1,000 units by 15 Dec, signal 1 Dec, $50,000 limit):**
- **Units:** 200 from stock + 600 from Brighton + 200 from Caldera = **1,000**. Stock check ✓; Brighton capacity 600 ✓.
- **Purchase cost:** 600 × $40 = $24,000; 200 × $45 = $9,000; total **$33,000**.
- **Freight:** Brighton by road, $2,500; Caldera by air, $6,000; total **$8,500**.
- **Total: $41,500** ≤ $50,000 ✓.
- **Delivery:**
  - Brighton by road: 5 + 4 = 9 days → **10 Dec**.
  - Caldera by air: 7 + 2 = 9 days → **10 Dec**.
  - Latest delivery 10 Dec ≤ 15 Dec ✓.
- **Risk:**
  - Brighton by road: (2 + 2) ÷ 2 = 2.
  - Caldera by air: (2 + 1) ÷ 2 = 1.5.
  - Weighted: (600 × 2 + 200 × 1.5) ÷ 800 = **1.875**.
- **Suppliers:** Brighton and Caldera are both approved ✓.

These are exactly the figures in WALK-101's final report.

**Why the official cases fail the way they do:**

| Case | What's different | Why no plan can pass |
|---|---|---|
| DEMO-001 | Normal | Two or more distinct plans pass → awaiting approval |
| DEMO-002 | Demand 1,500 units | At most 1,300 are available: 200 from stock + 600 Brighton + 500 Caldera. Every plan is short → stock check fails |
| DEMO-003 | Required 8 Dec (7 days), critical | Brighton air takes 7 days but supplies only 600; with stock that's 800 < 1,000, and Caldera needs at least 9 days → it fails stock or delivery date |
| DEMO-004 | Limit $30,000 | The cheapest way to buy the 800 units is 600 × $40 + 200 × $45 = **$33,000** before freight → always over the limit |
| DEMO-005 | 800 units by 8 Dec | Only one distinct plan can pass with approved suppliers: 200 from stock + 600 Brighton by air, arriving in exactly 7 days. Every alternative needs the faster or cheaper Dunmore (not approved) or Eastlake (suspended), so it fails the approved-supplier check. One eligible plan isn't a choice → further review |
| DEMO-006, DEMO-007 | Stale evidence, invalid signal | **Negative test fixtures only**: never loaded as demonstration cases |

## Part 9 · Routing: what happens after validation

- **Two or more distinct eligible plans** → **Risk comparison** → pause at **Manager approval**.
- **Fewer than two:**
  - **Redraft automatically** while the attempt budget remains (max 2 attempts per budget). The new attempt gets feedback about what failed.
  - **Then further review** (reason `insufficient_feasible_scenarios`).
- **Why "at least two"?** The BRD requires a real choice. One option isn't a decision, and a manager should compare alternatives.

**The comparison is information only.** Score = 0.4 × cost + 0.3 × lead time + 0.3 × risk, each min-max normalised across the eligible plans; lower is better; ties broken by scenario ID. The UI says "Comparison rank … NEXUS does not choose a plan", and nothing is preselected.

## Part 10 · Human decisions

**At manager approval** (Supply-Chain Manager only). Every decision needs a **reason of at least 10 characters** and a confirmation dialog. There is a double-click guard, and the decision is stored.

| Decision | What happens |
|---|---|
| **Approve** (one eligible plan) | The plan becomes the selected plan → **Reporting** → final report. Status: *Plan approved* |
| **Reject** (all plans) | → further review (reason `manager_rejected`) |
| **Request changes** | → redraft while the attempt budget remains; otherwise further review (`request_changes_budget_exhausted`) |

**At further review** (Supply-Chain Manager only). Only the actions the backend allows for that reason and remaining budget are shown:

| Action | Effect |
|---|---|
| **Search documents again** (`retry_retrieval`) | Re-runs retrieval. Offered only for evidence problems **and** only if the approved documents changed since the case paused (for example, a renewed procedure was ingested). Otherwise searching again couldn't change the result |
| **Draft new plans** (`regenerate`) | A fresh drafting budget; uses a review retry (max 2) |
| **Close case** | Ends without a plan; no report; can't be undone |
| **Escalate case** | Ends in NEXUS and marks it for handling outside NEXUS |
| **Record a consultation** | Records which Domain Expert advised what. **Advisory**: the manager still decides |
| **Analyse recovery options** | Only for *insufficient feasible scenarios*. Shows the smallest change that would give two compliant plans and what policy says about it (Part 7). **Advisory**: not a decision, uses no retry, changes nothing. At most once every 2 minutes per review |

**Further-review reasons:**
- **Evidence:** not evidenced, insufficient evidence, stale source, index outdated, retrieval error.
- **Model:** model output invalid, provider error, rate limited, context budget exceeded.
- **Feasibility:** insufficient feasible scenarios.
- **Human:** manager rejected, request-changes budget exhausted.

## Part 11 · Outputs: final report, audit trail, Q&A

**Final report** (stored after approval; printable):
1. Case details.
2. The approved plan with cost breakdown, delivery, risk, actions, assumptions and trade-offs, with citations.
3. The supporting passages with scores.
4. The four check results with values.
5. The evidence check per claim.
6. The manager's decision and reason.
7. The other eligible plans with their comparison text.

**Audit trail (Activity History):** built only from what the backend recorded: node events, drafting attempts, validation results, review cases, decisions, consultations and errors. It is grouped by day and case. **Technical details** (drafting attempts, token counts, routes, user IDs) are hidden behind a switch. There is no separate "activity" endpoint, so nothing can be invented.

**Ask Documents:** questions answered **only** from approved, currently valid passages, with citations. Three honest statuses:
- **Evidenced:** every statement is cited.
- **Insufficient Evidence:** only part of an answer is supported, or the relevant documents aren't currently valid.
- **Not Evidenced:** nothing approved answers it, so no answer is given (for example, the V200 warranty).

---

## Part 12 · The five roles: what each does, and why it doesn't do the rest

Permissions are enforced **by the backend on every request**. The UI only hides what the backend would refuse anyway. A forbidden call returns **403**; verified with a decision attempt from each non-manager role.

| Role | Does | Doesn't, and why |
|---|---|---|
| **Business User** | Reports disruptions; follows their cases with a progress tracker; reads plans, evidence and reports; asks the documents | **Doesn't approve, reject or resolve reviews.** Separation of duties: the person who raises a problem shouldn't approve the spend to fix it. Approval needs budget authority and accountability. **Doesn't see the System Health page** (an admin concern) |
| **Supply-Chain Manager** | The only decision-maker: approves an eligible plan, rejects, requests changes; resolves further reviews; records consultations; can also report a disruption | **Can't approve an ineligible plan.** Only plans passing all four checks and evidence support are selectable, and the backend refuses others. **Can't skip giving a reason.** Accountability and audit. **Can't change validation rules or documents.** Governance: rules come from approved policy, not from the person deciding |
| **Domain Expert** | Read access to cases, evidence and documents; sees **consultations actually recorded with them**; checks document validity and review dates; asks the documents; **approves, rejects or retires document versions** (approval rebuilds the index) | **Doesn't decide cases or record their own consultation.** On cases their role is advisory: the manager records the advice and stays accountable. **Can't approve a draft they prepared** (four eyes). **No inbox of incoming requests.** The backend has no consultation-request workflow, and NEXUS doesn't fake one |
| **Compliance Reviewer** | Read-only audit view: recorded decisions with reasons, approvals against rejections, evidence coverage, final reports, the full activity trail | **Changes nothing.** An auditor must be independent of what they audit. Read-only access keeps the record trustworthy |
| **Administrator** | Platform readiness (database, workflow state, model key configured, embedding model, document index), the index build, workflow statistics, failed reports; **manages users** (add, change role, deactivate; never delete) and **five approved settings** (model from an approved list, reasoning effort, attempt and retry limits, time budget), each change with a reason | **Doesn't make business decisions, approve plans or approve documents.** IT operates the platform; the business owns decisions and knowledge. **Can't change themselves or remove the last administrator.** **Never sees the API key** (only "configured") and **can't change evidence settings** (top-k, similarity threshold, embedding model) |

**Why can't anyone edit documents in NEXUS?** A new version arrives as a registered draft (PDF and metadata). The Domain Expert previews the text NEXUS will index and approves, rejects or retires it, with a reason; approval rebuilds the index and counts only once the new build is active. Nobody edits document text inside the decision tool, because that would let someone change the rules a plan is checked against.

**Why is the identity selector not a login?** This is an MVP in a synthetic environment (BRD decision A9). The selector *identifies* the user; the backend still checks that user's role on every request. Real authentication (SSO or OAuth) is a production step, and the UI says so honestly on the entry page.

---

## Part 13 · Every feature in the interface

**Entry page:** one screen, no scrolling, over a container-port photograph (CHUTTERSNAP, Unsplash License): the NEXUS brand lockup; the value line *Disruption in. Approved response out.*; an animated example agent run (disruption received → supplier context → evidence → plans → rules checked → awaiting manager), labelled as an example on synthetic data; four facts (8 agent steps, 4 rule checks per plan, every claim checked against approved documents, no plan approved without a manager); and the account panel with "Continue as {name}", the identification-only notice and the environment label.

**Shell:**
- Navigation filtered by role.
- A "need attention" counter for managers.
- **Explore NEXUS** guide: nine steps linking to real cases, never invented.
- One-click **role switching** in the account menu, verified with the backend.
- An environment badge ("Walkthrough environment" or "Synthetic data").
- Page transitions that respect reduced-motion settings.

**Overviews, one per role:**
- **Business User ("Your disruptions"):** tiles; case cards with a four-phase tracker (Reported → Analysis → Decision → Outcome); "Needs your attention" for failed reports; recent updates.
- **Manager ("Decision centre"):** workload tiles (to approve, further reviews, needed within 7 days, being analysed); a **plan comparison** for the most urgent case (cost against the limit marker, delivery against the required date, risk dots, check pills, eligible / all toggle); the decision queue by urgency; deadline bars; recent decisions.
- **Domain Expert:** recorded consultations; cases under further review; a validity ring; the approved-document shelf; review-due bars.
- **Compliance Reviewer ("Audit overview"):** audit tiles; 14-day activity bars; recorded decisions with reasons; decision-mix donut; evidence coverage; final reports.
- **Administrator ("Platform status"):** a service health grid; cases-by-status donut; document-index ring; workflow totals; failed reports; technical details collapsed.

**Disruption cases (register):**
- Views with counts: needs a decision, being analysed, finished, could not be processed, all.
- Search; filters for severity, supplier, period and "submitted by you", kept in the URL.
- The required date with "in N days" urgency; a next-step line.
- Cards instead of a table on phones.

**Report a disruption:** four guided steps with inline validation, examples, master-data hints (capacity, stock, protected minimum), a review step, double-submit protection, **live progress from recorded workflow steps**, and an optional signal-file upload.

**Case workspace:**
- **Summary:** "What happens next", the disruption, stock position.
- **Response plans:** side by side, with figures, the four checks with values, evidence support and rank.
- **Supporting documents:** topics backed; passages open in a drawer with validity.
- **Progress:** the workflow timeline.
- **Decisions / Further review:** only the allowed actions, consequences explained, a reason required, confirmation, consultation recording, the decision record. For *insufficient feasible scenarios*, a **Recovery options** panel: change cards with exact figures and the two resulting plans, policy badges with citation chips, rule-override notes, "Changes that would not help on their own", and **Prepare revised report**. Other roles see stored analyses read-only.
- **Final report:** printable.

**Knowledge & Documents:** a library status bar; validity on any date (asked of the backend); shelves by type; version history; a detail pane; "Ask a question about this document".

**Ask Documents:** suggested questions, including one outside the documents; answers with citations; status explained; the index and model inside a disclosure.

**Activity History:** grouped by day and case, with category filters, search, user and period filters, and a technical-details switch.

**System Health** (Administrator; History also for Compliance): tabs *Health* (component readiness and non-secret configuration), *Users*, *Settings* and *History* (every user and settings change with who, when and why).

**Knowledge & Documents → Awaiting approval** (Domain Expert decides; Administrator and Compliance can view): draft versions with what they replace, a section-by-section preview, approve or reject with a reason.

---

## Part 14 · Data, environments and integrity

- **All data is synthetic:** suppliers, items, documents and people. It's labelled as such.
- **Official presentation dataset:** DEMO-001 to DEMO-005 in `backend/storage`, loaded through the real workflow (`presentation_data.py`). DEMO-001 is awaiting approval; DEMO-002 to DEMO-005 are in further review. **Untouched by the walkthrough.**
- **Walkthrough environment:** WALK-101 to WALK-104 in `backend/storage_walkthrough`, on port 8002 (backend) and 5175 (frontend). It's resettable, created only through the real workflow and permitted APIs, and guarded so it can never touch the official data. See [walkthrough_environment.md](../../backend/docs/walkthrough_environment.md).
- **Secrets:** the Groq key lives only in the gitignored `backend/.env`, as a `SecretStr` that is never logged, returned or stored. `/ready` shows only "configured".

## Part 15 · Quality: how we know it works

| Check | Result |
|---|---|
| Backend unit and API tests | **872 passed** |
| Backend integration (real MiniLM, FAISS, PDF extraction, restart and resume) | **37 passed** |
| Backend live model (real Groq) | **8 passed** |
| Frontend component and page tests (Vitest) | **148 passed** |
| TypeScript, production build, `npm audit` | clean, 0 vulnerabilities |
| End-to-end runs | submission → evidence → plans → approval → report → audit, verified on scratch and walkthrough environments; permission refusals (403) verified |

**Design principles you can quote:**
- **Fail closed:** missing data fails a check.
- **Never relax a rule.**
- **Never fabricate:** no fake progress, metrics or answers.
- **Human-in-the-loop for every consequential decision.**
- **Bounded loops:** two attempts and two review retries.
- **Traceability:** every claim cites a passage; every decision has a reason.

## Part 16 · Honest limitations and what comes next

| Limitation | What we'd do next |
|---|---|
| Identification, not authentication | SSO / OAuth with the same role model |
| SQLite, single instance | PostgreSQL, a job queue for long runs, horizontal scaling |
| One item, five suppliers, three documents (MVP scope set by the BRD) | Load real master data (ERP) and a larger document library; the pipeline is the same |
| Model output varies run to run | Already contained by deterministic checks; could add caching or a second model for drafting |
| Groq rate limit (8,000 tokens a minute on this account) | A higher tier or a queue; the backend already waits and fails safely |
| No predictive delay model | Deliberately out of scope (BRD); a forecast could feed the risk score later |
| Dashboards summarise recent cases (20, or 40 for activity) | Aggregate endpoints in the backend |
| No consultation-request workflow | Notifications and expert replies, if the business wants them |

---

## Part 17 · Judge questions, with answers

**About the product and the business**
1. **"Who is this for?"** Supply-chain teams in manufacturing or distribution that face supplier disruptions and must respond quickly within budget and policy, and must be able to show why.
2. **"What's the value?"** Speed (minutes instead of hours to get options), correctness (no plan reaches the manager unless it passes four hard rules and is evidence-backed), and auditability (every decision has its reason and evidence).
3. **"Why not just use ChatGPT?"** A chatbot can invent suppliers, miscount costs or cite clauses that don't exist. In NEXUS the model only proposes. NEXUS recalculates everything, checks the rules and verifies every citation against approved documents, and a person decides.
4. **"Does NEXUS make the decision?"** No. It never selects a plan. The comparison rank is information only. Only a Supply-Chain Manager can approve, and only an eligible plan, with a reason.
5. **"What if no good plan exists?"** NEXUS doesn't lower the bar. It redrafts once automatically, then hands the case to a manager for further review: draft again, close, or escalate, with the reason recorded. The **Recovery Advisor** then shows exactly what would have to change, for example "$41,500 instead of $30,000", and what policy says about it. (Show WALK-102.)
6. **"Is the data real?"** No. It's synthetic, by design, and clearly labelled. The workflow, checks and decisions are real and run live.

**About AI and trust**
7. **"What exactly does the language model do?"** Three narrow jobs:
   - it drafts alternative plans: which approved suppliers, how many units, which freight, and which passages justify them;
   - it answers document questions;
   - in the Recovery Advisor, it judges what policy says about a calculated change, with citations.

   Nothing else: every figure is calculated and every rule is checked in code.
8. **"How do you stop hallucination?"** Four layers:
   - the model can only cite passages retrieved for this case;
   - each claim needs a passage carrying the right permission tag;
   - all numbers are recalculated deterministically;
   - plans failing any check or evidence test can't be approved.
9. **"What if the model output is malformed?"** It's validated against a schema. Invalid output goes to further review (`model_output_invalid`); nothing is guessed.
10. **"How do you know a document is still valid?"** The backend checks approval, version, effective date, expiry and review date for the relevant date. A stale document isn't usable evidence. Q&A says *Insufficient Evidence* rather than answering from it.
11. **"What's 'evidence-supported'?"** Every material claim cites at least one usable passage that carries the required permission. For example, air freight needs a passage permitting expedited air freight, which the procedure allows only for high or critical severity.
12. **"Why both checks and evidence?"** A plan can be arithmetically fine but not permitted by policy, or permitted but over budget. Both must hold, and the UI shows them separately so the manager can see which failed.

**About the technology**
13. **"Why LangGraph?"** The process has branches, bounded loops and human pauses. LangGraph gives an explicit state machine, and its SQLite checkpointer lets a run pause at approval and resume exactly where it stopped, even after a restart (covered by an integration test).
14. **"Why FAISS and MiniLM, not a cloud vector DB?"** Local, fast, free and reproducible. 384-dimensional embeddings are enough for a focused document set. The BRD fixes one embedding model and one store.
15. **"How is retrieval done?"** The documents are chunked (700 characters, 80 overlap) and embedded. Per topic NEXUS retrieves the top 3 passages, keeps those above a 0.30 similarity, and applies validity rules.
16. **"How is risk calculated?"** The quantity-weighted mean of (supplier risk + freight risk) ÷ 2, on a 1–5 scale; on-hand stock carries no supply risk.
17. **"How are plans ranked?"** 0.4 cost + 0.3 lead time + 0.3 risk, min-max normalised across the eligible plans; lower ranks first. It's for information only.
18. **"What happens with two identical plans?"** Plans that are the same in substance count as one (distinctness), so the model can't satisfy "at least two" with duplicates.
19. **"How do you handle rate limits?"** The backend estimates tokens before calling. It waits once if the window is short, and if that still doesn't fit the time budget it stops safely with reason *rate limited*. A manager can then draft again.
20. **"Is the API key safe?"** It's held as a secret type, never logged, returned or stored, and kept in a gitignored file. The admin view shows only whether it's configured.
21. **"How are roles enforced?"** In the backend, on every endpoint. The frontend hides what you can't do, but even a crafted request gets a 403. Verified for every non-manager role.

**About scale and the future**
22. **"Can it scale?"** The architecture separates the workflow, storage, retrieval and model. For production: PostgreSQL, a task queue for runs, multiple API instances, and a managed vector store. The logic doesn't change.
23. **"How would it connect to real systems?"** Master data (suppliers, stock, freight) comes from ERP or WMS through the same data-loading interface. Documents come from a document management system through the ingestion pipeline with approval metadata.
24. **"What about other disruption types?"** The disruption type is free text; the checks are generic (units, dates, money, approval). New permissions would come from new approved documents.
25. **"What did you deliberately not build?"** Autonomous ordering (a human must decide), a predictive delay model (out of BRD scope), document editing inside the tool (governance), and fake consultation requests (no such backend workflow).

**Curveballs**
26. **"Why is DEMO-001 not approved yet?"** It's kept awaiting approval so the live approval can be shown on official data at any time. The walkthrough environment covers the approved path.
27. **"The plans changed since your last run, why?"** The drafting model isn't deterministic. The rules applied to its output are. The same signal always goes through the same checks.
28. **"Can a manager override a failed check?"** No. There's no override path. Ineligible plans can't be selected, and the backend refuses them.
29. **"Why does an expert not approve?"** Advice and accountability are separated: the expert advises, and the manager decides and owns the decision.
30. **"What if the documents are outdated?"** A stale document isn't usable. Plans relying on it fail evidence, and the case goes to further review (reason *stale source*) rather than proceeding on outdated policy.

**About the Recovery Advisor**
31. **"Isn't this just relaxing the rules?"** No. Nothing is relaxed. The options are computed on a hypothetical copy of the case and can never be approved. A real change needs a revised disruption report, which goes through every check again.
32. **"Why not let the model suggest the fix?"** Because models are unreliable at arithmetic. The search is exhaustive over supplier and freight choices and exact; the model only interprets policy, which is the part that needs language understanding.
33. **"What stops the model inventing a number or a clause?"**
    - option and passage IDs are enums in the schema;
    - citations must be usable passages of this run;
    - any number in its explanation must match the calculation;
    - two hard rules override it: an unapproved supplier is never permitted, and a notice-bound value is never "permitted".
34. **"Is the search optimal?"** It's exhaustive over which suppliers and which freight to use, and cheapest-first within that, which is cost-optimal for a given set of shipments. It doesn't explore every possible split of quantities between suppliers; the design document says so. An optimiser (for example OR-Tools) would be the next step for larger supplier sets.
35. **"Why offer the unapproved supplier at all?"** Because it's the first thing a manager would ask about. Showing it as *not permitted*, with the policy citation, answers the question before it's asked.
36. **"What if the model is unavailable?"** The analysis is still stored and shown with the calculated options and *Policy check unavailable*. Nothing is guessed.
37. **"Can't anyone just pick the Administrator and change things?"** Yes, in this demo: the selector identifies, it doesn't authenticate (BRD decision A9), and we say so. What we did build is the part that stays in production: role checks on every request and in the database, a reason for every change, an append-only history, no self-changes, the last administrator protected, and no access to the API key or evidence settings. Production puts SSO in front of the same roles.
38. **"What happens to running cases when a setting or document changes?"** Nothing. A case keeps the settings it started with and the evidence it retrieved. A new document version can only help a case stopped for a document problem, which may then *search the documents again*.
39. **"Why doesn't the Administrator approve documents?"** Separation of duties: IT runs the platform, the business owns its knowledge. The Domain Expert decides, and not on a draft they prepared themselves.
40. **"How accurate is it?"** Retrieval is measured with `backend/scripts/evaluate_retrieval.py` on 36 labelled questions: the right passage came first every time (hit@1 = 1.0, MRR = 1.0), and the evidence status agreed with the labels on every question. The set and the documents are small and self-written, so we use it as a regression check, not a general claim. Everything after the model is deterministic and covered by more than 1,100 automated tests.
41. **"How would you make a change without breaking anything?"** Put the rule in one place (the rule engine, the workflow or one screen), start with a test, keep a new rule off until it's switched on deliberately, and run the full suites (about 80 s backend, 90 s frontend). The database also enforces the key rules, so a mistake in code can't make an ineligible plan approvable. See the change-request playbook.

---

## Part 18 · Presentation-day coaching

- **Lead with the problem, not the technology.** Spend the first minute on why disruptions are hard and costly.
- **Narrate the principle at each step:** "the model proposes", "the rules decide eligibility", "the manager decides", "it's all on record".
- **When something is slow,** say what's happening: "it's drafting plans with the model now". Live is more convincing than a recording.
- **When you don't know an answer,** say what NEXUS guarantees and where to look: "the checks are in the constraint service; let me show the result on screen."
- **Never claim more than it does:** synthetic data, identification not authentication, MVP scope.
- **Timing:** practise to 14 minutes, which leaves about a minute of buffer. If behind schedule, shorten section 10 (Q&A and admin) first, then skip WALK-103 at the end of section 8b. Don't cut the Recovery Advisor: it's the strongest answer to "how much AI is there?"
- **Before you start,** run the [checklist](demo_checklist.md). Keep the [recovery plan](recovery_plan.md) open.

**Eleven facts to know cold:**
1. 8 business nodes plus 2 control nodes.
2. The model has three narrow jobs: drafting plans, document Q&A, and the Recovery Advisor's policy assessment.
3. Four checks: stock, delivery date, spend limit, approved supplier.
4. Eligible = 4 checks AND evidence support.
5. At least 2 distinct eligible plans, otherwise redraft (max 2 attempts), then further review.
6. Ranking: 0.4 cost, 0.3 lead time, 0.3 risk, information only.
7. Only the Supply-Chain Manager decides, with a reason of at least 10 characters.
8. Three approved documents; MiniLM 384-dim; FAISS; top-3; similarity 0.30.
9. WALK-101 worked example: $41,500, 10 Dec, risk 1.875.
10. Tests: 904 backend in the default suite (plus the integration and live groups), 154 frontend.
11. Recovery Advisor on WALK-102: cheapest compliant plan $38,000; two plans need $41,500; or 800 of 1,000 units within $30,000; Dunmore never permitted; 15 supplier-and-freight combinations checked.
