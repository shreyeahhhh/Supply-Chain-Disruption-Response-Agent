/** Operations Overview: role-aware, built only from backend data (see useOverviewData). */
import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  Activity, ArrowRight, ClipboardCheck, FileSearch, Inbox, Library, PlusSquare, Search, ServerCog,
  SlidersHorizontal, X,
} from "lucide-react";
import type { Me, RunSummary, WorkflowStatus } from "@/api/types";
import { can, ROLE_LABELS } from "@/auth/permissions";
import { PageHeader } from "@/components/layout/PageHeader";
import { Badge, Button, DataTable, EmptyState, ErrorState, Panel, Skeleton, type Column } from "@/components/ui";
import { cx } from "@/lib/cx";
import { formatDate, formatRelative, personName } from "@/lib/format";
import { nodeLabel, SEVERITY_META, severityMeta, STATUS_META, type Severity } from "@/lib/status";
import {
  countBy, DEFAULT_FILTERS, filterRuns, knowledgeHealth, mergeActivity, queueOrder, suppliersOf, type ActivityItem,
  type QueueFilters,
} from "./derive";
import { actionsFor, kpisFor, welcomeLine, type Kpi } from "./roles";
import { useOverviewData, type OverviewData } from "./useOverviewData";
import s from "./overview.module.css";

export function OverviewPage({ user }: { user: Me }) {
  const data = useOverviewData(user);
  const navigate = useNavigate();
  const ctx = { data, userId: user.user_id };
  const [filters, setFilters] = useState<QueueFilters>(() => ({ ...DEFAULT_FILTERS, mineOnly: user.role === "business_user" }));
  const kpis = kpisFor(user.role, ctx);
  const applyKpi = (k: Kpi) => {
    if (k.href) navigate(k.href);
    else if (k.filter) setFilters({ ...DEFAULT_FILTERS, mineOnly: false, ...k.filter });
  };
  const today = new Date().toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long", year: "numeric" });

  return (
    <div className={s.page}>
      <PageHeader eyebrow={today} title={`Welcome, ${personName(user.display_name)}`}
                  description={<><span className={s.role}>{ROLE_LABELS[user.role]}</span> · {welcomeLine(user.role, ctx)}</>}
                  actions={<QuickActions user={user} />} />

      <div className={s.kpis} role="group" aria-label="Operational summary">
        {kpis.map((k) => (
          <KpiTile key={k.key} kpi={k} active={isActive(k, filters)} onClick={() => applyKpi(k)} />
        ))}
      </div>

      <div className={s.mainGrid}>
        <QueuePanel data={data} user={user} filters={filters} setFilters={setFilters} />
        <div className={s.sideColumn}>
          <ActionCentre data={data} user={user} />
          <Breakdowns data={data} onStatus={(st) => setFilters((f) => ({ ...f, status: st }))}
                      onSeverity={(sv) => setFilters((f) => ({ ...f, severity: sv }))} />
        </div>
      </div>

      <div className={s.bottomGrid}>
        <ActivityPanel data={data} />
        {user.role === "administrator" ? <SystemSummary data={data} /> : <KnowledgePanel data={data} />}
      </div>
    </div>
  );
}

function isActive(k: Kpi, f: QueueFilters): boolean {
  if (!k.filter) return false;
  const merged = { ...DEFAULT_FILTERS, mineOnly: false, ...k.filter };
  return merged.status === f.status && merged.mineOnly === f.mineOnly && f.severity === "all" && f.supplier === "all";
}

// ---- header actions -------------------------------------------------------------------------------------------
function QuickActions({ user }: { user: Me }) {
  return (
    <>
      {can(user.role, "decisions:make") && (
        <Link to="/approvals" className={s.linkButton}><ClipboardCheck size={15} aria-hidden="true" /> Review queue</Link>
      )}
      {can(user.role, "system:read") && (
        <Link to="/system" className={s.linkButton}><ServerCog size={15} aria-hidden="true" /> System Health</Link>
      )}
      <Link to="/ask" className={s.linkButton}><FileSearch size={15} aria-hidden="true" /> Ask documents</Link>
      {can(user.role, "cases:submit") && (
        <Link to="/cases/new" className={cx(s.linkButton, s.linkPrimary)}><PlusSquare size={15} aria-hidden="true" /> New disruption</Link>
      )}
    </>
  );
}

// ---- KPI tiles ---------------------------------------------------------------------------------------------------
function KpiTile({ kpi, active, onClick }: { kpi: Kpi; active: boolean; onClick: () => void }) {
  const interactive = Boolean(kpi.filter || kpi.href);
  const body = (
    <>
      <span className={s.kpiLabel}><span className={cx(s.kpiDot, s[`dot-${kpi.tone ?? "neutral"}`])} aria-hidden="true" />{kpi.label}</span>
      <span className={s.kpiValue}>{kpi.value === null ? <Skeleton width={48} height={28} /> : kpi.value}</span>
      <span className={s.kpiCaption}>{kpi.caption}</span>
    </>
  );
  if (!interactive) return <div className={s.kpi}>{body}</div>;
  return (
    <button type="button" className={cx(s.kpi, s.kpiButton, active && s.kpiActive)} onClick={onClick}
            aria-pressed={kpi.filter ? active : undefined}
            title={kpi.href ? "Open System Health" : "Filter the case queue"}>
      {body}
    </button>
  );
}

// ---- case queue ----------------------------------------------------------------------------------------------------
function QueuePanel({ data, user, filters, setFilters }: {
  data: OverviewData; user: Me; filters: QueueFilters; setFilters: (f: QueueFilters) => void;
}) {
  const navigate = useNavigate();
  const rows = useMemo(() => filterRuns(data.runs, filters, user.user_id).sort(queueOrder),
    [data.runs, filters, user.user_id]);
  const suppliers = useMemo(() => suppliersOf(data.runs), [data.runs]);
  const filtered = JSON.stringify(filters) !== JSON.stringify({ ...DEFAULT_FILTERS, mineOnly: filters.mineOnly });
  const set = (patch: Partial<QueueFilters>) => setFilters({ ...filters, ...patch });

  const columns: Column<RunSummary>[] = [
    { key: "case", header: "Case", sortValue: (r) => r.case_id ?? "", render: (r) => (
      <div className={s.caseCell}>
        <span className={s.caseId}>{r.case_id ?? "Rejected signal"}</span>
        <span className={s.caseSub}>{r.disruption_type ? r.disruption_type.replace(/_/g, " ") : `run ${r.run_id.slice(0, 8)}`}</span>
      </div>) },
    { key: "severity", header: "Severity", width: "96px", sortValue: (r) => severityMeta(r.severity)?.order ?? 9,
      render: (r) => { const m = severityMeta(r.severity); return m ? <Badge tone={m.tone}>{m.label}</Badge> : <span className={s.muted}>—</span>; } },
    { key: "supplier", header: "Affected supplier", sortValue: (r) => r.affected_supplier_name ?? "", secondary: true, render: (r) => (
      r.affected_supplier_id ? <div className={s.caseCell}><span>{shortName(r.affected_supplier_name) ?? r.affected_supplier_id}</span>
        <span className={s.caseSub}>{r.affected_supplier_id}</span></div> : <span className={s.muted}>—</span>) },
    { key: "due", header: "Required by", width: "110px", sortValue: (r) => r.required_by_date ?? "",
      render: (r) => <span className="nx-tabular">{formatDate(r.required_by_date)}</span> },
    { key: "status", header: "Status", sortValue: (r) => STATUS_META[r.status].order, render: (r) => (
      <div className={s.caseCell}>
        <Badge tone={STATUS_META[r.status].tone} dot>{STATUS_META[r.status].label}</Badge>
        {r.status === "in_progress" && r.current_node && <span className={s.caseSub}>{nodeLabel(r.current_node)}</span>}
      </div>) },
    { key: "updated", header: "Updated", width: "100px", align: "right", sortValue: (r) => r.updated_at, secondary: true,
      render: (r) => <span className={s.muted}>{formatRelative(r.updated_at)}</span> },
  ];

  return (
    <Panel flush title="Disruption case queue"
           description="Cases needing a decision come first, then by severity and most recent activity."
           actions={<Link to="/cases" className={s.panelLink}>All cases <ArrowRight size={14} aria-hidden="true" /></Link>}>
      <div className={s.filters}>
        <label className={s.search}>
          <Search size={15} aria-hidden="true" />
          <input type="search" placeholder="Search case, supplier or item" value={filters.search}
                 onChange={(e) => set({ search: e.target.value })} aria-label="Search cases" />
        </label>
        <select aria-label="Status" value={filters.status} onChange={(e) => set({ status: e.target.value as QueueFilters["status"] })}>
          <option value="all">All statuses</option>
          <option value="open">Open (needs work)</option>
          {(Object.keys(STATUS_META) as WorkflowStatus[]).map((st) => <option key={st} value={st}>{STATUS_META[st].label}</option>)}
        </select>
        <select aria-label="Severity" value={filters.severity} onChange={(e) => set({ severity: e.target.value as QueueFilters["severity"] })}>
          <option value="all">All severities</option>
          {(Object.keys(SEVERITY_META) as Severity[]).map((sv) => <option key={sv} value={sv}>{SEVERITY_META[sv].label}</option>)}
        </select>
        <select aria-label="Affected supplier" value={filters.supplier} onChange={(e) => set({ supplier: e.target.value })}>
          <option value="all">All suppliers</option>
          {suppliers.map((sp) => <option key={sp.id} value={sp.id}>{shortName(sp.name)}</option>)}
        </select>
        <select aria-label="Submitted" value={filters.period} onChange={(e) => set({ period: e.target.value as QueueFilters["period"] })}>
          <option value="all">Any time</option>
          <option value="7d">Last 7 days</option>
          <option value="30d">Last 30 days</option>
        </select>
        {user.role === "business_user" && (
          <label className={s.toggle}>
            <input type="checkbox" checked={filters.mineOnly} onChange={(e) => set({ mineOnly: e.target.checked })} />
            My submissions
          </label>
        )}
        {filtered && (
          <button type="button" className={s.clear} onClick={() => setFilters({ ...DEFAULT_FILTERS, mineOnly: filters.mineOnly })}>
            <X size={13} aria-hidden="true" /> Clear filters
          </button>
        )}
      </div>
      {data.runsQuery.isLoading && <div className={s.loadingRows}>{[0, 1, 2, 3].map((i) => <Skeleton key={i} height={40} />)}</div>}
      {data.runsQuery.isError && <ErrorState error={data.runsQuery.error} title="Cases could not be loaded"
                                             onRetry={() => void data.runsQuery.refetch()} />}
      {data.runsQuery.isSuccess && (
        <DataTable columns={columns} rows={rows} rowKey={(r) => r.run_id} pageSize={8} caption="Disruption cases"
                   onRowClick={(r) => navigate(`/cases/${r.run_id}`)} rowLabel={(r) => `Open ${r.case_id ?? "run"}`}
                   empty={data.runs.length === 0 ? (
                     <EmptyState icon={<Inbox size={20} />} title="No disruption cases yet"
                                 action={can(user.role, "cases:submit") ? <Link to="/cases/new" className={cx(s.linkButton, s.linkPrimary)}>
                                   <PlusSquare size={15} aria-hidden="true" /> Submit a disruption</Link> : undefined}>
                       Cases appear here as soon as a disruption signal is submitted.
                     </EmptyState>
                   ) : (
                     <EmptyState icon={<SlidersHorizontal size={20} />} title="No cases match these filters"
                                 action={<Button size="sm" onClick={() => setFilters({ ...DEFAULT_FILTERS, mineOnly: false })}>Show all cases</Button>}>
                       {filters.mineOnly ? "You have no submissions matching these filters." : "Adjust or clear the filters to see more cases."}
                     </EmptyState>
                   )} />
      )}
    </Panel>
  );
}

function shortName(name: string | null | undefined): string | null {
  return name ? name.replace(/\s*\(synthetic\)\s*/i, "") : null;
}

// ---- action centre ---------------------------------------------------------------------------------------------------
function ActionCentre({ data, user }: { data: OverviewData; user: Me }) {
  const items = actionsFor(user.role, { data, userId: user.user_id });
  const title = { supply_chain_manager: "Decisions required", business_user: "Your cases", domain_expert: "Needs inspection",
    compliance_reviewer: "Ready for audit", administrator: "Needs attention" }[user.role];
  return (
    <Panel flush title={title} actions={items.length > 0 ? <Badge tone="outline">{items.length}</Badge> : undefined}>
      {!data.runsQuery.isSuccess ? (
        <div className={s.loadingRows}>{[0, 1, 2].map((i) => <Skeleton key={i} height={36} />)}</div>
      ) : items.length === 0 ? (
        <p className={s.calm}>Nothing needs your attention right now.</p>
      ) : (
        <ul className={s.actions}>
          {items.slice(0, 6).map((a) => (
            <li key={a.key}>
              <Link to={a.href} className={s.action}>
                <span className={cx(s.actionBar, s[`bar-${a.tone}`])} aria-hidden="true" />
                <span className={s.actionText}>
                  <span className={s.actionTitle}>{a.title}</span>
                  {a.meta && <span className={s.actionMeta}>{a.meta}</span>}
                </span>
                <ArrowRight size={14} className={s.actionArrow} aria-hidden="true" />
              </Link>
            </li>
          ))}
        </ul>
      )}
      {items.length > 6 && <div className={s.more}>{items.length - 6} more in the case queue</div>}
    </Panel>
  );
}

// ---- breakdowns ---------------------------------------------------------------------------------------------------------
function Breakdowns({ data, onStatus, onSeverity }: {
  data: OverviewData; onStatus: (s: WorkflowStatus) => void; onSeverity: (s: Severity) => void;
}) {
  const status = countBy(data.runs.map((r) => r.status));
  const severity = countBy(data.runs.map((r) => r.severity as Severity | null));
  const total = data.runs.length;
  const sevTotal = [...severity.values()].reduce((a, b) => a + b, 0);
  return (
    <Panel title="Case distribution" description={total ? `${total} case${total === 1 ? "" : "s"} in total` : undefined}>
      {!data.runsQuery.isSuccess ? <Skeleton height={120} /> : total === 0 ? (
        <p className={s.calmInline}>Distributions appear once cases exist.</p>
      ) : (
        <div className={s.breakdowns}>
          <BarList title="By workflow status" total={total}
                   rows={(Object.keys(STATUS_META) as WorkflowStatus[]).filter((k) => status.get(k))
                     .map((k) => ({ key: k, label: STATUS_META[k].label, value: status.get(k)!, tone: STATUS_META[k].tone, onClick: () => onStatus(k) }))} />
          <BarList title="By severity" total={sevTotal}
                   rows={(Object.keys(SEVERITY_META) as Severity[]).filter((k) => severity.get(k))
                     .map((k) => ({ key: k, label: SEVERITY_META[k].label, value: severity.get(k)!, tone: SEVERITY_META[k].tone, onClick: () => onSeverity(k) }))}
                   note={total > sevTotal ? `${total - sevTotal} rejected signal${total - sevTotal === 1 ? "" : "s"} without severity` : undefined} />
        </div>
      )}
    </Panel>
  );
}

function BarList({ title, rows, total, note }: {
  title: string; total: number; note?: string;
  rows: Array<{ key: string; label: string; value: number; tone: string; onClick: () => void }>;
}) {
  return (
    <div>
      <div className={s.barTitle}>{title}</div>
      <ul className={s.bars}>
        {rows.map((r) => (
          <li key={r.key}>
            <button type="button" className={s.barRow} onClick={r.onClick} title={`Filter the queue: ${r.label}`}>
              <span className={s.barLabel}>{r.label}</span>
              <span className={s.barTrack}><span className={cx(s.barFill, s[`fill-${r.tone}`])}
                                                 style={{ width: `${Math.max(4, (r.value / Math.max(total, 1)) * 100)}%` }} /></span>
              <span className={s.barValue}>{r.value}</span>
            </button>
          </li>
        ))}
      </ul>
      {note && <p className={s.barNote}>{note}</p>}
    </div>
  );
}

// ---- activity ---------------------------------------------------------------------------------------------------------------
function ActivityPanel({ data }: { data: OverviewData }) {
  const items = useMemo(() => mergeActivity(data.histories), [data.histories]);
  const loading = data.runsQuery.isLoading || (data.historiesLoading && items.length === 0);
  return (
    <Panel flush title="Recent workflow activity" description="Derived from the recorded history of the most recent cases."
           actions={<Link to="/activity" className={s.panelLink}>Activity history <ArrowRight size={14} aria-hidden="true" /></Link>}>
      {loading ? <div className={s.loadingRows}>{[0, 1, 2, 3].map((i) => <Skeleton key={i} height={34} />)}</div>
        : items.length === 0 ? (
          <EmptyState icon={<Activity size={20} />} title="No workflow activity yet">
            Submissions, workflow transitions and decisions are listed here as they happen.
          </EmptyState>
        ) : (
          <ol className={s.feed}>
            {items.map((i) => <FeedItem key={i.id} item={i} names={data.names} />)}
          </ol>
        )}
    </Panel>
  );
}

function FeedItem({ item, names }: { item: ActivityItem; names: Map<string, string> }) {
  const actor = item.actorId ? personName(names.get(item.actorId) ?? item.actorId) : null;
  return (
    <li className={s.feedItem}>
      <span className={cx(s.feedDot, s[`dot-${item.tone}`])} aria-hidden="true" />
      <div className={s.feedBody}>
        <div className={s.feedTop}>
          <Link to={`/cases/${item.runId}`} className={s.feedCase}>{item.caseId ?? `Run ${item.runId.slice(0, 8)}`}</Link>
          <span className={s.feedTitle}>{item.title}</span>
        </div>
        {(item.detail || actor) && (
          <div className={s.feedMeta}>
            {actor && <span>{actor}</span>}
            {item.detail && <span className={s.feedDetail}>{item.detail}</span>}
          </div>
        )}
      </div>
      <time className={s.feedTime} dateTime={item.at} title={new Date(item.at).toLocaleString()}>{formatRelative(item.at)}</time>
    </li>
  );
}

// ---- knowledge and system ------------------------------------------------------------------------------------------------------
function KnowledgePanel({ data }: { data: OverviewData }) {
  const q = data.sourcesQuery;
  const h = knowledgeHealth(q.data?.sources ?? []);
  const build = q.data?.active_index_build;
  return (
    <Panel title="Knowledge base health" description="Approved documents used as evidence"
           actions={<Link to="/knowledge" className={s.panelLink}>Documents <ArrowRight size={14} aria-hidden="true" /></Link>}>
      {q.isLoading ? <Skeleton height={120} /> : q.isError ? <ErrorState error={q.error} title="Documents could not be loaded" /> : (
        <div className={s.knowledge}>
          <div className={s.statRow}>
            <Stat label="Approved" value={h.approved} />
            <Stat label="Usable today" value={h.usable} tone={h.usable === h.approved ? "success" : "warning"} />
            <Stat label="Indexed" value={h.indexed} />
          </div>
          <div className={s.indexLine}>
            <Library size={14} aria-hidden="true" />
            {build ? <span>Index <span className="nx-mono">{String(build.index_build_id)}</span> · {String(build.embedding_model).split("/").pop()}</span>
              : <span className={s.warnText}>No active index: run ingestion before submitting cases</span>}
          </div>
          {(q.data?.sources ?? []).length > 0 && (
            <ul className={s.docList}>
              {(q.data?.sources ?? []).filter((d) => d.approval_status === "approved").map((d) => (
                <li key={`${d.doc_id}:${d.version}`}>
                  <span className={s.docText}><span className={s.docId}>{d.doc_id} <span className={s.muted}>v{d.version}</span></span>
                    <span className={s.docType}>{DOC_TYPES[d.doc_type] ?? d.doc_type} · review {formatDate(d.review_due_date)}</span></span>
                  <Badge tone={d.validity === "usable" ? "success" : "warning"}>{d.validity === "usable" ? "Usable" : d.validity.replace(/_/g, " ")}</Badge>
                </li>))}
            </ul>
          )}
          {h.approved > 0 && h.notUsable.length === 0 && <p className={s.okText}>All approved documents are valid as evidence today.</p>}
        </div>
      )}
    </Panel>
  );
}

const DOC_TYPES: Record<string, string> = { contract: "Contract", sop: "Procedure (SOP)", supplier_policy: "Supplier policy" };

function SystemSummary({ data }: { data: OverviewData }) {
  const q = data.readyQuery;
  const labels: Record<string, string> = { database: "Database", checkpointer: "Workflow checkpoints", groq_api_key: "LLM provider",
    embedding_model: "Embedding model", vector_index: "Vector index" };
  return (
    <Panel title="System health" description="Required platform services"
           actions={<Link to="/system" className={s.panelLink}>Details <ArrowRight size={14} aria-hidden="true" /></Link>}>
      {q.isLoading ? <Skeleton height={120} /> : q.isError ? <ErrorState error={q.error} title="Readiness could not be loaded" /> : (
        <ul className={s.services}>
          {Object.entries(q.data?.components ?? {}).map(([k, c]) => (
            <li key={k}><span>{labels[k] ?? k}</span>
              <Badge tone={c.status === "ok" ? "success" : c.status === "configured" ? "info" : "warning"} dot>
                {c.status === "ok" ? "Ready" : c.status === "configured" ? "Loads on use" : c.status}</Badge></li>
          ))}
        </ul>
      )}
    </Panel>
  );
}

function Stat({ label, value, tone }: { label: string; value: number; tone?: "success" | "warning" }) {
  return (
    <div className={s.stat}>
      <span className={cx(s.statValue, tone && s[`text-${tone}`])}>{value}</span>
      <span className={s.statLabel}>{label}</span>
    </div>
  );
}

