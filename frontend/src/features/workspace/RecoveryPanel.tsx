/**
 * Recovery Advisor panel (docs/design/recovery_advisor.md), shown during further review when fewer than two plans
 * passed the company checks.
 *
 * Everything shown comes from the backend analysis: the figures are computed deterministically on hypothetical
 * copies of the case; the policy status, explanation and citations come from the model and are validated by the
 * backend. The options are labelled as hypothetical and can never be approved. "Prepare revised report" only opens
 * the report form pre-filled with the changed value; the user reviews and submits it.
 */
import type { ReactNode } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { Ban, CalendarClock, CircleCheck, Compass, FilePlus2, FlaskConical, Layers, PackageMinus, Plane, RefreshCw,
  ShieldAlert, Ship, Sparkles, Truck, Wallet, Warehouse } from "lucide-react";
import { ApiError } from "@/api/client";
import { runsApi } from "@/api/endpoints";
import type { PolicyStatus, RecoveryAnalysis, RecoveryAssessment, RecoveryOption, RecoveryPlan, RunDetail } from "@/api/types";
import { Badge, Button, Callout, Disclosure, InfoTip, Panel, type Tone } from "@/components/ui";
import { cx } from "@/lib/cx";
import { formatCents, formatDate, formatDateTime, personName } from "@/lib/format";
import { CitationChip } from "@/features/evidence/CitationChip";
import type { FormState } from "@/features/cases/NewDisruptionPage";
import s from "./recovery.module.css";

const plain = (name: string) => name.replace(/\s*\(synthetic\)/i, "");

export const POLICY_META: Record<PolicyStatus | "unavailable", { label: string; tone: Tone }> = {
  permitted: { label: "Permitted by policy", tone: "success" },
  requires_new_authorisation: { label: "Needs new authorisation", tone: "warning" },
  not_permitted: { label: "Not permitted", tone: "danger" },
  not_addressed: { label: "Not covered by documents", tone: "neutral" },
  unavailable: { label: "Policy check unavailable", tone: "neutral" },
};

const KIND: Record<RecoveryOption["kind"], { title: string; icon: ReactNode; tone: string }> = {
  spend_limit: { title: "Raise the spend limit", icon: <Wallet size={18} />, tone: "teal" },
  required_date: { title: "Agree a later date", icon: <CalendarClock size={18} />, tone: "teal" },
  quantity: { title: "Accept fewer units now", icon: <PackageMinus size={18} />, tone: "teal" },
  date_and_spend: { title: "Later date and higher limit", icon: <Layers size={18} />, tone: "teal" },
  unapproved_supplier: { title: "Use an unapproved supplier", icon: <Ban size={18} />, tone: "red" },
};

const num = (v: unknown) => (typeof v === "number" ? v : Number(v));
const units = (n: unknown) => `${num(n).toLocaleString()} units`;
const shortDate = (iso: unknown) => (typeof iso === "string" ? formatDate(iso).replace(/ \d{4}$/, "") : "—");
const MODE_ICON: Record<string, ReactNode> = { road: <Truck size={13} />, air: <Plane size={13} />, sea: <Ship size={13} /> };

/** One plain-language line saying what would have to change (backend figures only). Used by the revised report. */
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
      return `${o.count ?? 0} ${o.count === 1 ? "plan" : "plans"} would pass only with ${supplierNames(o)}`;
  }
}

function supplierNames(o: RecoveryOption): string {
  return ((o.required?.suppliers_needed as string[]) ?? [])
    .map((id) => plain(o.suppliers?.find((x) => x.supplier_id === id)?.name ?? id)).join(" or ");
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

const HOW_IT_WORKS = (
  <>
    <p><strong>1 · Calculated.</strong> NEXUS tries every combination of approved, document-backed supplier and freight on a copy of the case, runs the four company checks, and finds the smallest change that gives two compliant plans.</p>
    <p><strong>2 · Policy check.</strong> The language model reads the approved documents and says whether that change is allowed, with citations. Any number it writes must match the calculation, and fixed rules override it.</p>
  </>
);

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

  return (
    <Panel title={<span className={s.title}><Compass size={18} aria-hidden="true" /> Recovery options</span>} info={HOW_IT_WORKS} infoLabel="Recovery options"
           actions={<div className={s.headActions}>
             <span className={s.hypothetical}>
               <FlaskConical size={13} aria-hidden="true" /> Hypothetical options
               <InfoTip label="Hypothetical options">These options are not plans eligible for approval. Nothing changes in this case: a change needs a revised disruption report, checked again by NEXUS from the start.</InfoTip>
             </span>
             {latest && open && canAnalyse && (
               <Button variant="ghost" size="sm" icon={<RefreshCw size={14} />} loading={m.isPending} loadingText="Analysing…"
                       onClick={() => m.mutate()}>Analyse again</Button>
             )}
           </div>}>
      {err && <div className={s.gapBelow}><Callout tone={err.status === 429 ? "warning" : "danger"} title="No analysis was made">{err.message}</Callout></div>}
      {!latest ? (
        <div className={s.empty}>
          <span className={s.emptyIcon} aria-hidden="true"><Sparkles size={22} /></span>
          <div className={s.emptyText}>
            <strong>What would it take?</strong>
            <span>The smallest change that gives two compliant plans, and what policy says about it.</span>
          </div>
          {open && canAnalyse
            ? <Button variant="primary" icon={<Compass size={15} />} loading={m.isPending} loadingText="Analysing…" onClick={() => m.mutate()}>Analyse recovery options</Button>
            : <span className={s.muted}>{open ? "A Supply-Chain Manager can run this analysis." : "No analysis was requested."}</span>}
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
  const assessed = a.assessment_status === "assessed";
  const prepare = (o: RecoveryOption) => navigate("/cases/new", { state: {
    prefill: revisedReport(detail, o),
    revision: { caseId: detail.case_id, runId: detail.run_id, change: changeLine(o) } } });
  return (
    <div className={s.analysis}>
      <div className={s.metaRow}>
        <span className={s.metaChip}><Layers size={13} aria-hidden="true" />{a.options.candidates_evaluated} combinations checked</span>
        <span className={s.metaChip}><CircleCheck size={13} aria-hidden="true" />{a.options.currently_feasible} pass today</span>
        {assessed
          ? <span className={cx(s.metaChip, s.metaOk)}><Sparkles size={13} aria-hidden="true" />Policy checked{a.llm_model ? ` · ${a.llm_model}` : ""}</span>
          : a.assessment_status === "assessment_unavailable" && (
            <span className={cx(s.metaChip, s.metaWarn)}><ShieldAlert size={13} aria-hidden="true" />Policy check unavailable
              <InfoTip label="Policy check unavailable">{a.assessment?.error ?? "The language model did not return a valid, cited assessment."} The calculated options are still exact.</InfoTip>
            </span>)}
        <span className={s.metaTime}>{formatDateTime(a.created_at)} · {personName(names.get(a.requested_by) ?? a.requested_by)}</span>
      </div>
      {available.length === 0 && <Callout tone="warning" title="No single change gives two compliant plans"
                                          info="Closing or escalating the case may be the right decision." />}
      <div className={s.cards}>
        {available.map((o) => (
          <OptionCard key={o.option_id} o={o} assessment={byId.get(o.option_id)} assessed={assessed}
                      asOf={a.options.case.signal_date} demand={a.options.case.required_demand_units}
                      onPrepare={canSubmit && o.kind !== "unapproved_supplier" ? () => prepare(o) : undefined} />
        ))}
      </div>
      {(unhelpful.length > 0 || typeof maxUnits === "number") && (
        <Disclosure summary="Changes that would not help on their own">
          <ul className={s.notHelp}>
            {unhelpful.map((o) => <li key={o.option_id}><span className={s.notHelpIcon} aria-hidden="true">{KIND[o.kind].icon}</span>
              <span><strong>{KIND[o.kind].title}</strong> · {o.reason}</span></li>)}
            {typeof maxUnits === "number" && qty && !qty.available && (
              <li><span className={s.notHelpIcon} aria-hidden="true"><PackageMinus size={18} /></span>
                <span><strong>At most {units(maxUnits)}</strong> of {units(a.options.case.required_demand_units)} can arrive on time within the limit, through one plan only</span></li>
            )}
          </ul>
        </Disclosure>
      )}
    </div>
  );
}

function OptionCard({ o, assessment, assessed, asOf, demand, onPrepare }: {
  o: RecoveryOption; assessment?: RecoveryAssessment; assessed: boolean; asOf: string; demand: number; onPrepare?: () => void;
}) {
  const kind = KIND[o.kind];
  const badge = o.kind === "unapproved_supplier" ? POLICY_META.not_permitted
    : assessed && assessment ? POLICY_META[assessment.policy_status] : POLICY_META.unavailable;
  return (
    <article className={cx(s.card, o.kind === "unapproved_supplier" && s.cardBlocked)} aria-label={kind.title}>
      <header className={s.cardHead}>
        <span className={cx(s.kindIcon, kind.tone === "red" && s.kindIconRed)} aria-hidden="true">{kind.icon}</span>
        <span className={s.cardTitle}>{kind.title}</span>
        <Badge tone={badge.tone} dot>{badge.label}</Badge>
      </header>
      <Headline o={o} demand={demand} />
      {assessment && (
        <div className={s.policy}>
          <p className={s.policyText}>{assessment.explanation}</p>
          <div className={s.policyFoot}>
            {assessment.citations.map((c) =>
              <CitationChip key={c.chunk_id} chunkId={c.chunk_id} info={{ asOf, usedFor: `Recovery option: ${kind.title}` }} />)}
            {assessment.override && (
              <span className={s.rule}>Rule applied<InfoTip label="NEXUS rule applied">NEXUS rule applied: {assessment.override}.</InfoTip></span>
            )}
          </div>
        </div>
      )}
      {o.plans.length > 0 && (
        <ol className={s.plans} aria-label="Resulting plans">
          {o.plans.map((p, i) => <PlanRow key={i} p={p} label={String.fromCharCode(65 + i)} />)}
        </ol>
      )}
      {onPrepare && (
        <div className={s.cardFoot}>
          <Button size="sm" variant="secondary" icon={<FilePlus2 size={14} />} onClick={onPrepare}>Prepare revised report</Button>
          <InfoTip label="Prepare revised report">Opens the report form with this change filled in. Close this case first to reuse the same case reference; NEXUS then checks the revised report from the start.</InfoTip>
        </div>
      )}
    </article>
  );
}

/** The big "from → to" figure and a bar that shows the gap (backend figures only). */
function Headline({ o, demand }: { o: RecoveryOption; demand: number }) {
  const c = o.current, r = o.required ?? {};
  if (o.kind === "spend_limit" || o.kind === "date_and_spend") {
    const from = num(c.approved_spend_limit_cents), to = num(r.approved_spend_limit_cents);
    return (
      <div className={s.headline}>
        <div className={s.fromTo} aria-label={changeLine(o)}>
          <span className={s.from}>{formatCents(from)}</span><span className={s.arrow} aria-hidden="true">→</span><span className={s.to}>{formatCents(to)}</span>
        </div>
        <div className={s.subline}>
          {o.kind === "spend_limit" ? <>+{formatCents(to - from)} · cheapest compliant plan {formatCents(num(r.cheapest_compliant_cost_cents))}</>
            : <>and required date +{String(r.shift_days)} days ({shortDate(r.required_by_date)})</>}
        </div>
        <GapBar current={from} target={to} labels={["Limit today", "Needed"]} />
      </div>
    );
  }
  if (o.kind === "required_date") {
    const shift = num(r.shift_days);
    return (
      <div className={s.headline}>
        <div className={s.fromTo} aria-label={changeLine(o)}>
          <span className={s.from}>{shortDate(c.required_by_date)}</span><span className={s.arrow} aria-hidden="true">→</span><span className={s.to}>{shortDate(r.required_by_date)}</span>
        </div>
        <div className={s.subline}>+{shift} {shift === 1 ? "day" : "days"} later</div>
      </div>
    );
  }
  if (o.kind === "quantity") {
    const target = num(r.required_demand_units);
    return (
      <div className={s.headline}>
        <div className={s.fromTo} aria-label={changeLine(o)}>
          <span className={s.to}>{target.toLocaleString()}</span><span className={s.of}>of {num(c.required_demand_units).toLocaleString()} units</span>
        </div>
        <div className={s.subline}>{String(r.coverage_percent)}% on time within the limit · shortfall {units(r.shortfall_units)}</div>
        <CoverBar part={target} whole={num(c.required_demand_units) || demand} />
      </div>
    );
  }
  return (
    <div className={s.headline}>
      <div className={s.fromTo} aria-label={changeLine(o)}>
        <span className={cx(s.to, s.toRed)}>{o.count ?? 0}</span><span className={s.of}>{o.count === 1 ? "plan" : "plans"} only with {supplierNames(o)}</span>
      </div>
      <div className={s.subline}>{(o.suppliers ?? []).map((x) => `${plain(x.name)}: ${x.allowlist_status.replace(/_/g, " ")}`).join(" · ")}</div>
    </div>
  );
}

function GapBar({ current, target, labels }: { current: number; target: number; labels: [string, string] }) {
  const max = Math.max(current, target) || 1;
  const cur = (current / max) * 100;
  return (
    <div className={s.bar} role="img" aria-label={`${labels[0]} ${formatCents(current)}, ${labels[1].toLowerCase()} ${formatCents(target)}`}>
      <div className={s.barTrack}>
        <span className={s.barNow} style={{ width: `${cur}%` }} />
        <span className={s.barGap} style={{ left: `${cur}%`, width: `${100 - cur}%` }} />
      </div>
      <div className={s.barLabels}><span>{labels[0]}</span><span>{labels[1]}</span></div>
    </div>
  );
}

function CoverBar({ part, whole }: { part: number; whole: number }) {
  const pct = Math.min(100, (part / (whole || 1)) * 100);
  return (
    <div className={s.bar} role="img" aria-label={`${part.toLocaleString()} of ${whole.toLocaleString()} units`}>
      <div className={s.barTrack}>
        <span className={s.barCover} style={{ width: `${pct}%` }} />
        <span className={s.barShort} style={{ left: `${pct}%`, width: `${100 - pct}%` }} />
      </div>
      <div className={s.barLabels}><span>On time</span><span>Shortfall</span></div>
    </div>
  );
}

function PlanRow({ p, label }: { p: RecoveryPlan; label: string }) {
  return (
    <li className={s.plan}>
      <span className={s.planLabel}>Plan {label}</span>
      <span className={s.legs}>
        {p.use_on_hand_units > 0 && <span className={s.leg}><Warehouse size={13} aria-hidden="true" />{p.use_on_hand_units.toLocaleString()} on hand</span>}
        {p.actions.map((x, i) => (
          <span key={i} className={cx(s.leg, x.allowlist_status !== "approved" && s.legBlocked)} title={`${plain(x.supplier_name)} by ${x.mode}`}>
            {MODE_ICON[x.mode] ?? <Truck size={13} />}{x.quantity.toLocaleString()} {plain(x.supplier_name).split(" ")[0]}
          </span>
        ))}
      </span>
      <span className={s.planFigs}>
        <strong>{formatCents(p.total_cost_cents)}</strong>
        <span>arrives {shortDate(p.latest_delivery_date)}</span>
      </span>
    </li>
  );
}
