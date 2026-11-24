/** All disruption cases (GET /runs with A4 case fields): search, filters, sorting and pagination. */
import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { Inbox, PlusSquare, Search, SlidersHorizontal, X } from "lucide-react";
import { runsApi } from "@/api/endpoints";
import type { RunSummary, WorkflowStatus } from "@/api/types";
import { useIdentity } from "@/auth/IdentityProvider";
import { can } from "@/auth/permissions";
import { PageHeader } from "@/components/layout/PageHeader";
import { Badge, Button, DataTable, EmptyState, ErrorState, Panel, Skeleton, type Column } from "@/components/ui";
import { cx } from "@/lib/cx";
import { formatDate, formatRelative, humanize } from "@/lib/format";
import { nodeLabel, SEVERITY_META, severityMeta, STATUS_META, type Severity } from "@/lib/status";
import { DEFAULT_FILTERS, filterRuns, queueOrder, suppliersOf, type QueueFilters } from "@/features/overview/derive";
import o from "@/features/overview/overview.module.css";
import s from "./cases.module.css";

export function CaseListPage() {
  const { user } = useIdentity();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const [filters, setFilters] = useState<QueueFilters>(() => ({
    ...DEFAULT_FILTERS, status: (params.get("status") as QueueFilters["status"]) ?? "all", mineOnly: params.get("mine") === "1",
  }));
  const q = useQuery({ queryKey: ["runs", "all"], queryFn: ({ signal }) => runsApi.list({ limit: 200 }, signal) });
  const runs = q.data ?? [];
  const rows = useMemo(() => filterRuns(runs, filters, user?.user_id ?? null).sort(queueOrder), [runs, filters, user]);
  const suppliers = useMemo(() => suppliersOf(runs), [runs]);
  const set = (patch: Partial<QueueFilters>) => setFilters((f) => ({ ...f, ...patch }));
  const filtered = JSON.stringify(filters) !== JSON.stringify(DEFAULT_FILTERS);

  const columns: Column<RunSummary>[] = [
    { key: "case", header: "Case", sortValue: (r) => r.case_id ?? "", render: (r) => (
      <div className={s.cell}><span className={s.strong}>{r.case_id ?? "Rejected signal"}</span>
        <span className={s.sub}>{r.disruption_type ? humanize(r.disruption_type) : `run ${r.run_id.slice(0, 8)}`}</span></div>) },
    { key: "severity", header: "Severity", sortValue: (r) => severityMeta(r.severity)?.order ?? 9,
      render: (r) => { const m = severityMeta(r.severity); return m ? <Badge tone={m.tone}>{m.label}</Badge> : <span className={s.muted}>—</span>; } },
    { key: "supplier", header: "Affected supplier", sortValue: (r) => r.affected_supplier_name ?? "", render: (r) => r.affected_supplier_id
      ? <div className={s.cell}><span>{(r.affected_supplier_name ?? "").replace(/\s*\(synthetic\)/i, "")}</span><span className={s.sub}>{r.affected_supplier_id}</span></div>
      : <span className={s.muted}>—</span> },
    { key: "item", header: "Affected item", sortValue: (r) => r.affected_item_id ?? "", secondary: true,
      render: (r) => r.affected_item_id ? <span className="nx-mono">{r.affected_item_id}</span> : <span className={s.muted}>—</span> },
    { key: "demand", header: "Demand", align: "right", sortValue: (r) => r.required_demand_units ?? -1, secondary: true,
      render: (r) => r.required_demand_units != null ? <span className="nx-tabular">{r.required_demand_units.toLocaleString()}</span> : <span className={s.muted}>—</span> },
    { key: "due", header: "Required by", sortValue: (r) => r.required_by_date ?? "", render: (r) => formatDate(r.required_by_date) },
    { key: "status", header: "Workflow status", sortValue: (r) => STATUS_META[r.status].order, render: (r) => (
      <div className={s.cell}><Badge tone={STATUS_META[r.status].tone} dot>{STATUS_META[r.status].label}</Badge>
        {r.current_node && r.status !== "completed" && <span className={s.sub}>{nodeLabel(r.current_node)}</span>}</div>) },
    { key: "updated", header: "Last updated", align: "right", sortValue: (r) => r.updated_at,
      render: (r) => <span className={s.muted} title={new Date(r.updated_at).toLocaleString()}>{formatRelative(r.updated_at)}</span> },
  ];

  return (
    <>
      <PageHeader eyebrow="Operations" title="Disruption Cases"
                  description="Every submitted disruption and where it is in the response workflow."
                  actions={user && can(user.role, "cases:submit")
                    ? <Link to="/cases/new" className={cx(o.linkButton, o.linkPrimary)}><PlusSquare size={15} aria-hidden="true" /> New disruption</Link>
                    : undefined} />
      <Panel flush>
        <div className={o.filters}>
          <label className={o.search}>
            <Search size={15} aria-hidden="true" />
            <input type="search" placeholder="Search case, supplier, item or type" value={filters.search}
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
            {suppliers.map((sp) => <option key={sp.id} value={sp.id}>{sp.name.replace(/\s*\(synthetic\)/i, "")}</option>)}
          </select>
          <select aria-label="Submitted" value={filters.period} onChange={(e) => set({ period: e.target.value as QueueFilters["period"] })}>
            <option value="all">Any time</option><option value="7d">Last 7 days</option><option value="30d">Last 30 days</option>
          </select>
          <label className={o.toggle}>
            <input type="checkbox" checked={filters.mineOnly} onChange={(e) => set({ mineOnly: e.target.checked })} /> Submitted by you
          </label>
          {filtered && <button type="button" className={o.clear} onClick={() => setFilters(DEFAULT_FILTERS)}><X size={13} aria-hidden="true" /> Clear</button>}
          <span className={s.count}>{q.isSuccess ? `${rows.length} of ${runs.length}` : ""}</span>
        </div>
        {q.isLoading && <div className={s.loading}>{[0, 1, 2, 3].map((i) => <Skeleton key={i} height={40} />)}</div>}
        {q.isError && <ErrorState error={q.error} title="Cases could not be loaded" onRetry={() => void q.refetch()} />}
        {q.isSuccess && (
          <DataTable columns={columns} rows={rows} rowKey={(r) => r.run_id} pageSize={12} caption="All disruption cases"
                     onRowClick={(r) => navigate(`/cases/${r.run_id}`)} rowLabel={(r) => `Open ${r.case_id ?? "run"}`}
                     empty={runs.length === 0
                       ? <EmptyState icon={<Inbox size={20} />} title="No disruption cases yet">Submitted disruptions appear here.</EmptyState>
                       : <EmptyState icon={<SlidersHorizontal size={20} />} title="No cases match these filters"
                                     action={<Button size="sm" onClick={() => setFilters(DEFAULT_FILTERS)}>Clear filters</Button>} />} />
        )}
      </Panel>
    </>
  );
}
