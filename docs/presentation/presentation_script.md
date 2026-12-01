# NEXUS: presentation script (14–15 minutes)

**One business problem, end to end:** Aurora Precision Valves, the sole supplier of the V200 industrial control valve, has shut its plant. Demo Plant needs 1,000 valves by a fixed date, within an approved budget. We follow that disruption from the first report to an approved, evidence-backed response, and then show how the record holds up to audit.

**Environment:** walkthrough environment at http://localhost:5175 (header shows *Walkthrough environment*). Prepared cases:

| Case | State | Used for |
|---|---|---|
| WALK-101 | Plan approved, final report | Final report; recorded approval |
| WALK-102 | Open further review, Domain Expert consultation recorded, one recovery analysis (prepared in the checklist) | A plan failing a check; further review; **Recovery Advisor**; expert workspace |
| WALK-103 | Further review closed by the manager | A recorded further-review decision |
| WALK-104 | Awaiting manager approval | Live approval (backup if the live submission is slow) |
| *Live case* | Submitted during the talk | Submission, live progress, evidence, plans |
| SOP-DISR-001 v2 | Draft awaiting the Domain Expert (**approve it only in section 10**) | Knowledge governance |

Before you start: run through the [checklist](demo_checklist.md). Keep the [recovery plan](recovery_plan.md) open in a second window, and [architecture.svg](architecture.svg) in a browser tab next to the app. For background and answers to judges' questions, see the [presentation guide](presentation_guide.md); if the jury gives a change request, use the [change-request playbook](change_request_playbook.md).

**The principle to repeat at every step:** the model proposes, deterministic rules decide what's eligible, a person decides what happens, and everything is recorded with its evidence.

---

### 1 · Entry page and product value (0:00–0:45)

- **Screen:** http://localhost:5175 (entry page, top).
- **Say:** "NEXUS handles supply-chain disruptions. A disruption comes in. NEXUS gathers the supplier context, finds the approved company documents that apply, drafts response plans, and checks every plan against company rules. A manager then makes the decision. Everything you'll see runs live on synthetic data."
- **Do:** Let the example agent run play through once (about 7 s): disruption received → context → evidence → plans → rules checked → awaiting manager. Point at the four facts: "Four rule checks on every plan, every claim checked against an approved document, and no plan is ever approved without a manager."
- **Judges see:** The product's purpose, its real workflow and its guarantees on one screen.
- **Capability:** The six workflow stages, deterministic validation and human approval (BRD workflow).

### 1b · How it's built (0:45–1:30)

- **Screen:** Switch to the browser tab with `docs/presentation/architecture.svg`.
- **Say:** "Three layers. A React front end with one workspace per role, and a FastAPI back end that checks the role on every request. In the middle, a LangGraph agent with eight steps: it pauses for the manager and resumes even after a restart. On the right, the services. Green is plain code: retrieval over approved documents with FAISS, and the rule engine that recalculates every figure. Amber is the language model, used in four places where language really matters: drafting plans, reading supplier notices, answering policy questions, and judging policy for a change. White is a person. Everything is recorded in SQLite, and the key rules are enforced in the database too."
- **Do:** Trace the eight steps with the cursor; point at amber (model), green (code) and white (manager). End on the headline: *The model proposes · code checks · people decide.*
- **Judges see:** The architecture and the main design choice on one screen.
- **Capability:** Architecture understanding; why AI is used only where it adds value.

### 2 · A Business User reports the disruption (1:30–3:15)

- **Screen:** In the account panel on the right → **Business User** → *Continue as Business User*. On the overview, click **Report a disruption**.
- **Say:** "Our business user has just received this letter from Aurora: a fire, force majeure, no V200 valves until further notice. Instead of retyping it, they drop it into NEXUS."
- **Do (Notice Reader, ≈ 40 s):**
  1. On the card *Start from a supplier notice*, click **Choose file** and pick `backend/data/notices/aurora_force_majeure.pdf` (keep the folder open beforehand). It reads in about 3 seconds.
  2. Hover **Can still deliver: 0 units**: the words "unable to ship any units" light up in the letter. "Every value NEXUS filled in is tied to the letter's own words, checked by code. If it can't find the words, it leaves the field empty."
  3. Point at **Your decisions**: "The required date, the budget and the reference are ours. NEXUS never takes them from a supplier's letter." Point at *Suggests high*: "Severity is only a suggestion, because it decides whether air freight is allowed."
  4. Click **High**. Required date: **the presentation date + 20 days**. Spend limit: **50000**. Reference: **Suggest**. Click **Continue**.
  5. On the review step, click **Submit disruption report**.
- **Judges see:** The live progress list: *Check the report → Gather supplier data → Find supporting documents → Draft response plans → Check plans against company rules → Compare plans*. Each step turns *Done* as the backend records it. Then the page opens the new case with a confirmation.
- **Say while it runs (30–90 s):** "These steps are not an animation. Each one appears when the backend records it. Plan drafting uses a language model; everything after it is deterministic."
- **Capability:** Notice Reader (span-grounded extraction with verification, buyer decisions never from the notice); guided intake with validation; the real LangGraph workflow; recorded node events.
- **If the notice can't be read** (model busy): say "The reader is busy, so we'll type it, which takes a minute," and use the form: *What happened*: **Supplier plant shutdown**, **Aurora Precision Valves**, **0** units, **V200 valve**, severity **High** · *What you need*: **1000**, required date **+20 days** · *Budget*: **50000**, **Suggest a reference** · *Review*: **Submit**.
- **Note:** reading the notice and drafting plans share the Groq per-minute window. If the submission waits a little longer than usual, keep talking over the progress list; it is the backend waiting for the window, not a fault.
- **If it takes longer than 2 minutes:** say "The model service is busy, so let's continue with the same disruption reported earlier this morning," and open **WALK-104**. See the recovery plan.

### 3 · Approved evidence (3:15–4:30)

- **Screen:** The new case (or WALK-104) → **Supporting documents** tab.
- **Say:** "NEXUS only uses approved, current documents: the supplier contract, the disruption procedure and the supplier policy. Every passage it relies on is listed, with its document, version and section."
- **Say (one line):** "We measure retrieval: on 36 labelled questions, the right passage came first every time. It's a small, self-written set, so we treat that as a regression check, not a general accuracy claim."
- **Do:** Point at the "topics backed" summary (6 of 6 in the verified run), then click **Read passage** on the Aurora contract (section 3, *Force majeure and alternate sourcing*). A side panel shows the exact text, approval and validity.
- **Judges see:** Retrieved passages with document ID, version and validity; the full passage in a drawer, without leaving the case.
- **Capability:** Retrieval over the approved knowledge pack (FAISS + MiniLM), document governance, source traceability.

### 4 · Response scenarios and trade-offs (4:30–5:45)

- **Screen:** **Response plans** tab.
- **Say:** "The model drafted several alternative plans: different suppliers, quantities and freight. For each one NEXUS calculates the cost, the latest delivery date and a risk score. The model doesn't calculate these figures."
- **Do:** Compare two plans: cost against the $50,000 limit, delivery date against the required date, risk.
- **Judges see:** Plans side by side with figures, comparison rank and rationale.
- **Capability:** Scenario generation (Groq); deterministic cost, lead-time and risk calculation; comparison of eligible plans.

### 5 · Deterministic validation, including a failing plan (5:45–6:45)

- **Screen:** Switch to **WALK-102** (Disruption cases → WALK-102) → **Response plans**.
- **Say:** "Here the approved budget was only $30,000. Every plan NEXUS drafted costs more, so each one fails the spend check. That's a deterministic rule, not a judgement by the model. The explanation shows the actual figures."
- **Do:** Open a failing plan; show the failed *Within the approved spend limit* check with observed and threshold values, and the other three checks.
- **Judges see:** The four checks (stock, required date, spend limit, approved supplier), shown separately from evidence support, with the real values behind each failure.
- **Capability:** Deterministic validation (BRD 5.1). A plan is eligible only if all four checks pass *and* it is evidence-supported.

### 6 · The manager decides: human in the loop (6:45–8:45)

- **Screen:** Account menu (top right) → **Supply-Chain Manager** (one click).
- **Say:** "Now the person who's accountable. The decision centre puts the most urgent decisions first and compares the eligible plans for the case at the top."
- **Do:**
  1. Point at the workload tiles, the plan comparison (cost against the limit marker, delivery, risk, checks) and the required-date bars.
  2. Open the live case (or **WALK-104**) → **Decisions** tab.
  3. Select a plan. Type a reason that matches the figures on screen (plans vary from run to run), for example: *"Arrives five days early and stays within budget; lowest risk of the eligible plans."* Click **Approve selected plan**, then **Approve plan** in the confirmation dialog.
- **Say:** "NEXUS never picks a plan. The comparison rank is information only. Only eligible plans can be selected, and a reason is required. Reject or request new plans would be recorded the same way."
- **Judges see:** The confirmation dialog, then the outcome: *Plan approved*, approved by Supply-Chain Manager A, *Final report ready*.
- **Capability:** Human-in-the-loop approval (LangGraph interrupt and resume), role permissions, rationale capture.

### 7 · The evidence-backed final report (8:45–9:45)

- **Screen:** **Open final report** on the case just approved. If you used WALK-104, use that case; **WALK-101** is a prepared alternative.
- **Say:** "The final report records the disruption, the approved plan with its figures and check results, the supporting passages, and who decided what, when and why."
- **Do:** Scroll through the sections; open one cited passage.
- **Judges see:** A stored report generated from the approved plan, with citations.
- **Capability:** Report generation after approval; evidence carried through to the outcome.

### 8 · Further review (9:45–10:30)

- **Screen:** **WALK-102** → **Further review** tab (still as the Supply-Chain Manager).
- **Say:** "When fewer than two distinct plans pass, NEXUS doesn't lower the bar. It redrafts automatically, and then hands the case to a manager. Here a Domain Expert's advice is already on record. The manager can draft new plans, close the case or escalate it. NEXUS offers only the actions that apply to this reason; searching the documents again isn't offered here, because the evidence wasn't the problem."
- **Do:** Show the reason, the allowed actions with their consequences, and the recorded consultation in the decision record.
- **Capability:** Bounded regeneration, the manual-review route, recorded consultation, no rule relaxation.

### 8b · Recovery Advisor: what would it take? (10:30–11:45)

- **Screen:** Same tab, scroll to **Recovery options**.
- **Say:** "Telling a manager 'nothing fits' isn't much help. The next question is always: what would it take? So NEXUS works it out. It tries every combination of approved supplier and freight that the documents back up, on a hypothetical copy of the case, and runs the same four checks. Then it asks the model one narrow question: what do our approved documents say about making that change?"
- **Do:**
  1. Point at the *Hypothetical options* label: "These can never be approved. Nothing in the case changes."
  2. **Raise the approved spend limit:** read the line *Spend limit $30,000 → $41,500 (cheapest compliant plan $38,000)* and the two resulting plans underneath. "Those figures come from the calculator, not the model." Point at the policy badge (expected: *Needs new authorisation*) and click its citation chip: the supplier policy passage on the approved spend limit opens.
  3. **Accept a smaller quantity now:** *800 of 1,000 units on time within the limit*.
  4. **Use a supplier that is not approved:** Dunmore would be cheaper, but the badge is *Not permitted*. If the card shows *NEXUS rule applied*, say: "Even if the model got this wrong, a rule overrides it: an unapproved supplier is never permitted."
  5. *(Optional, 10 s)* Click **Prepare revised report** on the spend-limit card: the report form opens with $41,500 filled in and a note that the original case must be closed first. Go back with the browser's Back button, without submitting.
- **Say:** "NEXUS didn't relax a single rule. It calculated exactly what would have to change, checked those changes against policy with citations, and handed the choice back to the manager. Any number the model writes must match the calculation, or its explanation is rejected."
- **Judges see:** Exact figures, cited policy judgements, a rule override, and nothing approvable.
- **Capability:** Deterministic search plus constrained LLM reasoning over policy (strict schema, citation enums, number guard, rule overrides); advisory only, stored for audit.
- **Live or prepared:** the analysis was run once during preparation, so it's already on screen. Present it as "run before the session", which is true. Click **Analyse again** live only if the live submission in step 2 was quick and at least two minutes have passed since any other model call. If a live re-run shows *Policy check unavailable*, say: "The model service is busy, so NEXUS shows only the calculated options. It never guesses." The figures stay exact.
- **WALK-103** *(skip if short of time)*: show the closed outcome with the manager's reason.

### 9 · Compliance: decisions and audit history (11:45–13:00)

- **Screen:** Account menu → **Compliance Reviewer**.
- **Say:** "Compliance sees everything and can change nothing. The decisions recorded today, approvals against rejections, evidence coverage, and the final reports."
- **Do:** Point at the decision list with reasons and at the evidence-coverage ring. Open **Audit trail** (Activity History): events grouped by day and case. Toggle **Technical details** to show the generation attempts and token counts being revealed.
- **Judges see:** The approval you just made at the top, with its reason; a complete event history.
- **Capability:** Audit trail from recorded history; read-only role; decision traceability.

### 10 · Ask the documents, then govern them (13:00–14:30)

- **Screen:** **Ask Documents** (any role).
- **Do and say:**
  1. Click the suggested question *"When is expedited air freight allowed during a supply disruption?"* (it is sent immediately). "The answer is built only from approved passages, and every statement is cited." Open one source.
  2. Click the suggestion under *Outside the documents*: *"What is the warranty period for the V200 control valve?"* (it is sent immediately). "The documents don't cover warranties, so NEXUS says so. It doesn't make up an answer."
  3. **Who decides what the documents say (≈ 45 s).** Account menu → **Domain Expert** → **Knowledge & Documents**. "Those answers come only from approved documents. So who approves them? The Domain Expert, here in the app." The *Awaiting approval* panel shows the renewed procedure, SOP-DISR-001 v2: *Replaces v1*, review date extended. Click **Approve**, type the reason *Renewal reviewed: same sections as v1, review date extended.* and confirm **Approve and rebuild index** (about 20 s, no model call). While it runs: "Approving rebuilds the search index. If the rebuild failed, nothing would change. And whoever prepared a draft can't approve it: four eyes." When it finishes, open **SOP-DISR-001**: v2 is the current version, v1 is superseded.
  4. *(If time)* Switch to **Administrator** → **System Health** → **Users**: "Users are never deleted, only deactivated, so their decisions keep their name. You can't remove yourself or the last administrator." → **Settings**: "Five approved model and workflow settings. A change is a new version, with a reason, and only new cases use it. The API key is never shown, only whether it's configured."
- **Judges see:** The approval with its reason, the new index build, v1 superseded; the users table and settings with the key state only.
- **Capability:** Grounded Q&A with citations; the insufficient-evidence status; knowledge governance (expert approval, four eyes, re-index); administration with recorded reasons.
- **Why last:** approving changes the document set, so WALK-102 would then offer *Search documents again*. After section 8 that no longer matters. Reset the walkthrough before the next rehearsal.

### Close (14:30–15:00)

- **Say:** "One disruption, from report to an approved, evidence-backed decision. The model drafts options, deterministic rules decide what's eligible, a person decides, and everything is on record. When nothing fits, NEXUS tells the manager exactly what would have to change, and what policy says about it. And the documents behind it all are approved by the expert who owns them."
