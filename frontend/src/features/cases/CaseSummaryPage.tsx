/**
 * Case summary (interim). Shows the real case record from GET /runs/{id} so the Overview queue leads somewhere
 * useful. The full workspace (workflow timeline, evidence viewer, scenario comparison, decisions) is Stage 4.
 */
import { useQuery } from "@tanstack/react-query";
import { Link, useParams } from "react-router-dom";
import { ArrowLeft, Construction } from "lucide-react";
import { runsApi } from "@/api/endpoints";
import { PageHeader } from "@/components/layout/PageHeader";
import { Badge, Callout, EmptyState, ErrorState, KeyValue, Panel, Skeleton } from "@/components/ui";
import { formatDate, formatDateTime } from "@/lib/format";
import { nodeLabel, REVIEW_REASON_LABELS, severityMeta, STATUS_META } from "@/lib/status";
import s from "./cases.module.css";

export function CaseSummaryPage() {
  const { runId = "" } = useParams();
  const q = useQuery({ queryKey: ["run", runId], queryFn: ({ signal }) => runsApi.get(runId, signal) });
  const back = <Link to="/" className={s.back}><ArrowLeft size={14} aria-hidden="true" /> Overview</Link>;
  if (q.isLoading) return <>{back}<Panel><Skeleton height={140} /></Panel></>;
  if (q.isError) return <>{back}<Panel><ErrorState error={q.error} title="This case could not be loaded" onRetry={() => void q.refetch()} /></Panel></>;
  const r = q.data!;
  const sev = severityMeta(r.severity);
  const pa = r.pending_action;
  return (
    <>
      {back}
      <PageHeader eyebrow="Disruption case" title={r.case_id ?? "Rejected signal"}
                  description={r.disruption_type ? r.disruption_type.replace(/_/g, " ") : "The submitted signal failed validation at intake."}
                  actions={<div className={s.badges}>{sev && <Badge tone={sev.tone}>{sev.label}</Badge>}
                    <Badge tone={STATUS_META[r.status].tone} dot>{STATUS_META[r.status].label}</Badge></div>} />
      <div className={s.grid}>
        <Panel title="Case details">
          <KeyValue items={[
            ["Affected supplier", r.affected_supplier_id ? `${(r.affected_supplier_name ?? "").replace(/\s*\(synthetic\)/i, "")} (${r.affected_supplier_id})` : null],
            ["Affected item", r.affected_item_id ? `${r.affected_item_id}${r.affected_item_description ? ` · ${r.affected_item_description.replace(/\s*\(synthetic\)/i, "")}` : ""}` : null],
            ["Required demand", r.required_demand_units != null ? `${r.required_demand_units.toLocaleString()} units` : null],
            ["Signal date", r.signal_date ? formatDate(r.signal_date) : null],
            ["Required by", r.required_by_date ? formatDate(r.required_by_date) : null],
            ["Current stage", r.current_node ? nodeLabel(r.current_node) : null],
            ["Submitted", formatDateTime(r.created_at)],
            ["Last update", formatDateTime(r.updated_at)],
          ]} />
        </Panel>
        <Panel title="Workflow position">
          {pa?.kind === "manager_approval" && (
            <Callout tone="warning" title="Awaiting manager approval">
              {pa.feasible_scenario_ids?.length ?? 0} feasible scenarios are ready for a supply-chain manager decision.
            </Callout>
          )}
          {pa?.kind === "manual_review" && (
            <Callout tone="danger" title="In manual review">
              {REVIEW_REASON_LABELS[pa.reason_code ?? ""] ?? pa.reason_code}. Allowed actions: {pa.allowed_actions.join(", ").replace(/_/g, " ")}.
            </Callout>
          )}
          {r.error && <Callout tone="danger" title="Rejected">{r.error.message}</Callout>}
          {!pa && !r.error && <p className={s.muted}>No action is pending for this case.</p>}
          <div className={s.stageNote}>
            <EmptyState icon={<Construction size={20} />} title="Full case workspace in Stage 4">
              The workflow timeline, evidence viewer, scenario comparison and decision panels are delivered in Stage 4.
            </EmptyState>
          </div>
        </Panel>
      </div>
    </>
  );
}
