/**
 * Disruption case workspace: overview, workflow timeline, evidence, scenario comparison, decisions and report.
 * Everything shown comes from the backend (GET /runs/{id}, /history, /report, /knowledge/chunks); decisions are
 * submitted to the backend, which validates them. The frontend never computes feasibility, ranks or selects.
 */
import { useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { ArrowLeft } from "lucide-react";
import { useIdentity } from "@/auth/IdentityProvider";
import { can } from "@/auth/permissions";
import { Badge, ErrorState, Panel, Skeleton, Tabs, type TabDef } from "@/components/ui";
import { formatDate, formatDateTime, humanize, personName } from "@/lib/format";
import { nodeLabel, REVIEW_REASON_LABELS, severityMeta, STATUS_META } from "@/lib/status";
import { DecisionTab } from "./DecisionTab";
import { EvidenceTab } from "./EvidenceTab";
import { OverviewTab } from "./OverviewTab";
import { ReportTab } from "./ReportTab";
import { ScenariosTab } from "./ScenariosTab";
import { useCase } from "./useCase";
import { WorkflowTab } from "./WorkflowTab";
import s from "./workspace.module.css";

export function CaseWorkspacePage() {
  const { runId = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const { user } = useIdentity();
  const data = useCase(runId);
  const d = data.detail.data;
  const canDecide = !!user && can(user.role, "decisions:make");
  const [tab, setTab] = useState(params.get("tab") ?? "");

  useEffect(() => {
    if (!d || tab) return;
    setTab(d.pending_action && canDecide ? "decision" : "overview");
  }, [d, tab, canDecide]);
  const changeTab = (key: string) => { setTab(key); setParams({ tab: key }, { replace: true }); };

  const back = <Link to="/cases" className={`${s.back} nx-no-print`}><ArrowLeft size={14} aria-hidden="true" /> Disruption cases</Link>;
  if (data.detail.isLoading) return <>{back}<Panel><Skeleton height={28} width="40%" /><div style={{ height: 12 }} /><Skeleton height={160} /></Panel></>;
  if (data.detail.isError || !d) return <>{back}<Panel><ErrorState error={data.detail.error} title="This case could not be loaded" onRetry={() => void data.detail.refetch()} /></Panel></>;

  const sev = severityMeta(d.severity);
  const status = STATUS_META[d.status];
  const pa = d.pending_action;
  const tabs: TabDef[] = [
    { key: "overview", label: "Overview" },
    { key: "workflow", label: "Workflow" },
    { key: "evidence", label: "Evidence", badge: Array.isArray(d.evidence?.items) ? (d.evidence.items as unknown[]).length : undefined },
    { key: "scenarios", label: "Scenarios", badge: d.scenarios?.length || undefined },
    { key: "decision", label: pa?.kind === "manual_review" ? "Manual review" : "Decision", badge: pa ? "!" : undefined },
    { key: "report", label: "Report" },
  ];

  return (
    <div className={s.page}>
      {back}
      <header className={s.header}>
        <div className={s.titleBlock}>
          <div className={s.eyebrow}>Disruption case{d.disruption_type ? ` · ${humanize(d.disruption_type)}` : ""}</div>
          <h1 className={s.title}>{d.case_id ?? "Rejected signal"}</h1>
          <div className={s.meta}>
            {d.affected_supplier_id && <span>{d.affected_supplier_name?.replace(/\s*\(synthetic\)/i, "")} ({d.affected_supplier_id})</span>}
            {d.affected_item_id && <span className="nx-mono">{d.affected_item_id}</span>}
            {d.required_by_date && <span>Required by {formatDate(d.required_by_date)}</span>}
            <span>Submitted {formatDateTime(d.created_at)} by {personName(data.names.get(d.submitted_by) ?? d.submitted_by)}</span>
          </div>
        </div>
        <div className={s.badges}>
          {sev && <Badge tone={sev.tone}>{sev.label} severity</Badge>}
          <Badge tone={status.tone} dot>{status.label}</Badge>
        </div>
      </header>

      {pa && (
        <div className={`${pa.kind === "manager_approval" ? s.bannerWarn : s.bannerDanger} nx-no-print`} role="status">
          <div>
            <strong>{pa.kind === "manager_approval" ? "Awaiting manager approval" : "In manual review"}</strong>
            <span> · {pa.kind === "manager_approval"
              ? `${pa.feasible_scenario_ids?.length ?? 0} feasible scenarios ready for a decision (attempt ${pa.attempt_in_budget ?? "?"})`
              : REVIEW_REASON_LABELS[pa.reason_code ?? ""] ?? pa.reason_code}</span>
          </div>
          {tab !== "decision" && (
            <button type="button" className={s.bannerLink} onClick={() => changeTab("decision")}>
              {canDecide ? (pa.kind === "manager_approval" ? "Review and decide" : "Resolve review") : "View details"}
            </button>
          )}
        </div>
      )}
      {d.status === "in_progress" && d.current_node && (
        <div className={`${s.bannerInfo} nx-no-print`} role="status">Workflow running · current stage: {nodeLabel(d.current_node)}</div>
      )}

      <div className="nx-no-print"><Tabs tabs={tabs} active={tab || "overview"} onChange={changeTab} label="Case sections" /></div>
      <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`} className={s.panel}>
        {tab === "overview" && <OverviewTab detail={d} />}
        {tab === "workflow" && <WorkflowTab data={data} />}
        {tab === "evidence" && <EvidenceTab detail={d} />}
        {tab === "scenarios" && <ScenariosTab detail={d} />}
        {tab === "decision" && <DecisionTab data={data} />}
        {tab === "report" && <ReportTab data={data} />}
      </div>
    </div>
  );
}
