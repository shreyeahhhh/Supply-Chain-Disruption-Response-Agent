/**
 * Role dashboards. Each role gets its own priorities, primary action and information hierarchy:
 * - Business User: their own submissions and whether they need to do anything.
 * - Supply-Chain Manager: decisions waiting, most urgent first.
 * - Domain Expert: consultations actually recorded with them, and the health of the document library.
 * - Compliance Reviewer: recorded decisions, final reports and the route to the audit trail.
 * - Administrator: platform readiness and operations; technical details only here.
 * Everything comes from the backend (see useOverviewData); counts are counts of returned records, never estimates.
 */
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { Activity, ArrowRight, BookCheck, ClipboardCheck, FileCheck2, FileSearch, History, Library, MessagesSquare, PlusSquare, ServerCog } from "lucide-react";
import type { Me, RunDetail, RunSummary, WorkflowStatus } from "@/api/types";
import { ROLE_LABELS } from "@/auth/permissions";
import { PageHeader } from "@/components/layout/PageHeader";
import { Badge, EmptyState, ErrorState, Panel, Skeleton, TechnicalDetails } from "@/components/ui";
import { cx } from "@/lib/cx";
import { formatDate, formatDateTime, formatRelative, personName } from "@/lib/format";
import { DECISION_LABELS, REPORT_READY, REVIEW_REASON_LABELS, STATUS_META, stageLabel, TERMS } from "@/lib/vocabulary";
import { DecisionQueue } from "@/features/approvals/DecisionQueue";
import { VALIDITY_META } from "@/features/evidence/validity";
import { consultationsFor, countBy, decisionQueue, dueLabel, knowledgeHealth, mergeActivity, recordedDecisions, type ActivityItem } from "./derive";
import { HISTORY_LIMIT, useOverviewData, type OverviewData } from "./useOverviewData";
import s from "./overview.module.css";

export function OverviewPage({ user }: { user: Me }) {
  const data = useOverviewData(user);
  const Dashboard = { business_user: BusinessDashboard, supply_chain_manager: ManagerDashboard, domain_expert: ExpertDashboard,
    compliance_reviewer: ComplianceDashboard, administrator: AdminDashboard }[user.role];
  return <div className={s.page}><Dashboard data={data} user={user} /></div>;
}

// ---- shared building blocks ------------------------------------------------------------------------------------------
const today = () => new Date().toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long", year: "numeric" });

function Header({ user, title }: { user: Me; title: string }) {
  return <PageHeader eyebrow={today()} title={title}
                     description={<>Signed in as <strong>{personName(user.display_name)}</strong> · <span className={s.role}>{ROLE_LABELS[user.role]}</span></>} />;
}

interface HeroAction { to: string; label: string; icon?: ReactNode }

/** The one thing this person should know and do now: a sentence, an explanation and a single primary action. */
function Hero({ label, headline, detail, primary, secondary = [], tone = "neutral", loading }: {
  label: string; headline: ReactNode; detail?: ReactNode; primary?: HeroAction; secondary?: HeroAction[];
  tone?: "neutral" | "action" | "warning"; loading?: boolean;
}) {
  return (
    <section className={cx(s.hero, tone === "action" && s.heroAction, tone === "warning" && s.heroWarning)} aria-label={label}>
      <div className={s.heroText}>
        <div className={s.heroLabel}>{label}</div>
        {loading ? <Skeleton width="60%" height={24} /> : <p className={s.heroHeadline}>{headline}</p>}
        {detail && !loading && <p className={s.heroDetail}>{detail}</p>}
      </div>
      {(primary || secondary.length > 0) && (
        <div className={s.heroActions}>
          {primary && <Link to={primary.to} className={cx(s.linkButton, s.linkPrimary)}>{primary.icon}{primary.label}</Link>}
          {secondary.map((a) => <Link key={a.to} to={a.to} className={s.linkButton}>{a.icon}{a.label}</Link>)}
        </div>
      )}
    </section>
  );
}

function PanelLink({ to, children }: { to: string; children: ReactNode }) {
  return <Link to={to} className={s.panelLink}>{children} <ArrowRight size={14} aria-hidden="true" /></Link>;
}

function Loading() { return <div className={s.loadingRows}>{[0, 1, 2].map((i) => <Skeleton key={i} height={40} />)}</div>; }

function RunsError({ data }: { data: OverviewData }) {
  return <ErrorState error={data.runsQuery.error} title="Cases could not be loaded" onRetry={() => void data.runsQuery.refetch()} />;
}

const supplierOf = (r: RunSummary) => (r.affected_supplier_name ?? r.affected_supplier_id ?? "").replace(/\s*\(synthetic\)/i, "");

function BarList({ title, rows, total }: { title: string; rows: Array<{ label: string; value: number; tone: string; to: string }>; total: number }) {
  return (
    <div>
      <div className={s.barTitle}>{title}</div>
      <ul className={s.bars}>
        {rows.filter((r) => r.value > 0).map((r) => (
          <li key={r.label}>
            <Link to={r.to} className={s.barRow}>
              <span className={s.barLabel}>{r.label}</span>
              <span className={s.barTrack}><span className={cx(s.barFill, s[`fill-${r.tone}`])} style={{ width: `${total ? (r.value / total) * 100 : 0}%` }} /></span>
              <span className={s.barValue}>{r.value}</span>
            </Link>
          </li>
        ))}
      </ul>
    </div>
  );
}

function StatusBars({ runs }: { runs: RunSummary[] }) {
  const c = countBy(runs.map((r) => r.status));
  const rows = (Object.keys(STATUS_META) as WorkflowStatus[]).sort((a, b) => STATUS_META[a].order - STATUS_META[b].order)
    .map((st) => ({ label: STATUS_META[st].label, value: c.get(st) ?? 0, tone: STATUS_META[st].tone, to: `/cases?status=${st}` }));
  return <BarList title="Cases by status" rows={rows} total={runs.length} />;
}

function Feed({ items, names, empty }: { items: ActivityItem[]; names: Map<string, string>; empty: string }) {
  if (items.length === 0) return <EmptyState icon={<Activity size={20} />} title={empty} />;
  return (
    <ol className={s.feed}>
      {items.map((i) => {
        const actor = i.actorId ? personName(names.get(i.actorId) ?? i.actorId) : null;
        return (
          <li key={i.id} className={s.feedItem}>
            <span className={cx(s.feedDot, s[`dot-${i.tone}`])} aria-hidden="true" />
            <div className={s.feedBody}>
              <div className={s.feedTop}>
                <Link to={`/cases/${i.runId}`} className={s.feedCase}>{i.caseId ?? `Run ${i.runId.slice(0, 8)}`}</Link>
                <span className={s.feedTitle}>{i.title}</span>
              </div>
              {(i.detail || actor) && <div className={s.feedMeta}>{actor && <span>{actor}</span>}{i.detail && <span className={s.feedDetail}>{i.detail}</span>}</div>}
            </div>
            <time className={s.feedTime} dateTime={i.at} title={new Date(i.at).toLocaleString()}>{formatRelative(i.at)}</time>
          </li>
        );
      })}
    </ol>
  );
}

function CaseLine({ r, meta, aside }: { r: RunSummary; meta?: ReactNode; aside?: ReactNode }) {
  const st = STATUS_META[r.status];
  return (
    <li>
      <Link to={`/cases/${r.run_id}`} className={s.caseLine}>
        <span className={s.caseLineMain}>
          <span className={s.caseLineTop}><span className={s.caseId}>{r.case_id ?? "Rejected report"}</span><Badge tone={st.tone} dot>{st.label}</Badge></span>
          {meta && <span className={s.caseSub}>{meta}</span>}
        </span>
        {aside && <span className={s.caseLineAside}>{aside}</span>}
        <ArrowRight size={14} className={s.caseLineArrow} aria-hidden="true" />
      </Link>
    </li>
  );
}

// ---- Business User ---------------------------------------------------------------------------------------------------
/** What happens next for a person who submitted the case (backend values only). */
export function nextForSubmitter(r: RunSummary, d: RunDetail | undefined): string {
  switch (r.status) {
    case "awaiting_approval": return "Next: a Supply-Chain Manager chooses a plan";
    case "manual_review": {
      const code = d?.pending_action?.reason_code;
      return `Next: a Supply-Chain Manager reviews it${code ? ` (${(REVIEW_REASON_LABELS[code] ?? code).replace(/^./, (c) => c.toLowerCase())})` : ""}`;
    }
    case "in_progress": return `NEXUS is working on it${r.current_node ? `: ${stageLabel(r.current_node).toLowerCase()}` : ""}`;
    case "completed": return d?.report_available ? `${STATUS_META.completed.label} · ${REPORT_READY.label.toLowerCase()}` : STATUS_META.completed.label;
    case "failed": return "Could not be processed: open it to see why, then submit a corrected report";
    default: return STATUS_META[r.status].label;
  }
}

function BusinessDashboard({ data, user }: { data: OverviewData; user: Me }) {
  const mine = data.runs.filter((r) => r.submitted_by === user.user_id).sort((a, b) => b.created_at.localeCompare(a.created_at));
  const failed = mine.filter((r) => r.status === "failed");
  const withManager = mine.filter((r) => r.status === "awaiting_approval" || r.status === "manual_review").length;
  const analysing = mine.filter((r) => r.status === "in_progress").length;
  const approved = mine.filter((r) => r.status === "completed").length;
  const myIds = new Set(mine.map((r) => r.run_id));
  const updates = mergeActivity(data.histories.filter((h) => myIds.has(h.run.run_id)), 6);
  const parts = [withManager && `${withManager} with a Supply-Chain Manager`, analysing && `${analysing} being analysed`, approved && `${approved} with an approved plan`].filter(Boolean);
  const loading = data.runsQuery.isLoading;

  return (
    <>
      <Header user={user} title="Your disruption reports" />
      <Hero label="What you need to do" loading={loading} tone={failed.length ? "warning" : "neutral"}
            headline={failed.length ? `${failed.length} of your reports could not be processed.`
              : mine.length ? "Nothing needs your action right now." : "You have not reported a disruption yet."}
            detail={failed.length ? "Open it to see what was wrong, then submit a corrected report."
              : mine.length ? `Of the ${mine.length} reports ${TERMS.submittedByYou.toLowerCase()}: ${parts.join(", ") || "none are open"}. Supply-Chain Managers decide on the response plans; you can follow every case here.`
                : "When a supplier, shipment or stock problem threatens a delivery, report it. NEXUS finds the supporting documents, drafts response plans and passes them to a Supply-Chain Manager."}
            primary={{ to: "/cases/new", label: "Report a disruption", icon: <PlusSquare size={15} aria-hidden="true" /> }}
            secondary={[{ to: "/ask", label: "Ask documents", icon: <FileSearch size={15} aria-hidden="true" /> }]} />
      <div className={s.split}>
        <Panel flush title={TERMS.submittedByYou} description="Newest first, with what happens next"
               actions={mine.length > 0 ? <PanelLink to="/cases?view=all&mine=1">All your reports</PanelLink> : undefined}>
          {loading ? <Loading /> : data.runsQuery.isError ? <RunsError data={data} /> : mine.length === 0
            ? <EmptyState icon={<PlusSquare size={20} />} title="No reports yet">Reports you submit appear here with their status.</EmptyState> : (
              <ul className={s.caseLines}>
                {mine.slice(0, 8).map((r) => (
                  <CaseLine key={r.run_id} r={r} meta={<>{supplierOf(r)}{r.required_by_date && ` · ${TERMS.requiredDate.toLowerCase()} ${formatDate(r.required_by_date)}`}<br />{nextForSubmitter(r, data.details.get(r.run_id))}</>}
                            aside={<span className={s.muted}>{formatRelative(r.created_at)}</span>} />
                ))}
              </ul>
            )}
        </Panel>
        <Panel flush title="Recent updates on your reports" description="From each case's recorded history">
          {loading || (data.historiesLoading && updates.length === 0) ? <Loading /> : <Feed items={updates} names={data.names} empty="No updates yet" />}
        </Panel>
      </div>
    </>
  );
}

// ---- Supply-Chain Manager --------------------------------------------------------------------------------------------
function ManagerDashboard({ data, user }: { data: OverviewData; user: Me }) {
  const queue = decisionQueue(data.runs);
  const approvals = queue.filter((r) => r.status === "awaiting_approval").length;
  const reviews = queue.length - approvals;
  const first = queue[0];
  const mineDecided = recordedDecisions(data.histories, user.user_id).slice(0, 5);
  const analysing = data.runs.filter((r) => r.status === "in_progress");
  const loading = data.runsQuery.isLoading;
  const split = [approvals && `${approvals} ${approvals === 1 ? "plan" : "plans"} to approve`, reviews && `${reviews} ${reviews === 1 ? "further review" : "further reviews"}`].filter(Boolean).join(" and ");

  return (
    <>
      <Header user={user} title="Decisions waiting for you" />
      <Hero label="Your next decision" loading={loading} tone={queue.length ? "action" : "neutral"}
            headline={queue.length ? `${queue.length} ${queue.length === 1 ? "case needs" : "cases need"} your decision: ${split}.` : "No decisions are waiting for you."}
            detail={first ? <>Most urgent: <strong>{first.case_id}</strong>, {TERMS.requiredDate.toLowerCase()} {formatDate(first.required_by_date)} ({dueLabel(first.required_by_date)}). Cases are ordered by required delivery date, then severity.</>
              : "New cases appear here when plans are ready for approval or a case needs further review."}
            primary={first ? { to: `/cases/${first.run_id}?tab=decision`, label: `Open ${first.case_id}`, icon: <ClipboardCheck size={15} aria-hidden="true" /> } : undefined}
            secondary={[{ to: "/cases/new", label: "Report a disruption", icon: <PlusSquare size={15} aria-hidden="true" /> }]} />
      <div className={s.split}>
        <Panel flush title="Decision queue" description="Most urgent first"
               actions={queue.length > 0 ? <PanelLink to="/approvals">All decisions ({queue.length})</PanelLink> : undefined}>
          {loading ? <Loading /> : data.runsQuery.isError ? <RunsError data={data} /> : queue.length === 0
            ? <EmptyState icon={<ClipboardCheck size={20} />} title="Nothing to decide" />
            : <DecisionQueue runs={queue} details={data.details} loadingDetails={data.detailsLoading} limit={6} label="Decision queue" />}
        </Panel>
        <div className={s.stack}>
          <Panel flush title="Your recent decisions" description="As recorded, with your reasons">
            {data.historiesLoading && mineDecided.length === 0 ? <Loading /> : mineDecided.length === 0
              ? <EmptyState icon={<History size={20} />} title="You have not recorded a decision yet" /> : (
                <ul className={s.recordList}>
                  {mineDecided.map((x) => (
                    <li key={`${x.runId}:${x.at}`}>
                      <Link to={`/cases/${x.runId}?tab=decision`} className={s.recordRow}>
                        <span className={s.recordTop}><span className={s.caseId}>{x.caseId}</span><span>{DECISION_LABELS[x.decision] ?? x.decision}</span></span>
                        <span className={s.caseSub}>{formatDateTime(x.at)} · “{x.rationale}”</span>
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
          </Panel>
          {analysing.length > 0 && (
            <Panel flush title="Being analysed" description="NEXUS is still working on these; they need no decision yet">
              <ul className={s.caseLines}>{analysing.slice(0, 4).map((r) => <CaseLine key={r.run_id} r={r} meta={r.current_node ? stageLabel(r.current_node) : undefined} />)}</ul>
            </Panel>
          )}
        </div>
      </div>
    </>
  );
}

// ---- Domain Expert ---------------------------------------------------------------------------------------------------
function ExpertDashboard({ data, user }: { data: OverviewData; user: Me }) {
  const consultations = consultationsFor(data.histories, user.user_id);
  const reviews = decisionQueue(data.runs).filter((r) => r.status === "manual_review");
  const runById = new Map(data.runs.map((r) => [r.run_id, r]));
  const health = knowledgeHealth(data.sourcesQuery.data?.sources ?? []);
  const loading = data.runsQuery.isLoading || (data.historiesLoading && consultations.length === 0);

  return (
    <>
      <Header user={user} title="Your consultations and documents" />
      <Hero label="Your consultations" loading={loading}
            headline={consultations.length ? `${consultations.length} ${consultations.length === 1 ? "consultation has" : "consultations have"} been recorded with you.` : "No consultation has been recorded with you yet."}
            detail="When a Supply-Chain Manager asks for your advice on a case under further review, they record it in NEXUS and it appears here. NEXUS does not send consultation requests or collect replies."
            primary={{ to: "/knowledge", label: "Check documents", icon: <Library size={15} aria-hidden="true" /> }}
            secondary={[{ to: "/ask", label: "Ask documents", icon: <FileSearch size={15} aria-hidden="true" /> }]} />
      <div className={s.split}>
        <Panel flush title="Consultations recorded with you" description={`From the history of the ${HISTORY_LIMIT} most recently updated cases`}>
          {loading ? <Loading /> : consultations.length === 0
            ? <EmptyState icon={<MessagesSquare size={20} />} title="None recorded">Only consultations a manager has actually recorded are shown.</EmptyState> : (
              <ul className={s.recordList}>
                {consultations.map((c) => {
                  const run = runById.get(c.runId);
                  return (
                    <li key={`${c.runId}:${c.at}`}>
                      <Link to={`/cases/${c.runId}?tab=decision`} className={s.recordRow}>
                        <span className={s.recordTop}><span className={s.caseId}>{c.caseId}</span>
                          {run && <Badge tone={STATUS_META[run.status].tone} dot>{STATUS_META[run.status].label}</Badge>}</span>
                        <span className={s.caseSub}>Recorded by {personName(data.names.get(c.recordedBy) ?? c.recordedBy)} · {formatDateTime(c.at)}</span>
                        <span className={s.recordQuote}>“{c.notes}”</span>
                      </Link>
                    </li>
                  );
                })}
              </ul>
            )}
        </Panel>
        <div className={s.stack}>
          <Panel title="Document library" description="Approved documents that plans may cite" actions={<PanelLink to="/knowledge">Documents</PanelLink>}>
            {data.sourcesQuery.isLoading ? <Skeleton height={60} /> : health.notUsable.length === 0
              ? <p className={s.okText}><BookCheck size={14} aria-hidden="true" /> All {health.approved} approved documents are usable as evidence today.</p> : (
                <ul className={s.issueList}>
                  {health.notUsable.map((d) => (
                    <li key={`${d.doc_id}:${d.version}`}><span className={s.caseId}>{d.name}</span>
                      <span className={s.caseSub}>{d.doc_id} v{d.version}</span>
                      <Badge tone={VALIDITY_META[d.validity]?.tone ?? "warning"}>{VALIDITY_META[d.validity]?.label ?? d.validity}</Badge></li>
                  ))}
                </ul>
              )}
          </Panel>
          <Panel flush title="Cases under further review" description="Read-only: where a manager may ask for your advice">
            {reviews.length === 0 ? <EmptyState title="No cases under further review" /> : (
              <ul className={s.caseLines}>
                {reviews.slice(0, 5).map((r) => {
                  const code = data.details.get(r.run_id)?.pending_action?.reason_code;
                  return <CaseLine key={r.run_id} r={r} meta={code ? REVIEW_REASON_LABELS[code] ?? code : supplierOf(r)} />;
                })}
              </ul>
            )}
          </Panel>
        </div>
      </div>
    </>
  );
}

// ---- Compliance Reviewer ---------------------------------------------------------------------------------------------
function ComplianceDashboard({ data, user }: { data: OverviewData; user: Me }) {
  const decisions = recordedDecisions(data.histories);
  const approvedRuns = data.runs.filter((r) => r.status === "completed").sort((a, b) => b.updated_at.localeCompare(a.updated_at));
  const loading = data.runsQuery.isLoading;

  return (
    <>
      <Header user={user} title="Audit overview" />
      <Hero label="Read-only audit access" loading={loading}
            headline={`${decisions.length} ${decisions.length === 1 ? "decision" : "decisions"} recorded · ${approvedRuns.length} ${approvedRuns.length === 1 ? "plan" : "plans"} approved.`}
            detail="Every decision is stored with who made it, when and why, and every approved plan keeps its supporting documents. You can inspect everything; you cannot change anything."
            primary={{ to: "/activity", label: "Open audit trail", icon: <History size={15} aria-hidden="true" /> }}
            secondary={[{ to: "/cases", label: "All cases" }]} />
      <div className={s.split}>
        <Panel flush title="Recorded decisions" description={`Newest first, from the history of the ${HISTORY_LIMIT} most recently updated cases`}
               actions={<PanelLink to="/activity">Audit trail</PanelLink>}>
          {data.historiesLoading && decisions.length === 0 ? <Loading /> : decisions.length === 0
            ? <EmptyState icon={<History size={20} />} title="No decisions recorded yet">Approvals, rejections and further-review actions appear here once a manager records them.</EmptyState> : (
              <ul className={s.recordList}>
                {decisions.slice(0, 8).map((x) => (
                  <li key={`${x.runId}:${x.at}`}>
                    <Link to={`/cases/${x.runId}?tab=decision`} className={s.recordRow}>
                      <span className={s.recordTop}><span className={s.caseId}>{x.caseId}</span><span>{DECISION_LABELS[x.decision] ?? x.decision}</span></span>
                      <span className={s.caseSub}>By {personName(data.names.get(x.actorId) ?? x.actorId)} · {formatDateTime(x.at)}</span>
                      <span className={s.recordQuote}>“{x.rationale}”</span>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
        </Panel>
        <div className={s.stack}>
          <Panel flush title="Final reports" description="Approved plans with their supporting documents and decision record">
            {loading ? <Loading /> : approvedRuns.length === 0
              ? <EmptyState icon={<FileCheck2 size={20} />} title="No plan has been approved yet">Final reports appear here after a manager approves a plan.</EmptyState> : (
                <ul className={s.caseLines}>
                  {approvedRuns.slice(0, 6).map((r) => {
                    const d = data.details.get(r.run_id);
                    return <CaseLine key={r.run_id} r={r} meta={d?.report_available ? REPORT_READY.label : "Report status loading…"}
                                     aside={d?.report_available ? <Link to={`/cases/${r.run_id}?tab=report`} className={s.inlineLink}>Open report</Link> : undefined} />;
                  })}
                </ul>
              )}
          </Panel>
          <Panel title="All cases">{loading ? <Skeleton height={80} /> : data.runs.length ? <StatusBars runs={data.runs} /> : <p className={s.muted}>No cases yet.</p>}</Panel>
        </div>
      </div>
    </>
  );
}

// ---- Administrator ---------------------------------------------------------------------------------------------------
const SERVICE_LABELS: Record<string, { label: string; what: string }> = {
  database: { label: "Case database", what: "Stores cases, decisions and reports" },
  checkpointer: { label: "Workflow state", what: "Lets paused cases resume after a decision" },
  groq_api_key: { label: "Plan-drafting service", what: "Drafts response plans and answers questions" },
  embedding_model: { label: "Document search model", what: "Matches questions to document passages" },
  vector_index: { label: "Document index", what: "The searchable copy of the approved documents" },
};

function AdminDashboard({ data, user }: { data: OverviewData; user: Me }) {
  const q = data.readyQuery;
  const comps = Object.entries(q.data?.components ?? {});
  const notReady = comps.filter(([, c]) => c.status !== "ok" && c.status !== "configured");
  const open = data.runs.filter((r) => r.status === "awaiting_approval" || r.status === "manual_review" || r.status === "in_progress").length;
  const failed = data.runs.filter((r) => r.status === "failed");
  const health = knowledgeHealth(data.sourcesQuery.data?.sources ?? []);
  const build = data.sourcesQuery.data?.active_index_build;

  return (
    <>
      <Header user={user} title="Platform status" />
      <Hero label="Platform readiness" loading={q.isLoading} tone={q.data && !q.data.ready ? "warning" : "neutral"}
            headline={q.isError ? "Readiness could not be checked." : q.data?.ready ? "All required services are ready." : `${notReady.length} ${notReady.length === 1 ? "service needs" : "services need"} attention.`}
            detail={`${data.runs.length} cases recorded · ${open} open · ${failed.length} could not be processed.`}
            primary={{ to: "/system", label: "Open System Health", icon: <ServerCog size={15} aria-hidden="true" /> }}
            secondary={[{ to: "/activity", label: "Activity history", icon: <History size={15} aria-hidden="true" /> }]} />
      <div className={s.split}>
        <Panel title="Services" description="What each required service does and whether it is ready" actions={<PanelLink to="/system">System Health</PanelLink>}>
          {q.isLoading ? <Skeleton height={140} /> : q.isError ? <ErrorState error={q.error} title="Readiness could not be loaded" onRetry={() => void q.refetch()} /> : (
            <>
              <ul className={s.services}>
                {comps.map(([k, c]) => (
                  <li key={k}>
                    <span><span className={s.caseId}>{SERVICE_LABELS[k]?.label ?? k}</span><span className={s.caseSub}>{SERVICE_LABELS[k]?.what}</span></span>
                    <Badge tone={c.status === "ok" ? "success" : c.status === "configured" ? "info" : "warning"} dot>
                      {c.status === "ok" ? "Ready" : c.status === "configured" ? "Loads on first use" : "Needs attention"}</Badge>
                  </li>
                ))}
              </ul>
              <TechnicalDetails>
                <ul className={s.techList}>{comps.map(([k, c]) => <li key={k}><span className="nx-mono">{k}</span>: {Object.entries(c).map(([ck, cv]) => `${ck}=${String(cv)}`).join(", ")}</li>)}</ul>
              </TechnicalDetails>
            </>
          )}
        </Panel>
        <div className={s.stack}>
          <Panel title="Document library" actions={<PanelLink to="/knowledge">Documents</PanelLink>}>
            {data.sourcesQuery.isLoading ? <Skeleton height={60} /> : (
              <p className={health.notUsable.length ? s.warnText : s.okText}>
                {health.usable} of {health.total} documents usable as evidence · {health.indexed} in the document index{build ? "" : " · no active index"}
              </p>
            )}
          </Panel>
          <Panel title="Cases">{data.runsQuery.isLoading ? <Skeleton height={80} /> : data.runs.length ? <StatusBars runs={data.runs} /> : <p className={s.muted}>No cases yet.</p>}</Panel>
          {failed.length > 0 && (
            <Panel flush title="Could not be processed" description="Reports NEXUS stopped safely">
              <ul className={s.caseLines}>{failed.slice(0, 5).map((r) => <CaseLine key={r.run_id} r={r} meta={formatDateTime(r.created_at)} />)}</ul>
            </Panel>
          )}
        </div>
      </div>
    </>
  );
}

