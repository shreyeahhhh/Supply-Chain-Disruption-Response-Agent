import { REVIEW_REASON_LABELS } from "@/lib/vocabulary";
import { useState } from "react";
import { Check, ChevronDown, ChevronRight, CircleDot, Clock, Pause, TriangleAlert, X } from "lucide-react";
import type { NodeName } from "@/api/types";
import { Badge, EmptyState, ErrorState, Panel, Skeleton } from "@/components/ui";
import { cx } from "@/lib/cx";
import { formatDateTime, personName } from "@/lib/format";
import { nodeLabel } from "@/lib/status";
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
  if (h.isError || !h.data) return <Panel><ErrorState error={h.error} title="History could not be loaded" onRetry={() => void h.refetch()} /></Panel>;
  const { stages, control } = deriveStages(h.data.node_events, d);
  const attempts = h.data.generation_attempts;
  return (
    <div className={s.twoColWide}>
      <Panel title="Workflow timeline" description="The eight mandatory stages, with manual-review and error paths when used. Expand a stage for its recorded events.">
        <ol className={s.timeline}>
          {stages.map((st, i) => <StageRow key={st.node} stage={st} index={i + 1} last={i === stages.length - 1 && control.length === 0} />)}
        </ol>
        {control.length > 0 && (
          <>
            <div className={s.controlLabel}>Control paths</div>
            <ol className={s.timeline}>
              {control.map((st, i) => <StageRow key={st.node} stage={st} last={i === control.length - 1} />)}
            </ol>
          </>
        )}
      </Panel>
      <div className={s.stack}>
        <Panel title="Generation attempts" description="Budget, trigger, outcome and LLM usage per attempt" flush>
          {attempts.length === 0 ? <EmptyState title="No generation attempts">Scenario generation was not reached.</EmptyState> : (
            <ul className={s.attempts}>
              {attempts.map((a) => (
                <li key={`${String(a.budget_seq)}-${String(a.attempt_in_budget)}`}>
                  <div className={s.attemptTop}>
                    <span className={s.strong}>Budget {String(a.budget_seq)} · attempt {String(a.attempt_in_budget)}</span>
                    <Badge tone={a.outcome === "scenarios_generated" ? "success" : "danger"}>{OUTCOME_LABELS[String(a.outcome)] ?? String(a.outcome ?? "running")}</Badge>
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
        </Panel>
        <Panel title="Decisions and reviews" flush>
          {h.data.decisions.length === 0 && h.data.review_cases.length === 0 ? <EmptyState title="No decisions recorded yet" /> : (
            <ul className={s.attempts}>
              {h.data.decisions.map((dec) => (
                <li key={String(dec.decision_seq)}>
                  <div className={s.attemptTop}>
                    <span className={s.strong}>{String(dec.decision).replace(/_/g, " ")}</span>
                    <span className={s.sub}>{formatDateTime(String(dec.decided_at))}</span>
                  </div>
                  <div className={s.sub}>{personName(data.names.get(String(dec.actor_id)) ?? String(dec.actor_id))} · {String(dec.kind).replace(/_/g, " ")}</div>
                  <p className={s.quote}>{String(dec.rationale)}</p>
                </li>
              ))}
              {h.data.review_cases.map((rc) => (
                <li key={`rc-${String(rc.review_seq)}`}>
                  <div className={s.attemptTop}><span className={s.strong}>Review case {String(rc.review_seq)}</span>
                    <Badge tone={rc.status === "open" ? "warning" : "neutral"}>{String(rc.status)}</Badge></div>
                  <div className={s.sub}>{REVIEW_REASON_LABELS[String(rc.reason_code)] ?? String(rc.reason_code).replace(/_/g, " ")} · opened {formatDateTime(String(rc.opened_at))}</div>
                </li>
              ))}
            </ul>
          )}
        </Panel>
      </div>
    </div>
  );
}

function StageRow({ stage, index, last }: { stage: Stage; index?: number; last: boolean }) {
  const [open, setOpen] = useState(stage.state === "awaiting" || stage.state === "paused" || stage.state === "failed");
  const meta = STATE_META[stage.state];
  const Icon = ICONS[stage.state];
  const expandable = stage.events.length > 0;
  return (
    <li className={cx(s.stage, last && s.stageLast)}>
      <span className={cx(s.stageIcon, s[`stage-${meta.tone}`])} aria-hidden="true"><Icon size={13} /></span>
      <div className={s.stageBody}>
        <button type="button" className={s.stageHead} onClick={() => expandable && setOpen((v) => !v)} aria-expanded={expandable ? open : undefined}
                disabled={!expandable}>
          <span className={s.stageName}>{index ? `${index}. ` : ""}{nodeLabel(stage.node as NodeName)}</span>
          <Badge tone={meta.tone}>{meta.label}</Badge>
          {stage.events.length > 1 && <span className={s.sub}>{stage.events.length} runs</span>}
          {expandable && (open ? <ChevronDown size={14} className={s.chev} /> : <ChevronRight size={14} className={s.chev} />)}
        </button>
        {open && expandable && (
          <ul className={s.events}>
            {stage.events.map((e) => (
              <li key={`${e.step}-${e.node}`}>
                <span className={s.mono}>step {e.step}</span>
                <span>{e.status}{e.route ? ` → ${e.route.replace(/_/g, " ")}` : ""}</span>
                {eventSummary(e) && <span className={s.sub}>{eventSummary(e)}</span>}
                <span className={s.sub}>{formatDateTime(e.finished_at ?? e.started_at)}</span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </li>
  );
}
