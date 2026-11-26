/**
 * Role dashboards, each composed around that role's primary task:
 * - Business User: personal case tracker (progress per case) and the report action.
 * - Supply-Chain Manager: decision command centre (urgency tiles, deadlines, queue with plan eligibility).
 * - Domain Expert: recorded consultations, document validity and review dates, cases under further review.
 * - Compliance Reviewer: audit metrics, recorded-event timeline, evidence coverage, decisions and reports.
 * - Administrator: service health, document index, workflow statistics and processing errors.
 * Everything drawn comes from backend records (see useOverviewData); counts are counts of returned records.
 */
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import {
  AlertTriangle, ArrowRight, BookCheck, FileText, CalendarClock, CheckCircle2, ClipboardCheck, Cpu, Database, FileCheck2, FileSearch, FileWarning,
  GitBranch, History, Hourglass, Library, ListChecks, MessagesSquare, PlusSquare, RefreshCcw, Search, ServerCog, ShieldCheck, Workflow, XCircle,
} from "lucide-react";
import type { Me, RunDetail, RunSummary } from "@/api/types";
import { ROLE_LABELS } from "@/auth/permissions";
import { Badge, EmptyState, ErrorState, InfoTip, Skeleton, TechnicalDetails } from "@/components/ui";
import { DayBars, DeadlineLanes, Donut, Legend, Ring, Section, StatTile, StepTrack, TileRow, type Segment, type VizTone } from "@/components/viz/Viz";
import { cx } from "@/lib/cx";
import { formatDate, formatDateTime, formatRelative, personName } from "@/lib/format";
import { severityMeta } from "@/lib/status";
import { DECISION_LABELS, REPORT_READY, REVIEW_REASON_LABELS, STATUS_META, stageLabel } from "@/lib/vocabulary";
import { decisionReason } from "@/features/approvals/DecisionQueue";
import { VALIDITY_META } from "@/features/evidence/validity";
import { consultationsFor, daysUntil, decisionQueue, dueLabel, knowledgeHealth, mergeActivity, recordedDecisions, type ActivityItem } from "./derive";
import { PlanComparison } from "./PlanComparison";
import { useOverviewData, type OverviewData } from "./useOverviewData";
import { casePhases, dueTone, eventsByDay, evidenceCoverage, planSummary, statusSegments, workflowTotals } from "./visual";
import s from "./dashboard.module.css";

export function OverviewPage({ user }: { user: Me }) {
  const data = useOverviewData(user);
  const Dashboard = { business_user: BusinessDashboard, supply_chain_manager: ManagerDashboard, domain_expert: ExpertDashboard,
    compliance_reviewer: ComplianceDashboard, administrator: AdminDashboard }[user.role];
  return <div className={s.page}><Dashboard data={data} user={user} /></div>;
}

// ---- shared ---------------------------------------------------------------------------------------------------------
/** What each workspace is for, and why the role does not do the rest (shown behind the "i" on the title). */
const ROLE_INFO: Record<string, string> = {
  business_user: "Report disruptions and follow them to an outcome. You don't approve plans: a Supply-Chain Manager is accountable for that decision.",
  supply_chain_manager: "Decide on response plans and resolve further reviews, most urgent first. NEXUS never chooses a plan; only eligible plans can be approved, always with a reason.",
  domain_expert: "Advise on documents and cases. Your advice is recorded by a manager; the manager decides, so advice and accountability stay separate.",
  compliance_reviewer: "Check decisions, evidence and the audit trail. This role is read-only, so the record it reviews can't be changed by it.",
  administrator: "Watch service health, the document index and processing errors. Administrators don't decide on cases.",
};

function Greeting({ user, title }: { user: Me; title: string }) {
  const date = new Date().toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" });
  return (
    <header className={s.greeting}>
      <h1 className={s.title}>{title}{ROLE_INFO[user.role] && <InfoTip label={title} size="md">{ROLE_INFO[user.role]}</InfoTip>}</h1>
      <span className={s.whoWhen}>{[...new Set([personName(user.display_name), ROLE_LABELS[user.role]])].join(" · ")} · {date}</span>
    </header>
  );
}

interface Action { to: string; label: string; icon?: ReactNode }

/** The one statement and action that matter now. The region name is the focus of the role. */
function Focus({ label, headline, note, info, primary, secondary = [], tone = "neutral", icon, loading }: {
  label: string; headline: ReactNode; note?: ReactNode; info?: ReactNode; primary?: Action; secondary?: Action[];
  tone?: "neutral" | "action" | "warning" | "ok"; icon?: ReactNode; loading?: boolean;
}) {
  return (
    <section className={cx(s.focus, s[`focus-${tone}`])} aria-label={label}>
      {icon && <span className={s.focusIcon} aria-hidden="true">{icon}</span>}
      <div className={s.focusText}>
        <span className={s.focusLabel}>{label}</span>
        {loading ? <Skeleton width="55%" height={22} /> : <p className={s.focusHeadline}>{headline}{info && <InfoTip label={label}>{info}</InfoTip>}</p>}
        {note && !loading && <p className={s.focusNote}>{note}</p>}
      </div>
      {(primary || secondary.length > 0) && (
        <div className={s.focusActions}>
          {primary && <Link to={primary.to} className={cx(s.btn, s.btnPrimary)}>{primary.icon}{primary.label}</Link>}
          {secondary.map((a) => <Link key={a.to} to={a.to} className={s.btn}>{a.icon}{a.label}</Link>)}
        </div>
      )}
    </section>
  );
}

function More({ to, children }: { to: string; children: ReactNode }) {
  return <Link to={to} className={s.more}>{children} <ArrowRight size={13} aria-hidden="true" /></Link>;
}
function Loading({ rows = 3, height = 40 }: { rows?: number; height?: number }) {
  return <div className={s.loading}>{Array.from({ length: rows }, (_, i) => <Skeleton key={i} height={height} />)}</div>;
}
function RunsError({ data }: { data: OverviewData }) {
  return <ErrorState error={data.runsQuery.error} title="Cases could not be loaded" onRetry={() => void data.runsQuery.refetch()} />;
}
const supplierOf = (r: RunSummary) => (r.affected_supplier_name ?? r.affected_supplier_id ?? "").replace(/\s*\(synthetic\)/i, "");
const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;

function Feed({ items, names, empty }: { items: ActivityItem[]; names: Map<string, string>; empty: string }) {
  if (items.length === 0) return <p className={s.quiet}>{empty}</p>;
  return (
    <ol className={s.feed}>
      {items.map((i) => (
        <li key={i.id}>
          <span className={cx(s.feedDot, s[`dot-${i.tone}`])} aria-hidden="true" />
          <span className={s.feedBody}>
            <span><Link to={`/cases/${i.runId}`} className={s.strong}>{i.caseId ?? "Rejected report"}</Link> {i.title}</span>
            <span className={s.meta}>{i.actorId ? `${personName(names.get(i.actorId) ?? i.actorId)} · ` : ""}{formatRelative(i.at)}</span>
          </span>
        </li>
      ))}
    </ol>
  );
}

// ---- Business User --------------------------------------------------------------------------------------------------
/** What happens next for the person who submitted the case (backend values only). */
export function nextForSubmitter(r: RunSummary, d: RunDetail | undefined): string {
  switch (r.status) {
    case "awaiting_approval": return "Next: a Supply-Chain Manager chooses a plan";
    case "manual_review": {
      const code = d?.pending_action?.reason_code;
      return `Next: a Supply-Chain Manager reviews it${code ? ` (${(REVIEW_REASON_LABELS[code] ?? code).replace(/^./, (c) => c.toLowerCase())})` : ""}`;
    }
    case "in_progress": return `NEXUS is working on it${r.current_node ? `: ${stageLabel(r.current_node).toLowerCase()}` : ""}`;
    case "completed": return d?.report_available ? `${STATUS_META.completed.label} · ${REPORT_READY.label.toLowerCase()}` : STATUS_META.completed.label;
    case "failed": return "Could not be processed: open it to see why";
    default: return STATUS_META[r.status].label;
  }
}

function BusinessDashboard({ data, user }: { data: OverviewData; user: Me }) {
  const mine = data.runs.filter((r) => r.submitted_by === user.user_id).sort((a, b) => b.created_at.localeCompare(a.created_at));
  const failed = mine.filter((r) => r.status === "failed");
  const withManager = mine.filter((r) => r.status === "awaiting_approval" || r.status === "manual_review").length;
  const analysing = mine.filter((r) => r.status === "in_progress").length;
  const resolved = mine.filter((r) => r.status === "completed" || r.status === "closed" || r.status === "escalated").length;
  const myIds = new Set(mine.map((r) => r.run_id));
  const updates = mergeActivity(data.histories.filter((h) => myIds.has(h.run.run_id)), 6);
  const loading = data.runsQuery.isLoading;

  return (
    <>
      <Greeting user={user} title="Your disruptions" />
      <Focus label="What you need to do" loading={loading} tone={failed.length ? "warning" : "ok"}
             icon={failed.length ? <AlertTriangle size={20} /> : <CheckCircle2 size={20} />}
             headline={failed.length ? `${plural(failed.length, "report")} could not be processed.`.replace(/^1 report could/, "1 of your reports could")
               : mine.length ? "Nothing needs your action right now." : "You have not reported a disruption yet."}
             info={failed.length ? "Open it, see what was wrong, and submit a corrected report." : undefined}
             primary={{ to: "/cases/new", label: "Report a disruption", icon: <PlusSquare size={16} aria-hidden="true" /> }}
             secondary={[{ to: "/ask", label: "Ask documents", icon: <FileSearch size={15} aria-hidden="true" /> }]} />

      {mine.length > 0 && (
        <TileRow label="Your reports at a glance">
          <StatTile icon={<ListChecks size={18} />} label="Reported by you" value={mine.length} tone="navy" to="/cases?view=all&mine=1" />
          <StatTile icon={<ClipboardCheck size={18} />} label="With a manager" value={withManager} tone="warning" to="/cases?view=decision&mine=1" />
          <StatTile icon={<Hourglass size={18} />} label="Being analysed" value={analysing} tone="info" to="/cases?view=analysing&mine=1" />
          <StatTile icon={<CheckCircle2 size={18} />} label="Resolved" value={resolved} tone="success" to="/cases?view=finished&mine=1" />
          {failed.length > 0 && <StatTile icon={<XCircle size={18} />} label="Need correcting" value={failed.length} tone="danger" to="/cases?view=failed&mine=1" emphasis />}
        </TileRow>
      )}

      {failed.length > 0 && (
        <Section title="Needs your attention">
          <ul className={s.attentionList}>
            {failed.slice(0, 4).map((r) => (
              <li key={r.run_id}><Link to={`/cases/${r.run_id}`} className={s.attentionRow}>
                <XCircle size={16} className={s.dangerIcon} aria-hidden="true" />
                <span className={s.strong}>{r.case_id ?? "Rejected report"}</span>
                <span className={s.meta}>Could not be processed · {formatRelative(r.created_at)}</span>
                <span className={s.attentionCta}>See why <ArrowRight size={13} aria-hidden="true" /></span>
              </Link></li>
            ))}
          </ul>
        </Section>
      )}

      <div className={s.cols}>
        <Section title="Your cases" action={mine.length > 0 ? <More to="/cases?view=all&mine=1">All your reports</More> : undefined}>
          {loading ? <Loading rows={2} height={110} /> : data.runsQuery.isError ? <RunsError data={data} /> : mine.length === 0
            ? <EmptyState icon={<PlusSquare size={20} />} title="No reports yet" /> : (
              <ul className={s.caseCards} aria-label="Your cases">
                {mine.slice(0, 6).map((r) => {
                  const st = STATUS_META[r.status];
                  return (
                    <li key={r.run_id}>
                      <Link to={`/cases/${r.run_id}`} className={s.caseCard}>
                        <span className={s.caseCardTop}>
                          <span className={s.strong}>{r.case_id ?? "Rejected report"}</span>
                          <Badge tone={st.tone} dot>{st.label}</Badge>
                        </span>
                        <span className={s.meta}>{supplierOf(r) || "—"}{r.required_by_date ? ` · needed by ${formatDate(r.required_by_date)}` : ""}</span>
                        <StepTrack steps={casePhases(r)} label={`${r.case_id ?? "Report"} progress`} />
                        <span className={s.next}>{nextForSubmitter(r, data.details.get(r.run_id))}</span>
                      </Link>
                    </li>
                  );
                })}
              </ul>
            )}
        </Section>
        <Section title="Recent updates" className={s.side}>
          {loading || (data.historiesLoading && updates.length === 0) ? <Loading /> : <Feed items={updates} names={data.names} empty="No updates yet." />}
        </Section>
      </div>
    </>
  );
}

// ---- Supply-Chain Manager -------------------------------------------------------------------------------------------
function PlanPips({ d }: { d: RunDetail | undefined }) {
  const p = planSummary(d);
  if (!p || p.drafted === 0) return null;
  return (
    <span className={s.pips} role="img" aria-label={`${p.eligible} of ${p.drafted} plans eligible for approval`}>
      {Array.from({ length: p.drafted }, (_, i) => <span key={i} className={cx(s.pip, i < p.eligible && s.pipOn)} />)}
    </span>
  );
}

function ManagerDashboard({ data, user }: { data: OverviewData; user: Me }) {
  const queue = decisionQueue(data.runs);
  const approvals = queue.filter((r) => r.status === "awaiting_approval").length;
  const reviews = queue.length - approvals;
  const dueSoon = queue.filter((r) => r.required_by_date && daysUntil(r.required_by_date) <= 7).length;
  const first = queue[0];
  const focusApproval = queue.find((r) => r.status === "awaiting_approval");
  const focusDetail = focusApproval ? data.details.get(focusApproval.run_id) : undefined;
  const mineDecided = recordedDecisions(data.histories, user.user_id).slice(0, 4);
  const analysing = data.runs.filter((r) => r.status === "in_progress");
  const loading = data.runsQuery.isLoading;
  const split = [approvals && `${plural(approvals, "plan")} to approve`, reviews && `${plural(reviews, "further review")}`].filter(Boolean).join(" and ");
  const lanes = queue.filter((r) => r.required_by_date).slice(0, 8).map((r) => ({
    id: r.run_id, label: r.case_id ?? "—", days: daysUntil(r.required_by_date!), date: formatDate(r.required_by_date), tone: dueTone(r.required_by_date),
    to: `/cases/${r.run_id}?tab=decision`,
  }));

  return (
    <>
      <Greeting user={user} title="Decision centre" />
      <Focus label="Your next decision" loading={loading} tone={queue.length ? "action" : "ok"} icon={queue.length ? <ClipboardCheck size={20} /> : <CheckCircle2 size={20} />}
             headline={queue.length ? `${queue.length} ${queue.length === 1 ? "case needs" : "cases need"} your decision: ${split}.` : "No decisions are waiting for you."}
             note={first ? <>Most urgent: <strong>{first.case_id}</strong> · needed {formatDate(first.required_by_date)} ({dueLabel(first.required_by_date)})</> : undefined}
             primary={first ? { to: `/cases/${first.run_id}?tab=decision`, label: `Open ${first.case_id}`, icon: <ArrowRight size={15} aria-hidden="true" /> } : undefined}
             secondary={[{ to: "/cases/new", label: "Report a disruption", icon: <PlusSquare size={15} aria-hidden="true" /> }]} />

      <TileRow label="Decision workload">
        <StatTile icon={<ClipboardCheck size={18} />} label="Plans to approve" value={approvals} tone="accent" to="/approvals" emphasis={approvals > 0} />
        <StatTile icon={<AlertTriangle size={18} />} label="Further reviews" value={reviews} tone="warning" to="/approvals" emphasis={reviews > 0} />
        <StatTile icon={<CalendarClock size={18} />} label="Needed within 7 days" value={dueSoon} tone={dueSoon ? "danger" : "neutral"} to="/cases?view=decision" />
        <StatTile icon={<Hourglass size={18} />} label="Being analysed" value={analysing.length} tone="info" to="/cases?view=analysing" />
      </TileRow>

      {focusApproval && (
        <Section title="Plans awaiting your approval" action={approvals > 1 ? <More to="/approvals">{approvals} cases</More> : undefined}>
          {focusDetail ? <PlanComparison detail={focusDetail} /> : <Skeleton height={180} />}
        </Section>
      )}

      <div className={s.cols}>
        <Section title="Decision queue" action={queue.length > 0 ? <More to="/approvals">All decisions ({queue.length})</More> : undefined}>
          {loading ? <Loading rows={4} /> : data.runsQuery.isError ? <RunsError data={data} /> : queue.length === 0
            ? <EmptyState icon={<ClipboardCheck size={20} />} title="Nothing to decide" /> : (
              <ol className={s.queue} aria-label="Decision queue">
                {queue.slice(0, 6).map((r, i) => {
                  const d = data.details.get(r.run_id);
                  const approval = r.status === "awaiting_approval";
                  const sev = severityMeta(r.severity);
                  const reason = decisionReason(r, d);
                  const tone = dueTone(r.required_by_date);
                  return (
                    <li key={r.run_id}>
                      <Link to={`/cases/${r.run_id}?tab=decision`} className={s.queueRow}>
                        <span className={s.queuePos} aria-hidden="true">{i + 1}</span>
                        <span className={s.queueMain}>
                          <span className={s.queueTop}>
                            <span className={s.strong}>{r.case_id}</span>
                            <span className={cx(s.kind, approval ? s.kindApprove : s.kindReview)}>{approval ? "Approve a plan" : "Further review"}</span>
                            {sev && (sev.tone === "danger" || sev.tone === "warning") && <span className={cx(s.sev, s[`sev-${sev.tone}`])}>{sev.label}</span>}
                          </span>
                          <span className={s.queueSub}>
                            {approval && <PlanPips d={d} />}
                            {reason ? <span>{reason}</span> : data.detailsLoading ? <Skeleton width={140} height={12} /> : null}
                          </span>
                        </span>
                        {r.required_by_date && (
                          <span className={cx(s.dueChip, s[`due-${tone}`])}><CalendarClock size={13} aria-hidden="true" />{dueLabel(r.required_by_date)}</span>
                        )}
                        <ArrowRight size={15} className={s.chev} aria-hidden="true" />
                      </Link>
                    </li>
                  );
                })}
              </ol>
            )}
        </Section>
        <div className={s.side}>
          <Section title="Required delivery dates" info="Waiting cases by days until the required delivery date. Red is overdue; amber is due within 7 days.">
            {loading ? <Loading rows={3} height={20} /> : lanes.length === 0 ? <p className={s.quiet}>No waiting case has a required date.</p>
              : <DeadlineLanes lanes={lanes} label="Days until each waiting case's required delivery date" />}
          </Section>
          <Section title="Your recent decisions">
            {data.historiesLoading && mineDecided.length === 0 ? <Loading rows={2} /> : mineDecided.length === 0
              ? <p className={s.quiet}>None recorded yet.</p> : (
                <ul className={s.records}>
                  {mineDecided.map((x) => (
                    <li key={`${x.runId}:${x.at}`}>
                      <Link to={`/cases/${x.runId}?tab=decision`} className={s.record}>
                        <span className={s.recordTop}><span className={s.strong}>{x.caseId}</span><span className={s.recordWhat}>{DECISION_LABELS[x.decision] ?? x.decision}</span></span>
                        <span className={s.quote}>“{x.rationale}”</span>
                        <span className={s.meta}>{formatDateTime(x.at)}</span>
                      </Link>
                    </li>
                  ))}
                </ul>
              )}
          </Section>
        </div>
      </div>
    </>
  );
}

// ---- Domain Expert --------------------------------------------------------------------------------------------------
function ExpertDashboard({ data, user }: { data: OverviewData; user: Me }) {
  const consultations = consultationsFor(data.histories, user.user_id);
  const reviews = decisionQueue(data.runs).filter((r) => r.status === "manual_review");
  const runById = new Map(data.runs.map((r) => [r.run_id, r]));
  const sources = data.sourcesQuery.data?.sources ?? [];
  const asOf = data.sourcesQuery.data?.as_of;
  const health = knowledgeHealth(sources);
  const loading = data.runsQuery.isLoading || (data.historiesLoading && consultations.length === 0);
  const reviewLanes = asOf ? [...sources].filter((d) => d.approval_status === "approved")
    .sort((a, b) => a.review_due_date.localeCompare(b.review_due_date)).slice(0, 6)
    .map((d) => {
      const days = Math.round((Date.parse(`${d.review_due_date}T00:00:00Z`) - Date.parse(`${asOf}T00:00:00Z`)) / 86_400_000);
      return { id: `${d.doc_id}:${d.version}`, label: d.doc_id, days, date: formatDate(d.review_due_date), tone: (days < 0 ? "danger" : days <= 60 ? "warning" : "accent") as VizTone, to: "/knowledge" };
    }) : [];

  return (
    <>
      <Greeting user={user} title="Consultations & documents" />
      <Focus label="Your consultations" loading={loading} icon={<MessagesSquare size={20} />}
             headline={consultations.length ? `${consultations.length} ${consultations.length === 1 ? "consultation has" : "consultations have"} been recorded with you.` : "No consultation has been recorded with you yet."}
             info="Only consultations a manager records in NEXUS appear here."
             primary={{ to: "/knowledge", label: "Check documents", icon: <Library size={15} aria-hidden="true" /> }}
             secondary={[{ to: "/ask", label: "Ask documents", icon: <FileSearch size={15} aria-hidden="true" /> }]} />

      <div className={s.cols}>
        <Section title="Recorded with you">
          {loading ? <Loading rows={2} height={64} /> : consultations.length === 0
            ? <EmptyState icon={<MessagesSquare size={20} />} title="None recorded" /> : (
              <ul className={s.records}>
                {consultations.map((c) => {
                  const run = runById.get(c.runId);
                  return (
                    <li key={`${c.runId}:${c.at}`}>
                      <Link to={`/cases/${c.runId}?tab=decision`} className={s.record}>
                        <span className={s.recordTop}><span className={s.strong}>{c.caseId}</span>
                          {run && <Badge tone={STATUS_META[run.status].tone} dot>{STATUS_META[run.status].label}</Badge>}</span>
                        <span className={s.quote}>“{c.notes}”</span>
                        <span className={s.meta}>Recorded by {personName(data.names.get(c.recordedBy) ?? c.recordedBy)} · {formatDateTime(c.at)}</span>
                      </Link>
                    </li>
                  );
                })}
              </ul>
            )}

          <h3 className={s.subhead}>Cases under further review</h3>
          {reviews.length === 0 ? <p className={s.quiet}>None.</p> : (
            <ul className={s.compactList}>
              {reviews.slice(0, 5).map((r) => {
                const code = data.details.get(r.run_id)?.pending_action?.reason_code;
                return (
                  <li key={r.run_id}><Link to={`/cases/${r.run_id}`} className={s.compactRow}>
                    <FileWarning size={15} className={s.warnIcon} aria-hidden="true" />
                    <span className={s.strong}>{r.case_id}</span>
                    <span className={s.meta}>{code ? REVIEW_REASON_LABELS[code] ?? code : supplierOf(r)}</span>
                  </Link></li>
                );
              })}
            </ul>
          )}
        </Section>

        <div className={s.side}>
          <Section title="Document library" action={<More to="/knowledge">Library</More>}>
            {data.sourcesQuery.isLoading ? <Skeleton height={80} /> : (
              <>
                <div className={s.ringRow}>
                  <Ring value={health.usable} total={health.total} tone={health.notUsable.length ? "warning" : "success"} label="Documents usable as evidence today" />
                  <div>
                    <p className={s.bigLine}>{health.usable} of {health.total} usable</p>
                    <p className={s.meta}>{health.indexed} in the document index</p>
                  </div>
                </div>
                {health.notUsable.length === 0 ? <p className={s.okLine}><BookCheck size={14} aria-hidden="true" /> All approved documents are usable today.</p> : (
                  <ul className={s.compactList}>
                    {health.notUsable.map((d) => (
                      <li key={`${d.doc_id}:${d.version}`} className={s.compactRow}>
                        <span className={s.strong}>{d.doc_id}</span>
                        <Badge tone={VALIDITY_META[d.validity]?.tone ?? "warning"}>{VALIDITY_META[d.validity]?.label ?? d.validity}</Badge>
                      </li>
                    ))}
                  </ul>
                )}
              </>
            )}
          </Section>
          {sources.length > 0 && (
            <Section title="Approved documents">
              <ul className={s.docShelf}>
                {[...sources].filter((d) => d.approval_status === "approved").sort((a, b) => a.name.localeCompare(b.name)).slice(0, 6).map((d) => (
                  <li key={`${d.doc_id}:${d.version}`}><Link to="/knowledge" className={s.docRow}>
                    <FileText size={15} className={s.docIcon} aria-hidden="true" />
                    <span className={s.docText}><span className={s.strong}>{d.name.replace(/\s*\(synthetic\)/i, "")}</span><span className={s.meta}>{d.doc_id} · v{d.version}</span></span>
                    <span className={cx(s.validDot, d.validity === "usable" ? s.validOk : s.validWarn)} title={VALIDITY_META[d.validity]?.label ?? d.validity} />
                  </Link></li>
                ))}
              </ul>
            </Section>
          )}
          {reviewLanes.length > 0 && (
            <Section title="Review due">
              <DeadlineLanes lanes={reviewLanes} label="Days until each approved document's review date" />
            </Section>
          )}
        </div>
      </div>
    </>
  );
}

// ---- Compliance Reviewer --------------------------------------------------------------------------------------------
function ComplianceDashboard({ data, user }: { data: OverviewData; user: Me }) {
  const decisions = recordedDecisions(data.histories);
  const approvedRuns = data.runs.filter((r) => r.status === "completed").sort((a, b) => b.updated_at.localeCompare(a.updated_at));
  const approvals = decisions.filter((d) => d.decision === "approve").length;
  const rejections = decisions.filter((d) => d.decision === "reject").length;
  const reviewActions = decisions.length - approvals - rejections;
  const reports = approvedRuns.filter((r) => data.details.get(r.run_id)?.report_available).length;
  const coverage = evidenceCoverage([...data.details.values()]);
  const days = eventsByDay(data.histories, 14);
  const loading = data.runsQuery.isLoading;
  const decisionSegments: Segment[] = [
    { label: "Approvals", value: approvals, tone: "success" }, { label: "Rejections", value: rejections, tone: "danger" },
    { label: "Further-review actions", value: reviewActions, tone: "accent" },
  ];

  return (
    <>
      <Greeting user={user} title="Audit overview" />
      <Focus label="Read-only audit access" loading={loading} icon={<ShieldCheck size={20} />}
             headline={`${plural(decisions.length, "decision")} recorded · ${plural(approvedRuns.length, "plan")} approved.`}
             primary={{ to: "/activity", label: "Open audit trail", icon: <History size={15} aria-hidden="true" /> }}
             secondary={[{ to: "/cases?view=all", label: "All cases" }]} />

      <TileRow label="Audit records">
        <StatTile icon={<History size={18} />} label="Decisions recorded" value={decisions.length} tone="navy" />
        <StatTile icon={<CheckCircle2 size={18} />} label="Plans approved" value={approvals} tone="success" />
        <StatTile icon={<XCircle size={18} />} label="Rejections" value={rejections} tone="danger" />
        <StatTile icon={<FileCheck2 size={18} />} label="Final reports ready" value={reports} tone="accent" />
      </TileRow>

      <div className={s.cols}>
        <div className={s.main}>
          <Section title="Recorded activity, last 14 days" action={<More to="/activity">Audit trail</More>}>
            {data.historiesLoading && data.histories.length === 0 ? <Skeleton height={110} /> : <DayBars data={days} label="Recorded events per day" />}
          </Section>
          <Section title="Recorded decisions">
            {data.historiesLoading && decisions.length === 0 ? <Loading rows={2} /> : decisions.length === 0
              ? <EmptyState icon={<History size={20} />} title="No decisions recorded yet" /> : (
                <ol className={s.auditList}>
                  {decisions.slice(0, 8).map((x) => (
                    <li key={`${x.runId}:${x.at}`}>
                      <span className={cx(s.auditDot, s[`dot-${x.decision === "approve" ? "success" : x.decision === "reject" ? "danger" : "accent"}`])} aria-hidden="true" />
                      <Link to={`/cases/${x.runId}?tab=decision`} className={s.record}>
                        <span className={s.recordTop}><span className={s.strong}>{x.caseId}</span><span className={s.recordWhat}>{DECISION_LABELS[x.decision] ?? x.decision}</span></span>
                        <span className={s.quote}>“{x.rationale}”</span>
                        <span className={s.meta}>By {personName(data.names.get(x.actorId) ?? x.actorId)} · {formatDateTime(x.at)}</span>
                      </Link>
                    </li>
                  ))}
                </ol>
              )}
          </Section>
        </div>
        <div className={s.side}>
          <Section title="Decision mix" info="Recorded manager decisions by type: approvals, rejections, change requests and further-review outcomes.">
            {decisions.length === 0 ? <p className={s.quiet}>No decisions yet.</p> : (
              <div className={s.donutRow}><Donut segments={decisionSegments} size={104} thickness={13} centerLabel="decisions" label="Recorded decisions by type" /><Legend segments={decisionSegments} /></div>
            )}
          </Section>
          <Section title="Evidence coverage" info="Plans whose every material claim cites a usable, approved passage, across the loaded cases.">
            {data.detailsLoading && coverage.plans === 0 ? <Skeleton height={72} /> : coverage.plans === 0 ? <p className={s.quiet}>No plans in the loaded cases.</p> : (
              <div className={s.ringRow}>
                <Ring value={coverage.supported} total={coverage.plans} tone="accent" label="Plans with all cited claims supported" />
                <div>
                  <p className={s.bigLine}>{coverage.supported} of {coverage.plans} plans fully supported</p>
                  <p className={s.meta}>{coverage.claimsPassed} of {coverage.claims} cited claims passed · {plural(data.details.size, "case")}</p>
                </div>
              </div>
            )}
          </Section>
          <Section title="Final reports">
            {loading ? <Loading rows={2} /> : approvedRuns.length === 0 ? <p className={s.quiet}>No plan has been approved yet.</p> : (
              <ul className={s.compactList}>
                {approvedRuns.slice(0, 5).map((r) => {
                  const d = data.details.get(r.run_id);
                  return (
                    <li key={r.run_id} className={s.compactRow}>
                      <FileCheck2 size={15} className={s.okIcon} aria-hidden="true" />
                      <Link to={`/cases/${r.run_id}`} className={s.strong}>{r.case_id}</Link>
                      {d?.report_available ? <Link to={`/cases/${r.run_id}?tab=report`} className={s.inlineLink}>Open report</Link> : <span className={s.meta}>…</span>}
                    </li>
                  );
                })}
              </ul>
            )}
          </Section>
        </div>
      </div>
    </>
  );
}

// ---- Administrator --------------------------------------------------------------------------------------------------
const SERVICES: Record<string, { label: string; icon: ReactNode }> = {
  database: { label: "Case database", icon: <Database size={18} /> },
  checkpointer: { label: "Workflow state", icon: <Workflow size={18} /> },
  groq_api_key: { label: "Plan-drafting service", icon: <Cpu size={18} /> },
  embedding_model: { label: "Document search model", icon: <Search size={18} /> },
  vector_index: { label: "Document index", icon: <Library size={18} /> },
};

function AdminDashboard({ data, user }: { data: OverviewData; user: Me }) {
  const q = data.readyQuery;
  const comps = Object.entries(q.data?.components ?? {});
  const notReady = comps.filter(([, c]) => c.status !== "ok" && c.status !== "configured");
  const failed = data.runs.filter((r) => r.status === "failed");
  const health = knowledgeHealth(data.sourcesQuery.data?.sources ?? []);
  const build = data.sourcesQuery.data?.active_index_build;
  const segments = statusSegments(data.runs);
  const totals = workflowTotals(data.histories);

  return (
    <>
      <Greeting user={user} title="Platform status" />
      <Focus label="Platform readiness" loading={q.isLoading} tone={q.isError || (q.data && !q.data.ready) ? "warning" : "ok"}
             icon={q.data?.ready ? <CheckCircle2 size={20} /> : <AlertTriangle size={20} />}
             headline={q.isError ? "Readiness could not be checked." : q.data?.ready ? "All required services are ready." : `${notReady.length} ${notReady.length === 1 ? "service needs" : "services need"} attention.`}
             primary={{ to: "/system", label: "Open System Health", icon: <ServerCog size={15} aria-hidden="true" /> }}
             secondary={[{ to: "/activity", label: "Activity history", icon: <History size={15} aria-hidden="true" /> }]} />

      <Section title="Services">
        {q.isLoading ? <Loading rows={1} height={64} /> : q.isError ? <ErrorState error={q.error} title="Readiness could not be loaded" onRetry={() => void q.refetch()} /> : (
          <>
            <ul className={s.services} aria-label="Service health">
              {comps.map(([k, c]) => {
                const ok = c.status === "ok", lazy = c.status === "configured";
                return (
                  <li key={k} className={cx(s.service, ok ? s.serviceOk : lazy ? s.serviceInfo : s.serviceWarn)}>
                    <span className={s.serviceIcon} aria-hidden="true">{SERVICES[k]?.icon ?? <ServerCog size={18} />}</span>
                    <span className={s.serviceName}>{SERVICES[k]?.label ?? k}</span>
                    <span className={s.serviceState}><span className={s.stateDot} aria-hidden="true" />{ok ? "Ready" : lazy ? "Loads on first use" : "Needs attention"}</span>
                  </li>
                );
              })}
            </ul>
            <TechnicalDetails>
              <ul className={s.techList}>{comps.map(([k, c]) => <li key={k}><span className="nx-mono">{k}</span>: {Object.entries(c).map(([ck, cv]) => `${ck}=${String(cv)}`).join(", ")}</li>)}</ul>
            </TechnicalDetails>
          </>
        )}
      </Section>

      <div className={s.cols3}>
        <Section title="Cases by status" action={<More to="/cases?view=all">Cases</More>}>
          {data.runsQuery.isLoading ? <Skeleton height={110} /> : data.runs.length === 0 ? <p className={s.quiet}>No cases yet.</p> : (
            <div className={s.donutRow}><Donut segments={segments} size={110} thickness={14} centerLabel="cases" label="Cases by status" /><Legend segments={segments} /></div>
          )}
        </Section>
        <Section title="Document index" action={<More to="/knowledge">Library</More>}>
          {data.sourcesQuery.isLoading ? <Skeleton height={80} /> : (
            <div className={s.ringRow}>
              <Ring value={health.indexed} total={health.total} tone={build ? "success" : "warning"} label="Documents in the active index" />
              <div>
                <p className={s.bigLine}>{build ? "Index active" : "No active index"}</p>
                <p className={s.meta}>{health.indexed} of {health.total} indexed · {health.usable} usable{build?.built_at ? ` · built ${formatDate(String(build.built_at).slice(0, 10))}` : ""}</p>
              </div>
            </div>
          )}
        </Section>
        <Section title={`Workflow, last ${data.histories.length} cases`}>
          {data.historiesLoading && data.histories.length === 0 ? <Skeleton height={80} /> : (
            <ul className={s.statList}>
              <li><GitBranch size={15} aria-hidden="true" /><span>Plan-drafting attempts</span><strong>{totals.attempts}</strong></li>
              <li><RefreshCcw size={15} aria-hidden="true" /><span>Further reviews opened</span><strong>{totals.reviews}</strong></li>
              <li><ClipboardCheck size={15} aria-hidden="true" /><span>Decisions recorded</span><strong>{totals.decisions}</strong></li>
              <li className={totals.errors ? s.statWarn : undefined}><AlertTriangle size={15} aria-hidden="true" /><span>Errors recorded</span><strong>{totals.errors}</strong></li>
            </ul>
          )}
        </Section>
      </div>

      <Section title="Could not be processed">
        {failed.length === 0 ? <p className={s.okLine}><CheckCircle2 size={14} aria-hidden="true" /> No failed reports.</p> : (
          <ul className={s.compactList}>
            {failed.slice(0, 5).map((r) => (
              <li key={r.run_id}><Link to={`/cases/${r.run_id}`} className={s.compactRow}>
                <XCircle size={15} className={s.dangerIcon} aria-hidden="true" />
                <span className={s.strong}>{r.case_id ?? "Rejected report"}</span>
                <span className={s.meta}>{formatDateTime(r.created_at)}</span>
              </Link></li>
            ))}
          </ul>
        )}
      </Section>
    </>
  );
}
