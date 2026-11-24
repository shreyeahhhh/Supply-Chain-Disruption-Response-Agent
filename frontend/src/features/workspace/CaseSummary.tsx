/**
 * Case summary: the first thing every role sees on a case. It answers "what is happening, why it matters, who
 * needs to act and what to do next" using only backend values: the run status, the pending action (feasible
 * plan count, review reason, recorded detail, currently allowed actions), the recorded decisions, the selected
 * plan and ``report_available``. Nothing is predicted or recommended.
 */
import { ArrowRight, FileCheck2, UserRound } from "lucide-react";
import type { Proposal, RunDetail, RunHistory } from "@/api/types";
import { Badge, Button } from "@/components/ui";
import { formatCents, formatDate, formatDateTime, personName } from "@/lib/format";
import { severityMeta } from "@/lib/status";
import { DECISION_LABELS, REPORT_READY, REVIEW_ACTION_PHRASES, REVIEW_REASON_EXPLANATIONS, REVIEW_REASON_LABELS,
  STATUS_META, stageLabel, TERMS } from "@/lib/vocabulary";
import s from "./workspace.module.css";

export interface NextStep {
  /** What is happening now, in plain words. */
  headline: string;
  /** Why, or what it means, in one or two sentences (backend values only). */
  detail: string | null;
  /** Who needs to act next (null when nobody does). */
  whoActs: string | null;
}

function joinOr(items: string[]): string {
  if (items.length <= 1) return items[0] ?? "";
  return `${items.slice(0, -1).join(", ")} or ${items[items.length - 1]}`;
}

function plural(n: number, one: string, many: string) { return `${n} ${n === 1 ? one : many}`; }

/** Derives the next step from recorded backend state only. */
export function nextStep(d: RunDetail, history: RunHistory | undefined, names: Map<string, string>): NextStep {
  const pa = d.pending_action;
  const meta = STATUS_META[d.status];
  const decisions = [...(history?.decisions ?? [])].sort((a, b) => String(b.decided_at).localeCompare(String(a.decided_at)));
  const last = decisions[0];
  const who = (id: unknown) => personName(names.get(String(id)) ?? String(id));

  if (d.status === "awaiting_approval" && pa?.kind === "manager_approval") {
    const n = pa.feasible_scenario_ids?.length ?? d.feasible_scenario_ids.length;
    return { whoActs: meta.whoActs,
      headline: `${plural(n, "response plan is", "response plans are")} eligible for approval and ready for a decision.`,
      detail: `Eligible means ${n === 1 ? "it" : "each"} passed all four company checks and is backed by approved supporting documents. A Supply-Chain Manager now approves one plan, rejects them, or requests new plans. NEXUS does not choose a plan.` };
  }
  if (d.status === "manual_review" && pa?.kind === "manual_review") {
    const code = pa.reason_code ?? "";
    const rd = pa.detail ?? {};
    const counts = typeof rd.feasible_count === "number"
      ? ` In the last attempt, ${plural(rd.feasible_count, "plan was", "plans were")} eligible for approval${typeof rd.distinct_feasible_count === "number" && rd.distinct_feasible_count !== rd.feasible_count ? ` (${rd.distinct_feasible_count} distinct)` : ""}.`
      : "";
    const options = pa.allowed_actions.map((a) => REVIEW_ACTION_PHRASES[a] ?? a.replace(/_/g, " "));
    return { whoActs: meta.whoActs,
      headline: `Needs further review: ${(REVIEW_REASON_LABELS[code] ?? code.replace(/_/g, " ")).replace(/^./, (c) => c.toLowerCase())}.`,
      detail: `${REVIEW_REASON_EXPLANATIONS[code] ?? ""}${counts} A Supply-Chain Manager can now ${joinOr(options)}.`.trim() };
  }
  if (d.status === "in_progress") {
    return { whoActs: null, headline: "NEXUS is working on this case.",
      detail: d.current_node ? `Current step: ${stageLabel(d.current_node)}. This page updates when the step finishes.` : meta.meaning };
  }
  if (d.status === "completed") {
    const plan = d.scenarios.find((x) => x.scenario_id === d.selected_scenario_id);
    const title = plan ? (plan.proposal as unknown as Proposal).title : null;
    const approval = decisions.find((x) => x.decision === "approve");
    return { whoActs: null,
      headline: title ? `Plan approved: “${title}”.` : "A response plan was approved.",
      detail: approval ? `Approved by ${who(approval.actor_id)} on ${formatDateTime(String(approval.decided_at))}.` : null };
  }
  if (d.status === "closed" || d.status === "escalated") {
    return { whoActs: null, headline: `${meta.label}.`,
      detail: last ? `${DECISION_LABELS[String(last.decision)] ?? String(last.decision)} by ${who(last.actor_id)} on ${formatDateTime(String(last.decided_at))}: “${String(last.rationale)}”` : meta.meaning };
  }
  if (d.status === "failed") {
    return { whoActs: null, headline: "This disruption report could not be processed.",
      detail: d.error ? `${d.error.message} Submit a corrected report to try again.` : meta.meaning };
  }
  return { whoActs: meta.whoActs, headline: meta.label, detail: meta.meaning };
}

export function CaseSummary({ detail: d, history, names, canDecide, onOpen, activeTab }: {
  detail: RunDetail;
  /** The tab currently shown; the summary does not offer a button to the tab already open. */
  activeTab?: string;
  history: RunHistory | undefined;
  names: Map<string, string>;
  canDecide: boolean;
  onOpen: (tab: string) => void;
}) {
  const step = nextStep(d, history, names);
  const pa = d.pending_action;
  const c = (d.case ?? {}) as Record<string, unknown>;
  const sev = severityMeta(d.severity);
  const youAct = !!pa && canDecide;
  const facts: Array<[string, string]> = [];
  if (d.required_by_date) facts.push([TERMS.requiredDate, formatDate(d.required_by_date)]);
  if (d.required_demand_units != null) facts.push(["Quantity needed", `${d.required_demand_units.toLocaleString()} units`]);
  if (typeof c.approved_spend_limit_cents === "number") facts.push(["Approved spend limit", formatCents(c.approved_spend_limit_cents)]);
  if (d.affected_supplier_id) facts.push(["Affected supplier", (d.affected_supplier_name ?? d.affected_supplier_id).replace(/\s*\(synthetic\)/i, "")]);
  if (sev) facts.push(["Severity", sev.label]);

  return (
    <section className={youAct ? s.summaryAction : s.summary} aria-label="Case summary">
      <div className={s.summaryMain}>
        <div className={s.summaryLabel}>{d.status === "in_progress" ? "What is happening" : step.whoActs ? "What happens next" : "Outcome"}</div>
        <p className={s.summaryHeadline}>{step.headline}</p>
        {step.detail && <p className={s.summaryDetail}>{step.detail}</p>}
        <div className={s.summaryWho}>
          <UserRound size={14} aria-hidden="true" />
          {step.whoActs
            ? youAct ? <span><strong>You</strong> ({step.whoActs}) need to act.</span>
              : <span><strong>{step.whoActs}</strong> needs to act. No action is needed from you.</span>
            : <span>No one needs to act.</span>}
          {d.report_available && <Badge tone={REPORT_READY.tone} dot>{REPORT_READY.label}</Badge>}
        </div>
        <div className={`${s.summaryActions} nx-no-print`}>
          {youAct && activeTab !== "decision" && (
            <Button variant="primary" icon={<ArrowRight size={15} />} onClick={() => onOpen("decision")}>
              {pa!.kind === "manager_approval" ? "Review plans and decide" : "Resolve further review"}
            </Button>
          )}
          {d.report_available && activeTab !== "report" && (
            <Button variant={youAct ? "secondary" : "primary"} icon={<FileCheck2 size={15} />} onClick={() => onOpen("report")}>Open final report</Button>
          )}
          {!youAct && pa?.kind === "manager_approval" && (
            <Button variant="secondary" onClick={() => onOpen("plans")}>View the response plans</Button>
          )}
        </div>
      </div>
      {facts.length > 0 && (
        <dl className={s.summaryFacts}>
          {facts.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}
        </dl>
      )}
    </section>
  );
}
