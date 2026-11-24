/**
 * Manager decision and manual-review workspace. Only actions the backend offers are shown (the pending action's
 * allowed decisions / currently allowed review actions). Every submission is validated again by the backend;
 * its error is shown as-is and the run stays paused.
 */
import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { ClipboardCheck, MessageSquareText, ShieldAlert } from "lucide-react";
import { ApiError } from "@/api/client";
import { runsApi } from "@/api/endpoints";
import type { Proposal, RunDetail } from "@/api/types";
import { useIdentity } from "@/auth/IdentityProvider";
import { can, ROLE_LABELS } from "@/auth/permissions";
import { Badge, Button, Callout, ConfirmDialog, EmptyState, Panel, SelectField, TextAreaField, TextField, useToast } from "@/components/ui";
import { cx } from "@/lib/cx";
import { formatCents, formatDate, formatDateTime, formatRisk, personName } from "@/lib/format";
import { REVIEW_REASON_LABELS, STATUS_META } from "@/lib/status";
import { ACTION_TEXT } from "./labels";
import type { CaseData } from "./useCase";
import s from "./workspace.module.css";

const MIN_RATIONALE = 10;

export function DecisionTab({ data }: { data: CaseData }) {
  const d = data.detail.data!;
  const { user } = useIdentity();
  const canDecide = !!user && can(user.role, "decisions:make");
  const pa = d.pending_action;
  return (
    <div className={s.twoColWide}>
      <div className={s.stack}>
        {!pa && <Panel><EmptyState icon={<ClipboardCheck size={20} />} title="No decision pending">
          {d.status === "completed" ? "This case was approved; the final report is available."
            : `Workflow status: ${STATUS_META[d.status].label}.`}</EmptyState></Panel>}
        {pa?.kind === "manager_approval" && (canDecide ? <ApprovalForm detail={d} /> : <ReadOnly detail={d} />)}
        {pa?.kind === "manual_review" && (canDecide ? <ReviewForm data={data} /> : <ReadOnly detail={d} />)}
      </div>
      <DecisionHistory data={data} />
    </div>
  );
}

function useDecisionMutation(runId: string) {
  const client = useQueryClient();
  const { notify } = useToast();
  return useMutation({
    mutationFn: (fn: () => Promise<RunDetail>) => fn(),
    onSuccess: (res) => {
      void client.invalidateQueries({ queryKey: ["case", runId] });
      void client.invalidateQueries({ queryKey: ["runs"] });
      notify({ tone: "success", title: "Decision recorded", text: `Workflow status: ${STATUS_META[res.status].label}.` });
    },
    onError: () => { void client.invalidateQueries({ queryKey: ["case", runId] }); },
  });
}

function ReadOnly({ detail: d }: { detail: RunDetail }) {
  const pa = d.pending_action!;
  return (
    <Panel title={pa.kind === "manager_approval" ? "Awaiting a Supply-Chain Manager decision" : "Awaiting manual review"}>
      <Callout tone="info">
        {pa.kind === "manager_approval"
          ? `${pa.feasible_scenario_ids?.length ?? 0} feasible scenarios are ready. Only a Supply-Chain Manager can approve, reject or request changes.`
          : `${REVIEW_REASON_LABELS[pa.reason_code ?? ""] ?? pa.reason_code}. Only a Supply-Chain Manager can resolve this review.`}
      </Callout>
    </Panel>
  );
}

// ---- approval -------------------------------------------------------------------------------------------------
type Decision = "approve" | "reject" | "request_changes";

function ApprovalForm({ detail: d }: { detail: RunDetail }) {
  const pa = d.pending_action!;
  const feasible = new Set(pa.feasible_scenario_ids ?? []);
  const options = d.scenarios.filter((x) => feasible.has(x.scenario_id));
  const ranking = new Map(((d.comparison?.ranking ?? []) as Array<{ scenario_id: string; rank: number }>).map((r) => [r.scenario_id, r.rank]));
  const [scenario, setScenario] = useState<string | null>(null);
  const [rationale, setRationale] = useState("");
  const [confirm, setConfirm] = useState<Decision | null>(null);
  const m = useDecisionMutation(d.run_id);
  const tooShort = rationale.trim().length < MIN_RATIONALE;
  const titleOf = (id: string) => {
    const sc = d.scenarios.find((x) => x.scenario_id === id);
    return sc ? ((sc.proposal as unknown as Proposal).title || `Scenario ${d.scenarios.indexOf(sc) + 1}`) : id;
  };
  const submit = (decision: Decision) => m.mutate(() => runsApi.decide(d.run_id, {
    decision, rationale: rationale.trim(), ...(decision === "approve" && scenario ? { scenario_id: scenario } : {}),
  }), { onSettled: () => setConfirm(null) });
  const err = m.error instanceof ApiError ? m.error : null;
  const attemptsLeft = (d.counters.max_scenario_attempts ?? 0) - (d.counters.attempt_in_budget ?? 0);

  return (
    <Panel title="Manager decision" description="Approve one feasible scenario, reject all, or request changes. A rationale is recorded with every decision.">
      <div className={s.optionList} role="radiogroup" aria-label="Feasible scenarios">
        {options.map((sc) => (
          <label key={sc.scenario_id} className={cx(s.option, scenario === sc.scenario_id && s.optionOn)}>
            <input type="radio" name="scenario" value={sc.scenario_id} checked={scenario === sc.scenario_id} onChange={() => setScenario(sc.scenario_id)} />
            <span className={s.optionMain}>
              <span className={s.strong}>{titleOf(sc.scenario_id)}</span>
              <span className={s.sub}>{formatCents(sc.total_cost_cents)} · delivery {formatDate(sc.latest_delivery_date ?? null)} · risk {formatRisk(sc.risk_score)}</span>
            </span>
            {ranking.has(sc.scenario_id) && <Badge tone="accent">Rank {ranking.get(sc.scenario_id)}</Badge>}
          </label>
        ))}
      </div>
      <p className={s.sub}>Only scenarios that passed all four checks with supported evidence are offered. The ranking is advisory.</p>
      <div className={s.formSpacer}>
        <TextAreaField label="Rationale" required value={rationale} onChange={(e) => setRationale(e.target.value)}
                       hint={`At least ${MIN_RATIONALE} characters; recorded with your decision`}
                       error={rationale && tooShort ? `At least ${MIN_RATIONALE} characters` : null} />
      </div>
      {err && <div className={s.formSpacer}><Callout tone="danger" title="The backend did not accept this decision">{err.message}</Callout></div>}
      <div className={s.decisionBar}>
        <Button variant="danger" disabled={tooShort || m.isPending} onClick={() => setConfirm("reject")}>Reject</Button>
        <Button variant="secondary" disabled={tooShort || m.isPending} onClick={() => setConfirm("request_changes")}>Request changes</Button>
        <Button variant="primary" disabled={tooShort || !scenario || m.isPending} onClick={() => setConfirm("approve")}>Approve selected scenario</Button>
      </div>
      <ConfirmDialog open={confirm !== null} busy={m.isPending}
                     title={confirm === "approve" ? "Approve this scenario?" : confirm === "reject" ? "Reject all scenarios?" : "Request changes?"}
                     confirmLabel={confirm === "approve" ? "Approve" : confirm === "reject" ? "Reject" : "Request changes"}
                     confirmVariant={confirm === "reject" ? "danger" : "primary"}
                     onCancel={() => setConfirm(null)} onConfirm={() => confirm && submit(confirm)}>
        {confirm === "approve" && <p><strong>{scenario ? titleOf(scenario) : ""}</strong> becomes the selected plan and the final report is produced. This cannot be undone.</p>}
        {confirm === "reject" && <p>The case moves to manual review (manager rejected). No plan is selected.</p>}
        {confirm === "request_changes" && <p>{attemptsLeft > 0
          ? "Your rationale is sent to scenario generation as feedback and new scenarios are generated. This can take up to a minute."
          : "The attempt budget is spent, so the case will move to manual review."}</p>}
        <p className={s.sub}>Rationale: “{rationale.trim()}”</p>
      </ConfirmDialog>
    </Panel>
  );
}

// ---- manual review ----------------------------------------------------------------------------------------------
function ReviewForm({ data }: { data: CaseData }) {
  const d = data.detail.data!;
  const pa = d.pending_action!;
  const [rationale, setRationale] = useState("");
  const [confirm, setConfirm] = useState<string | null>(null);
  const m = useDecisionMutation(d.run_id);
  const tooShort = rationale.trim().length < MIN_RATIONALE;
  const err = m.error instanceof ApiError ? m.error : null;
  const detail = pa.detail ?? {};
  const submit = (action: string) => m.mutate(() => runsApi.review(d.run_id, {
    action: action as "retry_retrieval" | "regenerate" | "close" | "escalate", rationale: rationale.trim() }), { onSettled: () => setConfirm(null) });
  return (
    <>
      <Panel title="Manual review" description={`Review ${pa.review_seq ?? ""} · retries used ${d.counters.manual_review_retries_used} of ${d.counters.max_manual_review_retries}`}>
        <Callout tone="warning" title={REVIEW_REASON_LABELS[pa.reason_code ?? ""] ?? String(pa.reason_code)}>
          <ReviewDetail detail={detail} />
        </Callout>
        <div className={s.formSpacer}>
          <TextAreaField label="Rationale" required value={rationale} onChange={(e) => setRationale(e.target.value)}
                         hint={`At least ${MIN_RATIONALE} characters; recorded with your decision`}
                         error={rationale && tooShort ? `At least ${MIN_RATIONALE} characters` : null} />
        </div>
        {err && <div className={s.formSpacer}><Callout tone="danger" title="The backend did not accept this action">{err.message}</Callout></div>}
        <div className={s.reviewActions}>
          {pa.allowed_actions.map((a) => {
            const t = ACTION_TEXT[a] ?? { label: a, text: "", variant: "secondary" as const };
            return (
              <div key={a} className={s.reviewAction}>
                <div><div className={s.strong}>{t.label}</div><div className={s.sub}>{t.text}</div></div>
                <Button variant={t.variant} disabled={tooShort || m.isPending} onClick={() => setConfirm(a)}>{t.label}</Button>
              </div>
            );
          })}
        </div>
        <p className={s.sub}><ShieldAlert size={12} aria-hidden="true" /> Only the actions the backend currently allows are offered.
          Regeneration is never offered for evidence problems.</p>
        <ConfirmDialog open={confirm !== null} busy={m.isPending} title={`${ACTION_TEXT[confirm ?? ""]?.label ?? confirm}?`}
                       confirmLabel={ACTION_TEXT[confirm ?? ""]?.label ?? "Confirm"}
                       confirmVariant={confirm === "escalate" ? "danger" : "primary"}
                       onCancel={() => setConfirm(null)} onConfirm={() => confirm && submit(confirm)}>
          <p>{ACTION_TEXT[confirm ?? ""]?.text}</p>
          {(confirm === "regenerate" || confirm === "retry_retrieval") && <p>The workflow runs again; this can take up to a minute.</p>}
          <p className={s.sub}>Rationale: “{rationale.trim()}”</p>
        </ConfirmDialog>
      </Panel>
      <ConsultationForm data={data} />
    </>
  );
}

function ReviewDetail({ detail }: { detail: Record<string, unknown> }) {
  const lines: string[] = [];
  if (typeof detail.feasible_count === "number") lines.push(`${detail.feasible_count} feasible scenario(s) in the last attempt`
    + (typeof detail.distinct_feasible_count === "number" ? ` (${detail.distinct_feasible_count} distinct)` : ""));
  if (typeof detail.message === "string") lines.push(detail.message);
  if (detail.per_query && typeof detail.per_query === "object") {
    lines.push(Object.entries(detail.per_query as Record<string, string>).filter(([, v]) => v !== "evidenced")
      .map(([q, v]) => `${q}: ${v.replace(/_/g, " ")}`).join(" · "));
  }
  if (typeof detail.reason === "string") lines.push(detail.reason);
  if (typeof detail.manager_comments === "string") lines.push(`Manager comments: ${detail.manager_comments}`);
  if (typeof detail.rationale === "string") lines.push(`Rejection rationale: ${detail.rationale}`);
  return <>{lines.filter(Boolean).map((l, i) => <div key={i}>{l}</div>)}{lines.length === 0 && <div>See the workflow timeline for details.</div>}</>;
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
  return (
    <Panel title="Domain Expert consultation" description="Advisory and recorded with the case; the manager still decides.">
      <div className={s.consultGrid}>
        {experts.length > 0 ? (
          <SelectField label="Domain Expert" value={expert} onChange={(e) => setExpert(e.target.value)}>
            <option value="">Select an expert</option>
            {experts.map((x) => <option key={x.user_id} value={x.user_id}>{personName(x.display_name)} ({x.user_id})</option>)}
          </SelectField>
        ) : <TextField label="Domain Expert user ID" value={expert} onChange={(e) => setExpert(e.target.value)} />}
        <TextAreaField label="Consultation notes" value={notes} onChange={(e) => setNotes(e.target.value)} hint="At least 10 characters" />
      </div>
      {err && <Callout tone="danger">{err.message}</Callout>}
      <div className={s.decisionBar}>
        <Button icon={<MessageSquareText size={15} />} disabled={!expert || notes.trim().length < 10} loading={m.isPending} onClick={() => m.mutate()}>
          Record consultation</Button>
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
  return (
    <Panel title="Recorded decisions" description="Approver, timestamp and rationale as stored by the backend" flush>
      {items.length === 0 ? <EmptyState title="No decisions recorded yet" /> : (
        <ul className={s.attempts}>
          {items.map(({ at, kind, x }) => (
            <li key={`${kind}-${at}`}>
              <div className={s.attemptTop}>
                <span className={s.strong}>{kind === "decision" ? String(x.decision).replace(/_/g, " ") : "Domain expert consulted"}</span>
                <span className={s.sub}>{formatDateTime(at)}</span>
              </div>
              <div className={s.sub}>
                {kind === "decision"
                  ? `${personName(data.names.get(String(x.actor_id)) ?? String(x.actor_id))} · ${ROLE_LABELS.supply_chain_manager}`
                  : `${personName(data.names.get(String(x.consulted_user_id)) ?? String(x.consulted_user_id))}, recorded by ${personName(data.names.get(String(x.recorded_by)) ?? String(x.recorded_by))}`}
              </div>
              <p className={s.quote}>{String(kind === "decision" ? x.rationale : x.notes)}</p>
            </li>
          ))}
        </ul>
      )}
    </Panel>
  );
}
