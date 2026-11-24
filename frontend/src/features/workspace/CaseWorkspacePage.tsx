/**
 * Disruption case workspace. It opens with a plain-language summary (what happens next, who acts), then tabs for
 * the response plans, supporting documents, progress, the decision and the final report.
 * Everything shown comes from the backend (GET /runs/{id}, /history, /report, /knowledge/chunks); decisions are
 * submitted to the backend, which validates them. The frontend never computes feasibility, ranks or selects.
 */
import { useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { ArrowLeft } from "lucide-react";
import { useIdentity } from "@/auth/IdentityProvider";
import { can } from "@/auth/permissions";
import { Badge, Button, Callout, ErrorState, Panel, Skeleton, Tabs, type TabDef } from "@/components/ui";
import { formatDateTime, humanize, personName } from "@/lib/format";
import { STATUS_META, TERMS } from "@/lib/vocabulary";
import { CaseSummary } from "./CaseSummary";
import { DecisionTab } from "./DecisionTab";
import { EvidenceTab } from "./EvidenceTab";
import { OverviewTab } from "./OverviewTab";
import { ReportTab } from "./ReportTab";
import { ScenariosTab } from "./ScenariosTab";
import { useCase } from "./useCase";
import { WorkflowTab } from "./WorkflowTab";
import s from "./workspace.module.css";

/** Older links (``?tab=overview`` etc.) keep working. */
const TAB_ALIASES: Record<string, string> = { overview: "summary", workflow: "progress", evidence: "documents", scenarios: "plans" };

export function CaseWorkspacePage() {
  const { runId = "" } = useParams();
  const [params, setParams] = useSearchParams();
  const { user } = useIdentity();
  const data = useCase(runId);
  const d = data.detail.data;
  const canDecide = !!user && can(user.role, "decisions:make");
  const requested = params.get("tab") ?? "";
  const [tab, setTab] = useState(TAB_ALIASES[requested] ?? requested);

  const h = data.history.data;
  const pa = d?.pending_action ?? null;
  const showDecision = !!pa || (h?.decisions.length ?? 0) > 0 || (h?.review_cases.length ?? 0) > 0;
  const showReport = d?.report_available === true;
  const visible = new Set(["summary", "plans", "documents", "progress", ...(showDecision ? ["decision"] : []), ...(showReport ? ["report"] : [])]);

  useEffect(() => {
    if (!d) return;
    if (!tab) setTab(pa && canDecide ? "decision" : "summary");
  }, [d, tab, canDecide, pa]);
  const changeTab = (key: string) => { setTab(key); setParams({ tab: key }, { replace: true }); };
  // Arriving from "Report a disruption": confirm the submission once (the summary explains what happens next).
  const [justSubmitted, setJustSubmitted] = useState(params.get("submitted") === "1");
  // A tab that does not apply to this case (e.g. an old link to "report" before approval) falls back to the summary.
  const active = tab && (visible.has(tab) || (tab === "decision" && !h)) ? tab : "summary";

  const back = <Link to="/cases" className={`${s.back} nx-no-print`}><ArrowLeft size={14} aria-hidden="true" /> Disruption cases</Link>;
  if (data.detail.isLoading) return <>{back}<Panel><Skeleton height={28} width="40%" /><div style={{ height: 12 }} /><Skeleton height={160} /></Panel></>;
  if (data.detail.isError || !d) return <>{back}<Panel><ErrorState error={data.detail.error} title="This case could not be loaded" onRetry={() => void data.detail.refetch()} /></Panel></>;

  const status = STATUS_META[d.status];
  const docCount = Array.isArray(d.evidence?.items) ? (d.evidence.items as unknown[]).length : 0;
  const tabs: TabDef[] = [
    { key: "summary", label: "Summary" },
    { key: "plans", label: TERMS.Plans, badge: d.scenarios?.length || undefined },
    { key: "documents", label: TERMS.supportingDocuments, badge: docCount || undefined },
    { key: "progress", label: "Progress" },
    ...(showDecision ? [{ key: "decision", label: pa?.kind === "manual_review" ? "Further review" : "Decisions",
      badge: pa && canDecide ? "!" : undefined }] : []),
    ...(showReport ? [{ key: "report", label: "Final report" }] : []),
  ];

  return (
    <div className={s.page}>
      {back}
      <header className={s.header}>
        <div className={s.titleBlock}>
          <div className={s.eyebrow}>Disruption case{d.disruption_type ? ` · ${humanize(d.disruption_type)}` : ""}</div>
          <h1 className={s.title}>{d.case_id ?? "Rejected disruption report"}</h1>
          <div className={s.meta}>
            {d.affected_item_id && <span>Item <span className="nx-mono">{d.affected_item_id}</span></span>}
            <span>Submitted {formatDateTime(d.created_at)} by {personName(data.names.get(d.submitted_by) ?? d.submitted_by)}</span>
          </div>
        </div>
        <div className={s.badges}>
          <Badge tone={status.tone} dot>{status.label}</Badge>
        </div>
      </header>

      {justSubmitted && (
        <div className="nx-no-print">
          <Callout tone="success" title="Your disruption report was submitted">
            {d.pending_action && canDecide
              ? "NEXUS has processed it up to the point shown below. As a Supply-Chain Manager, you can now review it."
              : "NEXUS has processed it up to the point shown below. You do not need to do anything else; this page shows the outcome once a Supply-Chain Manager has decided."}
            <div style={{ marginTop: 8 }}><Button size="sm" variant="ghost" onClick={() => setJustSubmitted(false)}>Dismiss</Button></div>
          </Callout>
        </div>
      )}

      <CaseSummary detail={d} history={h} names={data.names} canDecide={canDecide} onOpen={changeTab} activeTab={active} />

      <div className="nx-no-print"><Tabs tabs={tabs} active={active} onChange={changeTab} label="Case sections" /></div>
      <div role="tabpanel" id={`panel-${active}`} aria-labelledby={`tab-${active}`} className={s.panel}>
        {active === "summary" && <OverviewTab detail={d} />}
        {active === "plans" && <ScenariosTab detail={d} />}
        {active === "documents" && <EvidenceTab detail={d} />}
        {active === "progress" && <WorkflowTab data={data} />}
        {active === "decision" && <DecisionTab data={data} onOpen={changeTab} />}
        {active === "report" && <ReportTab data={data} />}
      </div>
    </div>
  );
}
