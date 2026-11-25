/**
 * Recovery Advisor panel (docs/design/recovery_advisor.md), shown during further review when fewer than two plans
 * passed the company checks.
 *
 * Everything shown comes from the backend analysis: the figures are computed deterministically on hypothetical
 * copies of the case; the policy status, explanation and citations come from the model and are validated by the
 * backend. The options are labelled as hypothetical and can never be approved. "Prepare revised report" only opens
 * the report form pre-filled with the changed value; the user reviews and submits it.
 */
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { Compass, FilePlus2, RefreshCw } from "lucide-react";
import { ApiError } from "@/api/client";
import { runsApi } from "@/api/endpoints";
import type { PolicyStatus, RecoveryAnalysis, RecoveryAssessment, RecoveryOption, RecoveryPlan, RunDetail } from "@/api/types";
import { Badge, Button, Callout, Disclosure, Panel, type Tone } from "@/components/ui";
import { formatCents, formatDate, formatDateTime, personName } from "@/lib/format";
import { CitationChip } from "@/features/evidence/CitationChip";
import type { FormState } from "@/features/cases/NewDisruptionPage";
import s from "./workspace.module.css";

const plain = (name: string) => name.replace(/\s*\(synthetic\)/i, "");

export const POLICY_META: Record<PolicyStatus | "unavailable", { label: string; tone: Tone }> = {
  permitted: { label: "Permitted by policy", tone: "success" },
  requires_new_authorisation: { label: "Needs new authorisation", tone: "warning" },
  not_permitted: { label: "Not permitted", tone: "danger" },
  not_addressed: { label: "Not addressed by the documents", tone: "neutral" },
  unavailable: { label: "Policy assessment unavailable", tone: "neutral" },
};

const TITLES: Record<RecoveryOption["kind"], string> = {
  spend_limit: "Raise the approved spend limit",
  required_date: "Agree a later delivery date",
  quantity: "Accept a smaller quantity now",
  date_and_spend: "Move the date and raise the limit",
  unapproved_supplier: "Use a supplier that is not approved",
};

const num = (v: unknown) => (typeof v === "number" ? v : Number(v));
const units = (n: unknown) => `${num(n).toLocaleString()} units`;

/** One plain-language line saying what would have to change (backend figures only). */
export function changeLine(o: RecoveryOption): string {
  const c = o.current, r = o.required ?? {};
  switch (o.kind) {
    case "spend_limit":
      return `Spend limit ${formatCents(num(c.approved_spend_limit_cents))} → ${formatCents(num(r.approved_spend_limit_cents))}`
        + ` (cheapest compliant plan ${formatCents(num(r.cheapest_compliant_cost_cents))})`;
    case "required_date":
      return `Required date ${formatDate(String(c.required_by_date))} → ${formatDate(String(r.required_by_date))} (${r.shift_days} days later)`;
    case "quantity":
      return `${units(r.required_demand_units)} of ${units(c.required_demand_units)} on time within the limit `
        + `(${r.coverage_percent}% · shortfall ${units(r.shortfall_units)})`;
    case "date_and_spend":
      return `Required date +${r.shift_days} days (${formatDate(String(r.required_by_date))}) and spend limit `
        + `${formatCents(num(c.approved_spend_limit_cents))} → ${formatCents(num(r.approved_spend_limit_cents))}`;
    case "unapproved_supplier":
      return `${o.count ?? 0} ${o.count === 1 ? "plan" : "plans"} would pass only with ${((r.suppliers_needed as string[]) ?? [])
        .map((id) => plain(o.suppliers?.find((x) => x.supplier_id === id)?.name ?? id)).join(" or ")}`;
  }
}

function planLine(p: RecoveryPlan): string {
  const parts = [...(p.use_on_hand_units > 0 ? [`${p.use_on_hand_units.toLocaleString()} on hand`] : []),
    ...p.actions.map((a) => `${a.quantity.toLocaleString()} ${plain(a.supplier_name)} (${a.mode})`)];
  return parts.join(" + ");
}

/** The report-form values for a revised report: the original case with the option's changed value(s). */
export function revisedReport(detail: RunDetail, o: RecoveryOption): Partial<FormState> {
  const c = (detail.case ?? {}) as Record<string, unknown>;
  const r = o.required ?? {};
  const str = (v: unknown) => (v === null || v === undefined ? "" : String(v));
  const form: Partial<FormState> = {
    case_id: str(c.case_id), disruption_type: str(c.disruption_type), affected_supplier_id: str(c.affected_supplier_id),
    affected_item_id: str(c.affected_item_id), affected_supplier_remaining_capacity: str(c.affected_supplier_remaining_capacity ?? 0),
    severity: str(c.severity), signal_date: str(c.signal_date), required_by_date: str(c.required_by_date),
    required_demand_units: str(c.required_demand_units),
    approved_spend_limit: typeof c.approved_spend_limit_cents === "number" ? (c.approved_spend_limit_cents / 100).toFixed(2) : "",
    description: str(c.description),
  };
  if (typeof r.approved_spend_limit_cents === "number") form.approved_spend_limit = (r.approved_spend_limit_cents / 100).toFixed(2);
  if (typeof r.required_by_date === "string") form.required_by_date = r.required_by_date;
  if (o.kind === "quantity" && typeof r.required_demand_units === "number") form.required_demand_units = String(r.required_demand_units);
  return form;
}

export function RecoveryPanel({ detail, analyses, canAnalyse, canSubmit, names }: {
  detail: RunDetail; analyses: RecoveryAnalysis[]; canAnalyse: boolean; canSubmit: boolean; names: Map<string, string>;
}) {
  const client = useQueryClient();
  const m = useMutation({
    mutationFn: () => runsApi.analyseRecovery(detail.run_id),
    onSuccess: () => { void client.invalidateQueries({ queryKey: ["case", detail.run_id] }); },
  });
  const latest = m.data && (!analyses[0] || m.data.analysis_seq >= analyses[0].analysis_seq) ? m.data : analyses[0];
  const err = m.error instanceof ApiError ? m.error : null;
  const open = detail.pending_action?.kind === "manual_review" && detail.pending_action.reason_code === "insufficient_feasible_scenarios";
  const button = (label: string, icon = <Compass size={15} />) => (
    <Button variant={latest ? "ghost" : "primary"} size={latest ? "sm" : undefined} icon={icon} loading={m.isPending}
            loadingText="Analysing…" onClick={() => m.mutate()}>{label}</Button>
  );

  return (
    <Panel title="Recovery options"
           description="What would have to change for at least two compliant plans, and what the approved documents say about it."
           actions={latest && open && canAnalyse ? button("Analyse again", <RefreshCw size={14} />) : undefined}>
      <Callout tone="info" title="Hypothetical options">
        They are not plans eligible for approval. Nothing changes in this case: a change needs a revised disruption report,
        checked again by NEXUS from the start.
      </Callout>
      {err && <div className={s.formSpacer}><Callout tone={err.status === 429 ? "warning" : "danger"} title="No analysis was made">{err.message}</Callout></div>}
      {!latest ? (
        <div className={s.recoveryEmpty}>
          <p className={s.small}>NEXUS checks every combination of approved supplier and freight option with the four company
            checks, finds the smallest change that would give two compliant plans, then asks the language model what the
            approved documents say about that change, with citations.</p>
          {open && canAnalyse ? button("Analyse recovery options")
            : <p className={s.sub}>{open ? "A Supply-Chain Manager can request this analysis." : "No analysis was requested for this case."}</p>}
        </div>
      ) : <AnalysisView a={latest} detail={detail} canSubmit={canSubmit && open} names={names} />}
    </Panel>
  );
}

function AnalysisView({ a, detail, canSubmit, names }: { a: RecoveryAnalysis; detail: RunDetail; canSubmit: boolean; names: Map<string, string> }) {
  const navigate = useNavigate();
  const byId = new Map((a.assessment?.assessments ?? []).map((x) => [x.option_id, x]));
  const available = a.options.options.filter((o) => o.available);
  const unhelpful = a.options.options.filter((o) => !o.available);
  const qty = a.options.options.find((o) => o.kind === "quantity");
  const maxUnits = qty?.required?.max_units_single_plan;
  const prepare = (o: RecoveryOption) => navigate("/cases/new", { state: {
    prefill: revisedReport(detail, o),
    revision: { caseId: detail.case_id, runId: detail.run_id, change: changeLine(o) } } });
  return (
    <div className={s.recovery}>
      <p className={s.sub}>
        Analysed {formatDateTime(a.created_at)} by {personName(names.get(a.requested_by) ?? a.requested_by)} ·{" "}
        {a.options.candidates_evaluated} supplier and freight combinations checked · {a.options.currently_feasible} pass today
        {a.assessment_status === "assessed" && a.llm_model ? ` · policy assessed by ${a.llm_model}` : ""}
      </p>
      {a.assessment_status === "assessment_unavailable" && (
        <Callout tone="warning" title="Policy assessment unavailable">
          {a.assessment?.error ?? "The language model did not return a valid, cited assessment."} The calculated options below
          are still exact.
        </Callout>
      )}
      {available.length === 0 && <Callout tone="warning" title="No single change gives two compliant plans">
        Closing or escalating the case may be the right decision.</Callout>}
      <div className={s.recoveryCards}>
        {available.map((o) => (
          <OptionCard key={o.option_id} o={o} assessment={byId.get(o.option_id)} assessed={a.assessment_status === "assessed"}
                      asOf={a.options.case.signal_date}
                      onPrepare={canSubmit && o.kind !== "unapproved_supplier" ? () => prepare(o) : undefined} />
        ))}
      </div>
      {(unhelpful.length > 0 || typeof maxUnits === "number") && (
        <Disclosure summary="Changes that would not help on their own">
          <ul className={s.recoveryList}>
            {unhelpful.map((o) => <li key={o.option_id}><span className={s.strong}>{TITLES[o.kind]}:</span> {o.reason}.</li>)}
            {typeof maxUnits === "number" && qty && !qty.available && (
              <li>At most {units(maxUnits)} of {units(a.options.case.required_demand_units)} can arrive on time within the limit, through a single plan.</li>
            )}
          </ul>
        </Disclosure>
      )}
    </div>
  );
}

function OptionCard({ o, assessment, assessed, asOf, onPrepare }: {
  o: RecoveryOption; assessment?: RecoveryAssessment; assessed: boolean; asOf: string; onPrepare?: () => void;
}) {
  const status = assessment ? POLICY_META[assessment.policy_status] : POLICY_META.unavailable;
  const forced = o.kind === "unapproved_supplier" ? POLICY_META.not_permitted : null;
  const badge = assessed && assessment ? status : forced ?? status;
  return (
    <article className={s.recoveryCard} aria-label={TITLES[o.kind]}>
      <div className={s.recoveryHead}>
        <span className={s.strong}>{TITLES[o.kind]}</span>
        <Badge tone={badge.tone}>{badge.label}</Badge>
      </div>
      <div className={s.recoveryChange}>{changeLine(o)}</div>
      {assessment && (
        <div className={s.recoveryPolicy}>
          <p>{assessment.explanation}</p>
          {assessment.citations.length > 0 && (
            <span className={s.chips}>{assessment.citations.map((c) =>
              <CitationChip key={c.chunk_id} chunkId={c.chunk_id} info={{ asOf, usedFor: `Recovery option: ${TITLES[o.kind]}` }} />)}</span>
          )}
          {assessment.override && <p className={s.sub}>NEXUS rule applied: {assessment.override}.</p>}
        </div>
      )}
      {o.plans.length > 0 && (
        <ul className={s.recoveryPlans} aria-label="Resulting plans">
          {o.plans.map((p, i) => (
            <li key={i}>
              <span>{planLine(p)}</span>
              <span className={s.sub}>{formatCents(p.total_cost_cents)} · arrives {formatDate(p.latest_delivery_date)}</span>
            </li>
          ))}
        </ul>
      )}
      {onPrepare && (
        <div><Button size="sm" variant="secondary" icon={<FilePlus2 size={14} />} onClick={onPrepare}>Prepare revised report</Button></div>
      )}
    </article>
  );
}
