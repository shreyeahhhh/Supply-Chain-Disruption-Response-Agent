/**
 * Cases waiting for a Supply-Chain Manager, most urgent first (earliest required delivery date, then severity).
 * Each row states the kind of decision, why it is waiting (backend eligible-plan count or review reason) and how
 * much time remains before the required delivery date. Used by the manager dashboard and the Decisions page.
 */
import { Link } from "react-router-dom";
import { ArrowRight, CalendarClock } from "lucide-react";
import type { RunDetail, RunSummary } from "@/api/types";
import { Badge, Skeleton } from "@/components/ui";
import { formatDate } from "@/lib/format";
import { severityMeta } from "@/lib/status";
import { REVIEW_REASON_LABELS } from "@/lib/vocabulary";
import { daysUntil, dueLabel } from "@/features/overview/derive";
import s from "./approvals.module.css";

export function decisionReason(r: RunSummary, d: RunDetail | undefined): string | null {
  if (!d) return null;
  if (r.status === "awaiting_approval") {
    const n = d.pending_action?.feasible_scenario_ids?.length ?? d.feasible_scenario_ids.length;
    return `${n} ${n === 1 ? "plan" : "plans"} eligible for approval`;
  }
  const code = d.pending_action?.reason_code;
  return code ? REVIEW_REASON_LABELS[code] ?? code.replace(/_/g, " ") : null;
}

export function DecisionQueue({ runs, details, loadingDetails, limit, label }: {
  runs: RunSummary[];
  details: Map<string, RunDetail>;
  loadingDetails?: boolean;
  limit?: number;
  label: string;
}) {
  const shown = limit ? runs.slice(0, limit) : runs;
  return (
    <ol className={s.queue} aria-label={label}>
      {shown.map((r, i) => {
        const d = details.get(r.run_id);
        const approval = r.status === "awaiting_approval";
        const sev = severityMeta(r.severity);
        const due = dueLabel(r.required_by_date);
        const soon = r.required_by_date ? daysUntil(r.required_by_date) <= 7 : false;
        const reason = decisionReason(r, d);
        return (
          <li key={r.run_id}>
            <Link to={`/cases/${r.run_id}?tab=decision`} className={s.queueRow}>
              <span className={s.queuePos} aria-hidden="true">{i + 1}</span>
              <span className={s.queueMain}>
                <span className={s.queueTop}>
                  <span className={s.case}>{r.case_id}</span>
                  <Badge tone={approval ? "accent" : "warning"}>{approval ? "Approve a plan" : "Further review"}</Badge>
                  {sev && <Badge tone={sev.tone}>{sev.label}</Badge>}
                </span>
                <span className={s.sub}>
                  {(r.affected_supplier_name ?? r.affected_supplier_id ?? "").replace(/\s*\(synthetic\)/i, "")}
                  {reason ? ` · ${reason}` : loadingDetails ? "" : ""}
                </span>
                {!reason && loadingDetails && <Skeleton width={160} height={12} />}
              </span>
              {r.required_by_date && (
                <span className={soon ? s.dueSoon : s.due}>
                  <CalendarClock size={14} aria-hidden="true" />
                  <span><span className={s.dueDate}>Required {formatDate(r.required_by_date)}</span><span className={s.dueRel}>{due}</span></span>
                </span>
              )}
              <span className={s.cta}>{approval ? "Review and decide" : "Resolve review"} <ArrowRight size={14} aria-hidden="true" /></span>
            </Link>
          </li>
        );
      })}
    </ol>
  );
}
