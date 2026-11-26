/**
 * Manager decision and further-review workspace.
 *
 * - Only plans the backend lists as eligible (feasible: all four checks passed AND backed by approved documents)
 *   can be selected; the comparison rank is shown as information only and nothing is preselected.
 * - The four company checks and document support are always shown as separate results.
 * - Failed checks are explained from the backend's own violation values (explain.ts).
 * - Only the actions the backend currently allows are offered; each states what happens next.
 * - Every decision needs a reason and a confirmation; the backend validates it again and its answer is shown as-is.
 */
import { useState, type ReactNode } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { ArrowUpRight, Check, ClipboardCheck, FileCheck2, FileSearch, MessageSquareText, RefreshCw, ShieldCheck, X, XCircle } from "lucide-react";
import { ApiError } from "@/api/client";
import { runsApi } from "@/api/endpoints";
import type { Proposal, RunDetail, ScenarioView } from "@/api/types";
import { useIdentity } from "@/auth/IdentityProvider";
import { can } from "@/auth/permissions";
import { ActionBar, Badge, Button, Callout, ConfirmDialog, Disclosure, EmptyState, InfoTip, Panel, SelectField, TextAreaField, TextField, useToast } from "@/components/ui";
import { cx } from "@/lib/cx";
import { formatCents, formatDate, formatDateTime, formatRisk, personName } from "@/lib/format";
import { CHECK_LABELS, CHECK_ORDER, DECISION_LABELS, EVIDENCE_SUPPORT, REVIEW_REASON_EXPLANATIONS, REVIEW_REASON_LABELS, REVIEW_REASON_SHORT, STATUS_META, TERMS } from "@/lib/vocabulary";
import { CitationChip } from "@/features/evidence/CitationChip";
import { deliveryMargin, explainEvidenceCheck, explainViolation, planAssessment, supplierName, type ExplainContext } from "./explain";
import { shortName } from "./labels";
import { RecoveryPanel } from "./RecoveryPanel";
import type { CaseData } from "./useCase";
import s from "./workspace.module.css";

const MIN_RATIONALE = 10;
type Decision = "approve" | "reject" | "request_changes";
type ReviewAction = "retry_retrieval" | "regenerate" | "close" | "escalate";

export function DecisionTab({ data, onOpen }: { data: CaseData; onOpen?: (tab: string) => void }) {
  const d = data.detail.data!;
  const { user } = useIdentity();
  const canDecide = !!user && can(user.role, "decisions:make");
  const [recorded, setRecorded] = useState<RunDetail | null>(null);
  const pa = d.pending_action;
  const analyses = data.history.data?.recovery_analyses ?? [];
  const recoveryOpen = pa?.kind === "manual_review" && pa.reason_code === "insufficient_feasible_scenarios";
  const recovery = recoveryOpen || analyses.length > 0
    ? <RecoveryPanel detail={d} analyses={analyses} canAnalyse={canDecide} names={data.names}
                     canSubmit={!!user && can(user.role, "cases:submit")} />
    : null;
  // Full width: the plan cards are the main content; the decision record follows below.
  return (
    <div className={s.stack}>
      <div className={s.stack}>
        {recorded && (
          <Callout tone="success" title="Your decision was recorded">
            Case status: {STATUS_META[recorded.status].label}
            {recorded.pending_action?.kind === "manual_review" && recorded.pending_action.reason_code
              ? ` (${(REVIEW_REASON_LABELS[recorded.pending_action.reason_code] ?? recorded.pending_action.reason_code).replace(/^./, (c) => c.toLowerCase())})` : ""}.
          </Callout>
        )}
        {!pa && <DecisionOutcome data={data} canDecide={canDecide} onOpen={onOpen} />}
        {!pa && recovery}
        {pa?.kind === "manager_approval" && (canDecide ? <ApprovalForm detail={d} onRecorded={setRecorded} onOpen={onOpen} /> : <ReadOnly detail={d} />)}
        {pa?.kind === "manual_review" && (canDecide ? <ReviewForm data={data} onRecorded={setRecorded} extra={recovery} />
          : <><ReadOnly detail={d} />{recovery}</>)}
      </div>
      <DecisionHistory data={data} />
    </div>
  );
}

function useDecisionMutation(runId: string, onRecorded: (r: RunDetail) => void) {
  const client = useQueryClient();
  const { notify } = useToast();
  return useMutation({
    mutationFn: (fn: () => Promise<RunDetail>) => fn(),
    onSuccess: (res) => {
      onRecorded(res);
      void client.invalidateQueries({ queryKey: ["case", runId] });
      void client.invalidateQueries({ queryKey: ["runs"] });
      notify({ tone: "success", title: "Decision recorded", text: `Case status: ${STATUS_META[res.status].label}.` });
    },
    onError: () => { void client.invalidateQueries({ queryKey: ["case", runId] }); },
  });
}

function ReadOnly({ detail: d }: { detail: RunDetail }) {
  const pa = d.pending_action!;
  return (
    <Panel title={pa.kind === "manager_approval" ? "Waiting for a Supply-Chain Manager's decision" : "Waiting for a Supply-Chain Manager to resolve the review"}
           info={pa.kind === "manager_approval"
             ? "Only a Supply-Chain Manager can approve one, reject them or request new plans. You can compare the plans on the Response plans tab."
             : "Only a Supply-Chain Manager can decide how to continue."}>
      <div className={s.reasonRow}>
        <Badge tone={pa.kind === "manager_approval" ? "info" : "warning"} dot>
          {pa.kind === "manager_approval" ? `${pa.feasible_scenario_ids?.length ?? 0} eligible plans`
            : REVIEW_REASON_SHORT[pa.reason_code ?? ""] ?? REVIEW_REASON_LABELS[pa.reason_code ?? ""] ?? pa.reason_code}
        </Badge>
      </div>
    </Panel>
  );
}

// ---- approval -------------------------------------------------------------------------------------------------
function ApprovalForm({ detail: d, onRecorded, onOpen }: { detail: RunDetail; onRecorded: (r: RunDetail) => void; onOpen?: (tab: string) => void }) {
  const pa = d.pending_action!;
  const eligibleIds = new Set(pa.feasible_scenario_ids ?? []);
  const eligible = d.scenarios.filter((x) => eligibleIds.has(x.scenario_id));
  const others = d.scenarios.filter((x) => !eligibleIds.has(x.scenario_id));
  const ranking = new Map(((d.comparison?.ranking ?? []) as Array<{ scenario_id: string; rank: number }>).map((r) => [r.scenario_id, r.rank]));
  const [selected, setSelected] = useState<string | null>(null);
  const [rationale, setRationale] = useState("");
  const [confirm, setConfirm] = useState<Decision | null>(null);
  const m = useDecisionMutation(d.run_id, onRecorded);
  const tooShort = rationale.trim().length < MIN_RATIONALE;
  const titleOf = (id: string) => planTitle(d.scenarios.find((x) => x.scenario_id === id), d.scenarios);
  const attempt = pa.attempt_in_budget ?? d.counters.attempt_in_budget ?? 0;
  const maxAttempts = d.counters.max_scenario_attempts ?? 0;
  const canRedraft = attempt < maxAttempts;
  const ctx: ExplainContext = { supplierContext: d.supplier_context };
  const limit = typeof d.case?.approved_spend_limit_cents === "number" ? d.case.approved_spend_limit_cents : null;
  const err = m.error instanceof ApiError ? m.error : null;
  const submit = (decision: Decision) => m.mutate(() => runsApi.decide(d.run_id, {
    decision, rationale: rationale.trim(), ...(decision === "approve" && selected ? { scenario_id: selected } : {}),
  }), { onSettled: () => setConfirm(null) });
  const hint = !selected && tooShort ? "To approve, select a plan and write a reason of at least 10 characters."
    : !selected ? "To approve, select a plan. To request new plans or reject, the reason is enough."
      : tooShort ? `Write a reason of at least ${MIN_RATIONALE} characters to continue.` : null;

  return (
    <>
      <Panel title="Choose a response plan"
             info="Only eligible plans can be selected. The comparison rank is for information only; NEXUS does not choose a plan.">
        <div className={s.planCards} role="radiogroup" aria-label="Plans eligible for approval">
          {eligible.map((sc) => (
            <PlanCard key={sc.scenario_id} sc={sc} title={titleOf(sc.scenario_id)} rank={ranking.get(sc.scenario_id)} selected={selected === sc.scenario_id}
                      onSelect={() => setSelected(sc.scenario_id)} limit={limit} required={d.required_by_date ?? null} ctx={ctx} asOf={String(d.case?.signal_date ?? "")} />
          ))}
        </div>
        <div className={s.planLinks}>
          {onOpen && <Button variant="ghost" size="sm" onClick={() => onOpen("plans")}>Compare all plans side by side</Button>}
        </div>
        {others.length > 0 && (
          <Disclosure summary={`${others.length} ${others.length === 1 ? "plan is" : "plans are"} not eligible — see why`}>
            <ul className={s.ineligible}>
              {others.map((sc) => <IneligiblePlan key={sc.scenario_id} sc={sc} title={titleOf(sc.scenario_id)} ctx={{ ...ctx, proposal: sc.proposal as unknown as Proposal }} />)}
            </ul>
          </Disclosure>
        )}
      </Panel>

      <Panel title="Record your decision"
             info={<>
               <p>Your reason is stored with the decision and appears in the case history and the final report.</p>
               <ul>
                 <li><strong>Approve selected plan</strong>: records your approval of the selected plan and produces the final report. The case is then complete. This cannot be undone.</li>
                 <li><strong>Request new plans</strong>: {canRedraft
                   ? `NEXUS drafts new plans, using your reason as guidance (drafting attempt ${attempt} of ${maxAttempts} used in this round). The case comes back for a decision, or to further review if fewer than two new plans are eligible.`
                   : `no redrafts remain in this round (${attempt} of ${maxAttempts} attempts used), so the case moves to further review.`}</li>
                 <li><strong>Reject all plans</strong>: no plan is selected and the case moves to further review, where a Supply-Chain Manager decides how to continue.</li>
               </ul>
             </>}>
        <TextAreaField label={TERMS.rationale} required value={rationale} onChange={(e) => setRationale(e.target.value)}
                       hint={`At least ${MIN_RATIONALE} characters`}
                       error={rationale && tooShort ? `At least ${MIN_RATIONALE} characters` : null} />
        {err && <div className={s.formSpacer}><Callout tone="danger" title="The decision was not accepted">{err.message}</Callout></div>}
        <div className={s.formSpacer}>
          <ActionBar hint={hint}>
            <Button variant="dangerOutline" disabled={tooShort || m.isPending} onClick={() => setConfirm("reject")}>Reject all plans</Button>
            <Button variant="secondary" disabled={tooShort || m.isPending} onClick={() => setConfirm("request_changes")}>Request new plans</Button>
            <Button variant="primary" disabled={tooShort || !selected || m.isPending} onClick={() => setConfirm("approve")}>Approve selected plan</Button>
          </ActionBar>
        </div>
      </Panel>

      <ConfirmDialog open={confirm !== null} busy={m.isPending}
                     title={confirm === "approve" ? "Approve this plan?" : confirm === "reject" ? "Reject all plans?" : "Request new plans?"}
                     confirmLabel={confirm === "approve" ? "Approve plan" : confirm === "reject" ? "Reject all plans" : "Request new plans"}
                     busyLabel={confirm === "approve" ? "Approving…" : confirm === "reject" ? "Rejecting…" : "Requesting new plans…"}
                     confirmVariant={confirm === "reject" ? "danger" : "primary"}
                     onCancel={() => setConfirm(null)} onConfirm={() => confirm && submit(confirm)}>
        {confirm === "approve" && <p><strong>{selected ? titleOf(selected) : ""}</strong> becomes the approved plan and the final report is produced. This cannot be undone.</p>}
        {confirm === "reject" && <p>No plan is selected. The case moves to further review, where a Supply-Chain Manager decides how to continue.</p>}
        {confirm === "request_changes" && <p>{canRedraft
          ? "NEXUS drafts new plans using your reason as guidance. This can take up to a minute; the page then shows the new plans or the further-review reason."
          : "No redrafts remain in this round, so the case moves to further review."}</p>}
        <p className={s.sub}>Your reason: “{rationale.trim()}”</p>
      </ConfirmDialog>
    </>
  );
}

export function planTitle(sc: ScenarioView | undefined, all: ScenarioView[]): string {
  if (!sc) return "Unknown plan";
  return (sc.proposal as unknown as Proposal).title || `Plan ${all.indexOf(sc) + 1}`;
}

function orderLines(p: Proposal, ctx: ExplainContext): string[] {
  const lines: string[] = [];
  if (p.use_on_hand_units > 0) lines.push(`${p.use_on_hand_units.toLocaleString()} units from on-hand stock`);
  for (const a of p.actions) {
    const opt = ctx.supplierContext?.logistics_options?.[a.logistics_option_id];
    lines.push(`${a.quantity.toLocaleString()} units from ${supplierName(a.supplier_id, ctx)} by ${opt ? `${shortName(opt.route)} (${opt.mode})` : a.logistics_option_id}`);
  }
  return lines;
}

function citedChunks(p: Proposal): string[] {
  return [...new Set([...p.on_hand_evidence_refs, ...p.actions.flatMap((a) => a.evidence_refs)])];
}

function PlanCard({ sc, title, rank, selected, onSelect, limit, required, ctx, asOf }: {
  sc: ScenarioView; title: string; rank?: number; selected: boolean; onSelect: () => void; limit: number | null;
  required: string | null; ctx: ExplainContext; asOf: string;
}) {
  const p = sc.proposal as unknown as Proposal;
  const a = planAssessment(sc);
  const margin = deliveryMargin(sc.latest_delivery_date, required);
  return (
    <label className={cx(s.planCard, selected && s.planCardOn)}>
      <span className={s.planHead}>
        <input type="radio" name="plan" value={sc.scenario_id} checked={selected} onChange={onSelect} aria-label={title} />
        <span className={s.planTitle}>{title}</span>
        {rank && <span className={s.rankNote} title="The comparison orders eligible plans by cost, delivery and risk. It is information only.">{TERMS.rankShort} {rank}</span>}
      </span>
      <span className={s.planFigures}>
        <span><span className={s.sub}>Total cost</span><strong>{formatCents(sc.total_cost_cents)}</strong>{limit != null && <span className={s.sub}>of {formatCents(limit)} limit</span>}</span>
        <span><span className={s.sub}>Latest delivery</span><strong>{formatDate(sc.latest_delivery_date ?? null)}</strong>{margin && <span className={s.sub}>{margin}</span>}</span>
        <span><span className={s.sub}>{TERMS.leadTime}</span><strong>{sc.lead_time_days != null ? `${sc.lead_time_days} days` : "—"}</strong></span>
        <span><span className={s.sub}>Risk</span><strong>{formatRisk(sc.risk_score)}</strong><span className={s.sub}>1 low – 5 high</span></span>
      </span>
      <span className={s.planOrders}>{orderLines(p, ctx).map((l) => <span key={l}>{l}</span>)}</span>
      <span className={s.planResults}>
        <span className={a.checksPassed === a.checksTotal ? s.resultOk : s.resultBad}>
          {a.checksPassed === a.checksTotal ? <Check size={14} /> : <X size={14} />} Company checks: {a.checksPassed} of {a.checksTotal} passed
        </span>
        <span className={a.evidenceSupported ? s.resultOk : s.resultBad}>
          <ShieldCheck size={14} /> {EVIDENCE_SUPPORT.title}: {a.claimsBacked} of {a.claims} claims backed
        </span>
      </span>
      <span className={s.planDocs}>
        <span className={s.sub}>Supporting documents cited</span>
        <span className={s.chips}>{citedChunks(p).map((c) => <CitationChip key={c} chunkId={c} info={{ asOf, usedFor: title }} />)}</span>
      </span>
    </label>
  );
}

function IneligiblePlan({ sc, title, ctx }: { sc: ScenarioView; title: string; ctx: ExplainContext }) {
  const failed = CHECK_ORDER.map((k) => sc.checks.find((c) => c.check === k)).filter((c) => c && !c.passed);
  const evidence = sc.evidence_checks.filter((e) => !e.passed);
  return (
    <li>
      <div className={s.strong}>{title}</div>
      {failed.length > 0 && (
        <div className={s.ineligibleGroup}>
          <div className={s.sub}>Company checks not passed</div>
          <ul>{failed.flatMap((c) => c!.violations.map((v) => <li key={`${c!.check}:${v}`}><span className={s.strong}>{CHECK_LABELS[c!.check]?.title}:</span> {explainViolation(v, ctx)}</li>))}</ul>
        </div>
      )}
      {(evidence.length > 0 || sc.evidence_supported === false) && (
        <div className={s.ineligibleGroup}>
          <div className={s.sub}>{EVIDENCE_SUPPORT.notSupported}</div>
          <ul>{evidence.length ? evidence.map((e, i) => <li key={i}>{explainEvidenceCheck(e)}</li>)
            : <li>No material action is backed by a supporting document.</li>}</ul>
        </div>
      )}
    </li>
  );
}

// ---- outcome when nothing is pending ----------------------------------------------------------------------------
function DecisionOutcome({ data, canDecide, onOpen }: { data: CaseData; canDecide: boolean; onOpen?: (tab: string) => void }) {
  const d = data.detail.data!;
  const last = [...(data.history.data?.decisions ?? [])].sort((a, b) => String(b.decided_at).localeCompare(String(a.decided_at)))[0];
  if (!last) {
    return <Panel><EmptyState icon={<ClipboardCheck size={20} />} title="No decision needed right now">{STATUS_META[d.status].meaning}</EmptyState></Panel>;
  }
  return (
    <Panel title="Latest decision" description={STATUS_META[d.status].meaning}>
      <div className={s.outcome}>
        <div className={s.strong}>{DECISION_LABELS[String(last.decision)] ?? String(last.decision)}</div>
        <div className={s.sub}>By {personName(data.names.get(String(last.actor_id)) ?? String(last.actor_id))} · {formatDateTime(String(last.decided_at))}</div>
        <p className={s.quote}>{String(last.rationale)}</p>
      </div>
      <ActionBar align="start">
        {d.report_available && onOpen && <Button variant="primary" icon={<FileCheck2 size={15} />} onClick={() => onOpen("report")}>Open final report</Button>}
        {canDecide && <Link to="/approvals" className={s.textLink}>Go to other decisions</Link>}
      </ActionBar>
    </Panel>
  );
}

// ---- further review ---------------------------------------------------------------------------------------------
const REVIEW_ACTIONS: Record<ReviewAction, { label: string; busy: string; short: string; icon: ReactNode; tone: "go" | "stop";
  consequence: string; variant: "secondary" | "dangerOutline" }> = {
  retry_retrieval: { label: "Search documents again", busy: "Searching…", variant: "secondary", short: "Uses 1 retry",
    icon: <FileSearch size={18} />, tone: "go",
    consequence: "Searches the approved document library again (for example after a corrected document was approved), then drafts new plans with a fresh set of attempts. Uses one further-review retry." },
  regenerate: { label: "Draft new plans", busy: "Drafting…", variant: "secondary", short: "Uses 1 retry", icon: <RefreshCw size={18} />, tone: "go",
    consequence: "Drafts new plans from the documents already found, with a fresh set of attempts. Uses one further-review retry." },
  close: { label: "Close case", busy: "Closing…", variant: "dangerOutline", short: "Ends the case · no report", icon: <XCircle size={18} />, tone: "stop",
    consequence: "Ends the case without selecting a plan. No final report is produced. This cannot be undone." },
  escalate: { label: "Escalate case", busy: "Escalating…", variant: "dangerOutline", short: "Handled outside NEXUS", icon: <ArrowUpRight size={18} />, tone: "stop",
    consequence: "Ends the case in NEXUS and marks it for handling outside NEXUS. No plan is selected and no final report is produced." },
};
const ALL_REVIEW_ACTIONS: ReviewAction[] = ["retry_retrieval", "regenerate", "close", "escalate"];

function ReviewForm({ data, onRecorded, extra }: { data: CaseData; onRecorded: (r: RunDetail) => void; extra?: ReactNode }) {
  const d = data.detail.data!;
  const pa = d.pending_action!;
  const [rationale, setRationale] = useState("");
  const [confirm, setConfirm] = useState<ReviewAction | null>(null);
  const m = useDecisionMutation(d.run_id, onRecorded);
  const tooShort = rationale.trim().length < MIN_RATIONALE;
  const err = m.error instanceof ApiError ? m.error : null;
  const allowed = ALL_REVIEW_ACTIONS.filter((a) => pa.allowed_actions.includes(a));
  const unavailable = ALL_REVIEW_ACTIONS.filter((a) => !pa.allowed_actions.includes(a));
  const code = pa.reason_code ?? "";
  const submit = (action: ReviewAction) => m.mutate(() => runsApi.review(d.run_id, { action, rationale: rationale.trim() }),
    { onSettled: () => setConfirm(null) });
  return (
    <>
      <Panel title="Resolve further review"
             actions={<div className={s.metaChips}>
               <span className={s.metaChip}>Review {pa.review_seq ?? ""}</span>
               <span className={s.metaChip}>Retries {d.counters.manual_review_retries_used ?? 0} / {d.counters.max_manual_review_retries ?? 0}</span>
             </div>}>
        <div className={s.reasonRow}>
          <Badge tone="warning" dot>{REVIEW_REASON_SHORT[code] ?? REVIEW_REASON_LABELS[code] ?? code}</Badge>
          <InfoTip label={REVIEW_REASON_LABELS[code] ?? code}>
            <p><strong>{REVIEW_REASON_LABELS[code] ?? code}.</strong> {REVIEW_REASON_EXPLANATIONS[code] ?? ""}</p>
            <ReviewDetail detail={pa.detail ?? {}} />
          </InfoTip>
          <ReviewDetailInline detail={pa.detail ?? {}} />
        </div>
        <div className={s.formSpacer}>
          <TextAreaField label={TERMS.rationale} required value={rationale} onChange={(e) => setRationale(e.target.value)}
                         hint={`At least ${MIN_RATIONALE} characters · stored with your decision`}
                         error={rationale && tooShort ? `At least ${MIN_RATIONALE} characters` : null} />
        </div>
        {err && <div className={s.formSpacer}><Callout tone="danger" title="The action was not accepted">{err.message}</Callout></div>}
        <div className={s.actionTiles} aria-label="Available actions">
          {allowed.map((a) => (
            <div key={a} className={cx(s.actionTile, REVIEW_ACTIONS[a].tone === "stop" && s.actionTileStop)}>
              <div className={s.actionTileHead}>
                <span className={s.actionIcon} aria-hidden="true">{REVIEW_ACTIONS[a].icon}</span>
                <span className={s.strong}>{REVIEW_ACTIONS[a].label}</span>
                <InfoTip label={REVIEW_ACTIONS[a].label}>{REVIEW_ACTIONS[a].consequence}</InfoTip>
              </div>
              <span className={s.sub}>{REVIEW_ACTIONS[a].short}</span>
              <Button variant={REVIEW_ACTIONS[a].variant} size="sm" disabled={tooShort || m.isPending} onClick={() => setConfirm(a)}>{REVIEW_ACTIONS[a].label}</Button>
            </div>
          ))}
        </div>
        <div className={s.actionFoot}>
          {tooShort && <span className={s.sub} role="status">Add a reason (10+ characters) to choose an action.</span>}
          {unavailable.length > 0 && (
            <span className={s.sub}>Not offered: {unavailable.map((a) => REVIEW_ACTIONS[a].label.toLowerCase()).join(", ")}
              <InfoTip label="Actions not offered">NEXUS offers only the actions that apply to this reason and to the retries remaining.</InfoTip></span>
          )}
        </div>
        <ConfirmDialog open={confirm !== null} busy={m.isPending} title={`${confirm ? REVIEW_ACTIONS[confirm].label : ""}?`}
                       confirmLabel={confirm ? REVIEW_ACTIONS[confirm].label : "Confirm"} busyLabel={confirm ? REVIEW_ACTIONS[confirm].busy : undefined}
                       confirmVariant={confirm === "close" || confirm === "escalate" ? "danger" : "primary"}
                       onCancel={() => setConfirm(null)} onConfirm={() => confirm && submit(confirm)}>
          <p>{confirm ? REVIEW_ACTIONS[confirm].consequence : ""}</p>
          {(confirm === "regenerate" || confirm === "retry_retrieval") && <p>This can take up to a minute; the page then shows the new plans or the next review reason.</p>}
          <p className={s.sub}>Your reason: “{rationale.trim()}”</p>
        </ConfirmDialog>
      </Panel>
      {extra}
      <ConsultationForm data={data} />
    </>
  );
}

function ReviewDetail({ detail }: { detail: Record<string, unknown> }) {
  const lines: string[] = [];
  if (typeof detail.feasible_count === "number") lines.push(`In the last attempt, ${detail.feasible_count} ${detail.feasible_count === 1 ? "plan was" : "plans were"} eligible for approval`
    + (typeof detail.distinct_feasible_count === "number" && detail.distinct_feasible_count !== detail.feasible_count ? ` (${detail.distinct_feasible_count} distinct)` : "") + ".");
  if (detail.per_query && typeof detail.per_query === "object") {
    const missing = Object.entries(detail.per_query as Record<string, string>).filter(([, v]) => v !== "evidenced").map(([q, v]) => `${q}: ${v.replace(/_/g, " ")}`);
    if (missing.length) lines.push(`Topics without usable support: ${missing.join(" · ")}`);
  }
  if (typeof detail.manager_comments === "string") lines.push(`Manager's change request: “${detail.manager_comments}”`);
  if (typeof detail.rationale === "string") lines.push(`Manager's reason for rejecting: “${detail.rationale}”`);
  return <>{lines.map((l, i) => <p key={i}>{l}</p>)}</>;
}

/** The one figure worth seeing without opening the "i": eligible plans in the last attempt. */
function ReviewDetailInline({ detail }: { detail: Record<string, unknown> }) {
  if (typeof detail.feasible_count !== "number") return null;
  return <span className={s.metaChip}>{detail.feasible_count} eligible in last attempt</span>;
}

function ConsultationForm({ data }: { data: CaseData }) {
  const d = data.detail.data!;
  const experts = (data.identities.data?.identities ?? []).filter((i) => i.role === "domain_expert");
  const [expert, setExpert] = useState("");
  const [notes, setNotes] = useState("");
  const client = useQueryClient();
  const { notify } = useToast();
  const m = useMutation({
    mutationFn: () => runsApi.consult(d.run_id, { consulted_user_id: expert.trim(), notes: notes.trim() }),
    onSuccess: () => { setNotes(""); void client.invalidateQueries({ queryKey: ["case", d.run_id] });
      notify({ tone: "success", title: "Consultation recorded" }); },
  });
  const err = m.error instanceof ApiError ? m.error : null;
  const missing = !expert ? "Choose the Domain Expert you consulted." : notes.trim().length < 10 ? "Write at least 10 characters of notes." : null;
  return (
    <Panel title="Record a Domain Expert consultation"
           info="If you asked a Domain Expert for advice, record who and what they said. It is stored with the case for audit; the decision remains yours.">
      <div className={s.consultGrid}>
        {experts.length > 0 ? (
          <SelectField label="Domain Expert" value={expert} onChange={(e) => setExpert(e.target.value)}>
            <option value="">Select an expert</option>
            {experts.map((x) => <option key={x.user_id} value={x.user_id}>{personName(x.display_name)} ({x.user_id})</option>)}
          </SelectField>
        ) : <TextField label="Domain Expert user ID" value={expert} onChange={(e) => setExpert(e.target.value)} />}
        <TextAreaField label="What the expert advised" value={notes} onChange={(e) => setNotes(e.target.value)} hint="At least 10 characters" />
      </div>
      {err && <Callout tone="danger">{err.message}</Callout>}
      <div className={s.formSpacer}>
        <ActionBar hint={missing}>
          <Button icon={<MessageSquareText size={15} />} disabled={!!missing} loading={m.isPending} loadingText="Recording…" onClick={() => m.mutate()}>
            Record consultation</Button>
        </ActionBar>
      </div>
    </Panel>
  );
}

// ---- history ------------------------------------------------------------------------------------------------------
function DecisionHistory({ data }: { data: CaseData }) {
  const h = data.history.data;
  const items = [
    ...(h?.decisions ?? []).map((x) => ({ at: String(x.decided_at), kind: "decision" as const, x })),
    ...(h?.consultations ?? []).map((x) => ({ at: String(x.consulted_at), kind: "consultation" as const, x })),
  ].sort((a, b) => b.at.localeCompare(a.at));
  const who = (id: unknown) => personName(data.names.get(String(id)) ?? String(id));
  return (
    <Panel title="Decision record" info="Who decided what, when and why, exactly as stored." flush>
      {items.length === 0 ? <EmptyState title="No decisions recorded yet" /> : (
        <ul className={s.attempts}>
          {items.map(({ at, kind, x }) => (
            <li key={`${kind}-${at}`}>
              <div className={s.attemptTop}>
                <span className={s.strong}>{kind === "decision" ? DECISION_LABELS[String(x.decision)] ?? String(x.decision).replace(/_/g, " ") : "Domain Expert consulted"}</span>
                <span className={s.sub}>{formatDateTime(at)}</span>
              </div>
              <div className={s.sub}>
                {kind === "decision" ? `By ${who(x.actor_id)}` : `${who(x.consulted_user_id)} consulted; recorded by ${who(x.recorded_by)}`}
              </div>
              <p className={s.quote}>{String(kind === "decision" ? x.rationale : x.notes)}</p>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}
