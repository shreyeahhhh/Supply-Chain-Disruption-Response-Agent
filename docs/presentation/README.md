# Presentation pack

| Document | Purpose |
|---|---|
| [Walkthrough environment](../../backend/docs/walkthrough_environment.md) | Separate, resettable dataset: setup, reset and reload |
| [Presentation script](presentation_script.md) | 14–15-minute talk (including the Recovery Advisor): what to say, show, do and what judges see |
| [Technical checklist](demo_checklist.md) | Before, during and after the presentation |
| [Recovery plan](recovery_plan.md) | Response times, Groq limits, restarts, reset, labelled backups |
| [Architecture diagram](architecture.svg) | One-screen architecture for section 1b (opens in any browser) |
| [Change-request playbook](change_request_playbook.md) | Where each likely change lives, how to make it safely, what to say; one change rehearsed |
| [Verification record](verification.md) | The end-to-end run, states verified and test results |
| [Presentation guide](presentation_guide.md) | The whole project explained, from the business problem to the formulas, plus judge questions with answers |

## Capability coverage, case by case

Every row is a real record in the walkthrough environment, created through the application workflow and permitted APIs. "Live" means it's created during the talk.

| Capability | Where it's shown | Case | Created by |
|---|---|---|---|
| Disruption submitted and processed | Report a disruption → live progress → case opens | Live case (WALK-104 as backup) | Business User, guided form (`POST /cases`) |
| Supplier, inventory and logistics context | Case → Summary | Live / any WALK case | Supplier Context node |
| Approved evidence retrieved | Case → Supporting documents; passage drawer | Live / WALK-101 / WALK-104 | Policy Retrieval node (FAISS over the approved pack) |
| Multiple feasible scenarios | Case → Response plans; manager overview comparison | WALK-101, WALK-104, live | Scenario Generation (Groq) + Constraint Validation + Risk Comparison |
| Scenario failing deterministic checks | Response plans → failed *spend limit* check with values | WALK-102 (spend), WALK-103 (delivery date) | Constraint Validation (deterministic) |
| Manager approval, human in the loop | Decisions tab → select, reason, confirm | Live / WALK-104 (live action); WALK-101 (prepared) | `POST /runs/{id}/decision` (Supply-Chain Manager only) |
| Final report with evidence | Final report tab | WALK-101; the case approved live | Reporting node after approval |
| Further / manual review | Further review tab: reason, redraft history, allowed actions | WALK-102 (open), WALK-103 (closed) | Bounded automatic redraft → manual review; `POST /runs/{id}/manual-review` |
| Domain Expert consultation | WALK-102 further review; Domain Expert overview | WALK-102 | `POST /runs/{id}/manual-review/consultations` |
| Recorded decisions and audit history | Compliance overview; Activity History | All cases | Recorded node events, decisions, consultations |
| Document Q&A with sources | Ask Documents: evidenced question | n/a (live) | `POST /knowledge/ask` |
| Insufficient-evidence handling | Ask Documents: warranty question | n/a (live) | `POST /knowledge/ask` (status *Not Evidenced* / *Insufficient Evidence*) |
| Role permissions | Role switcher; non-manager decision attempts refused (403) | All | Backend role checks |
| Platform readiness, document index | Administrator overview; System Health | n/a | `GET /ready`, `GET /knowledge/sources` |
| Knowledge approval (Domain Expert, four eyes, re-index) | Knowledge & Documents → Awaiting approval | SOP-DISR-001 v2 (approve last) | `POST /knowledge/drafts/{doc}/{v}/approve` |
| User and settings administration | System Health → Users / Settings / History | n/a | `/admin/users`, `/admin/settings`, `/admin/events` |

## States that the workflow cannot produce on demand

- **A specific scenario outcome.** Plan drafting uses a live model, so the exact plans, costs and number of eligible plans vary from run to run. Routes are decided deterministically from those plans. If a prepared case lands in a different state, `prepare` reports it rather than forcing it. Reset and prepare again.
- **Rejected or escalated decisions.** They aren't prepared, to keep the walkthrough focused. A manager can reject or escalate live on WALK-104 or WALK-102 if the judges ask.
