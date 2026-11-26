/**
 * Case summary: the first thing every role sees on a case. A compact status strip (what is happening, who acts,
 * the next action) and the key facts as tiles. Explanations sit behind an "i". Everything comes from backend values:
 * the run status, the pending action, the recorded decisions, the selected plan and ``report_available``.
 * Nothing is predicted or recommended.
 */
import type { ReactNode } from "react";
import { AlertTriangle, ArrowRight, CalendarClock, CheckCircle2, CircleSlash, Factory, FileCheck2, Hourglass, Loader2,
  Package, Scale, UserRound, Wallet } from "lucide-react";
import type { Proposal, RunDetail, RunHistory } from "@/api/types";
import { Badge, Button, InfoTip } from "@/components/ui";
import { cx } from "@/lib/cx";
import { formatCents, formatDate, formatDateTime, personName } from "@/lib/format";
import { severityMeta } from "@/lib/status";
import { DECISION_LABELS, REPORT_READY, REVIEW_ACTION_PHRASES, REVIEW_REASON_EXPLANATIONS, REVIEW_REASON_SHORT,
  STATUS_META, stageLabel, TERMS } from "@/lib/vocabulary";
import s from "./workspace.module.css";

export interface NextStep {
  /** What is happening now, in a few words. */
  headline: string;
  /** One short line under the headline (reason, plan title, who and when), or null. */
  sub: string | null;
  /** The explanation, shown behind the "i" (backend values only). */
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
    return { whoActs: meta.whoActs, headline: "Ready for a decision", sub: `${plural(n, "eligible plan", "eligible plans")}`,
      detail: `${n === 1 ? "It" : "Each"} passed all four company checks and has approved supporting documents. NEXUS does not choose a plan.` };
  }
  if (d.status === "manual_review" && pa?.kind === "manual_review") {
    const code = pa.reason_code ?? "";
    const rd = pa.detail ?? {};
    const counts = typeof rd.feasible_count === "number"
      ? ` In the last attempt, ${plural(rd.feasible_count, "plan was", "plans were")} eligible for approval${typeof rd.distinct_feasible_count === "number" && rd.distinct_feasible_count !== rd.feasible_count ? ` (${rd.distinct_feasible_count} distinct)` : ""}.`
      : "";
    const options = pa.allowed_actions.map((a) => REVIEW_ACTION_PHRASES[a] ?? a.replace(/_/g, " "));
    return { whoActs: meta.whoActs, headline: "Further review needed", sub: REVIEW_REASON_SHORT[code] ?? code.replace(/_/g, " "),
      detail: `${REVIEW_REASON_EXPLANATIONS[code] ?? ""}${counts} A Supply-Chain Manager can now ${joinOr(options)}.`.trim() };
  }
  if (d.status === "in_progress") {
    return { whoActs: null, headline: "NEXUS is working", sub: d.current_node ? stageLabel(d.current_node) : null,
      detail: "This page updates when the step finishes." };
  }
  if (d.status === "completed") {
    const plan = d.scenarios.find((x) => x.scenario_id === d.selected_scenario_id);
    const title = plan ? (plan.proposal as unknown as Proposal).title : null;
    const approval = decisions.find((x) => x.decision === "approve");
    return { whoActs: null, headline: "Plan approved", sub: title ? `“${title}”` : null,
      detail: approval ? `Approved by ${who(approval.actor_id)} on ${formatDateTime(String(approval.decided_at))}.` : null };
  }
  if (d.status === "closed" || d.status === "escalated") {
    return { whoActs: null, headline: meta.label,
      sub: last ? `${DECISION_LABELS[String(last.decision)] ?? String(last.decision)} by ${who(last.actor_id)}` : null,
      detail: last ? `${formatDateTime(String(last.decided_at))}: “${String(last.rationale)}”` : meta.meaning };
  }
  if (d.status === "failed") {
    return { whoActs: null, headline: "Could not be processed", sub: d.error?.code ? d.error.code.replace(/_/g, " ").toLowerCase() : null,
      detail: d.error ? `${d.error.message} Submit a corrected report to try again.` : meta.meaning };
  }
  return { whoActs: meta.whoActs, headline: meta.label, sub: null, detail: meta.meaning };
}

const STATE_ICON: Record<string, { icon: ReactNode; tone: string }> = {
  awaiting_approval: { icon: <Scale size={20} />, tone: "warn" },
  manual_review: { icon: <AlertTriangle size={20} />, tone: "warn" },
  in_progress: { icon: <Loader2 size={20} className="nx-spin" />, tone: "info" },
  completed: { icon: <CheckCircle2 size={20} />, tone: "ok" },
  closed: { icon: <CircleSlash size={20} />, tone: "neutral" },
  escalated: { icon: <Hourglass size={20} />, tone: "neutral" },
  failed: { icon: <AlertTriangle size={20} />, tone: "bad" },
};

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
  const state = STATE_ICON[d.status] ?? STATE_ICON.closed!;
  const facts: Array<{ icon: ReactNode; label: string; value: string }> = [];
  if (d.required_by_date) facts.push({ icon: <CalendarClock size={16} />, label: TERMS.requiredDate, value: formatDate(d.required_by_date) });
  if (d.required_demand_units != null) facts.push({ icon: <Package size={16} />, label: "Quantity", value: `${d.required_demand_units.toLocaleString()} units` });
  if (typeof c.approved_spend_limit_cents === "number") facts.push({ icon: <Wallet size={16} />, label: "Spend limit", value: formatCents(c.approved_spend_limit_cents) });
  if (d.affected_supplier_id) facts.push({ icon: <Factory size={16} />, label: "Affected supplier", value: (d.affected_supplier_name ?? d.affected_supplier_id).replace(/\s*\(synthetic\)/i, "") });
  if (sev) facts.push({ icon: <AlertTriangle size={16} />, label: "Severity", value: sev.label });

  return (
    <section className={cx(s.summary, youAct && s.summaryAction)} aria-label="Case summary">
      <div className={s.summaryStrip}>
        <span className={cx(s.stateIcon, s[`state-${state.tone}`])} aria-hidden="true">{state.icon}</span>
        <div className={s.summaryText}>
          <p className={s.summaryHeadline}>
            {step.headline}
            {step.detail && <InfoTip label={step.headline}>{step.detail}</InfoTip>}
          </p>
          {step.sub && <p className={s.summarySub}>{step.sub}</p>}
        </div>
        <div className={s.summaryWho}>
          {step.whoActs
            ? youAct ? <span className={s.whoYou}><UserRound size={13} aria-hidden="true" />You act</span>
              : <span className={s.whoOther} title="No action is needed from you"><UserRound size={13} aria-hidden="true" />Waiting for {step.whoActs}</span>
            : <span className={s.whoNone}>No action needed</span>}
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
        <dl className={s.factTiles}>
          {facts.map((f) => (
            <div key={f.label} className={s.factTile}>
              <dt><span className={s.factIcon} aria-hidden="true">{f.icon}</span>{f.label}</dt>
              <dd>{f.value}</dd>
            </div>
          ))}
        </dl>
      )}
    </section>
  );
}
