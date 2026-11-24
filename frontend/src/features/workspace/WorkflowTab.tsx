/**
 * Progress tab: the workflow steps in plain words (state from recorded node events only), the recorded decisions
 * and further reviews, and, under "Technical details", the raw event log and the plan-drafting attempts.
 */
import { Check, CircleDot, Clock, Pause, TriangleAlert, X } from "lucide-react";
import type { NodeName } from "@/api/types";
import { Badge, EmptyState, ErrorState, Panel, Skeleton, TechnicalDetails } from "@/components/ui";
import { cx } from "@/lib/cx";
import { formatDateTime, personName } from "@/lib/format";
import { DECISION_LABELS, REVIEW_REASON_LABELS, STAGE_META } from "@/lib/vocabulary";
import { OUTCOME_LABELS, TRIGGER_LABELS } from "./labels";
import { deriveStages, eventSummary, STATE_META, type Stage, type StageState } from "./timeline";
import type { CaseData } from "./useCase";
import s from "./workspace.module.css";

const ICONS: Record<StageState, typeof Check> = {
  completed: Check, active: CircleDot, awaiting: Pause, paused: Pause, failed: X, routed: TriangleAlert,
  pending: Clock, not_reached: Clock,
};

export function WorkflowTab({ data }: { data: CaseData }) {
  const d = data.detail.data!;
  const h = data.history;
  if (h.isLoading) return <Panel><Skeleton height={240} /></Panel>;
  if (h.isError || !h.data) return <Panel><ErrorState error={h.error} title="Progress could not be loaded" onRetry={() => void h.refetch()} /></Panel>;
  const { stages, control, events } = deriveStages(h.data.node_events, d);
  const attempts = h.data.generation_attempts;
  const who = (id: unknown) => personName(data.names.get(String(id)) ?? String(id));
  return (
    <div className={s.twoColWide}>
      <Panel title="Progress" description="Each step NEXUS takes, in order. Later steps wait until the earlier ones finish or someone acts.">
        <ol className={s.timeline}>
          {stages.map((st, i) => <StageRow key={st.node} stage={st} index={i + 1} last={i === stages.length - 1 && control.length === 0} />)}
        </ol>
        {control.length > 0 && (
          <>
            <div className={s.controlLabel}>Additional steps taken for this case</div>
            <ol className={s.timeline}>
              {control.map((st, i) => <StageRow key={st.node} stage={st} last={i === control.length - 1} />)}
            </ol>
          </>
        )}
        <TechnicalDetails hint="event log and plan-drafting attempts">
          <div className={s.techBlock}>
            <div className={s.reportSubhead}>Recorded workflow events</div>
            <ul className={s.events}>
              {events.map((e) => (
                <li key={`${e.step}-${e.node}`}>
                  <span className={s.mono}>step {e.step}</span>
                  <span>{STAGE_META[e.node as NodeName]?.technical ?? e.node} · {e.status}{e.route ? ` → ${e.route.replace(/_/g, " ")}` : ""}</span>
                  {eventSummary(e) && <span className={s.sub}>{eventSummary(e)}</span>}
                  <span className={s.sub}>{formatDateTime(e.finished_at ?? e.started_at)}</span>
                </li>
              ))}
            </ul>
            <div className={s.reportSubhead}>Plan-drafting attempts</div>
            {attempts.length === 0 ? <p className={s.sub}>No plans were drafted.</p> : (
              <ul className={s.attempts}>
                {attempts.map((a) => (
                  <li key={`${String(a.budget_seq)}-${String(a.attempt_in_budget)}`}>
                    <div className={s.attemptTop}>
                      <span className={s.strong}>Budget {String(a.budget_seq)} · attempt {String(a.attempt_in_budget)}</span>
                      <Badge tone={a.outcome === "scenarios_generated" ? "success" : "warning"}>{OUTCOME_LABELS[String(a.outcome)] ?? String(a.outcome ?? "running")}</Badge>
                    </div>
                    <div className={s.sub}>{TRIGGER_LABELS[String(a.trigger)] ?? String(a.trigger)}</div>
                    <div className={s.attemptMetrics}>
                      {a.prompt_tokens != null && <span>{Number(a.prompt_tokens).toLocaleString()} prompt / {Number(a.completion_tokens ?? 0).toLocaleString()} completion tokens</span>}
                      {a.llm_latency_ms != null && <span>{(Number(a.llm_latency_ms) / 1000).toFixed(1)} s</span>}
                      {Number(a.rate_limit_wait_ms ?? 0) > 0 && <span>waited {(Number(a.rate_limit_wait_ms) / 1000).toFixed(1)} s for the token window</span>}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </TechnicalDetails>
      </Panel>
      <Panel title="Decisions and further reviews" description="Who decided what, when and why, as recorded" flush>
        {h.data.decisions.length === 0 && h.data.review_cases.length === 0 ? <EmptyState title="No decisions recorded yet" /> : (
          <ul className={s.attempts}>
            {h.data.decisions.map((dec) => (
              <li key={String(dec.decision_seq)}>
                <div className={s.attemptTop}>
                  <span className={s.strong}>{DECISION_LABELS[String(dec.decision)] ?? String(dec.decision).replace(/_/g, " ")}</span>
                  <span className={s.sub}>{formatDateTime(String(dec.decided_at))}</span>
                </div>
                <div className={s.sub}>By {who(dec.actor_id)}</div>
                <p className={s.quote}>{String(dec.rationale)}</p>
              </li>
            ))}
            {h.data.review_cases.map((rc) => (
              <li key={`rc-${String(rc.review_seq)}`}>
                <div className={s.attemptTop}><span className={s.strong}>Further review {String(rc.review_seq)}</span>
                  <Badge tone={rc.status === "open" ? "warning" : "neutral"}>{rc.status === "open" ? "Waiting for a decision" : "Resolved"}</Badge></div>
                <div className={s.sub}>{REVIEW_REASON_LABELS[String(rc.reason_code)] ?? String(rc.reason_code).replace(/_/g, " ")} · opened {formatDateTime(String(rc.opened_at))}</div>
              </li>
            ))}
          </ul>
        )}
      </Panel>
    </div>
  );
}

function StageRow({ stage, index, last }: { stage: Stage; index?: number; last: boolean }) {
  const meta = STATE_META[stage.state];
  const Icon = ICONS[stage.state];
  const info = STAGE_META[stage.node as NodeName];
  return (
    <li className={cx(s.stage, last && s.stageLast)}>
      <span className={cx(s.stageIcon, s[`stage-${meta.tone}`])} aria-hidden="true"><Icon size={13} /></span>
      <div className={s.stageBody}>
        <div className={s.stageHead}>
          <span className={s.stageName}>{index ? `${index}. ` : ""}{info?.label ?? stage.node}</span>
          <Badge tone={meta.tone}>{meta.label}</Badge>
          {stage.events.length > 1 && <span className={s.sub}>done {stage.events.length} times</span>}
        </div>
        {info && <div className={s.stageDesc}>{info.description}</div>}
      </div>
    </li>
  );
}
