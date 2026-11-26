/**
 * Disruption cases: the operational case register. Working views (needs a decision, being analysed, finished,
 * could not be processed), search and filters held in the URL so a view can be shared or bookmarked, urgency on
 * the required delivery date, and the next step for every open case. Cards replace the table on phones.
 * Data: GET /runs with the A4 case fields; statuses and dates are the backend's.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { ArrowRight, CalendarClock, Inbox, PlusSquare, Search, SlidersHorizontal, X } from "lucide-react";
import { runsApi } from "@/api/endpoints";
import type { RunSummary, WorkflowStatus } from "@/api/types";
import { useIdentity } from "@/auth/IdentityProvider";
import { can } from "@/auth/permissions";
import { PageHeader } from "@/components/layout/PageHeader";
import { Badge, Button, DataTable, EmptyState, ErrorState, Skeleton, type Column } from "@/components/ui";
import { cx } from "@/lib/cx";
import { formatDate, formatRelative, humanize } from "@/lib/format";
import { SEVERITY_META, severityMeta, type Severity } from "@/lib/status";
import { useMediaQuery } from "@/lib/useMediaQuery";
import { STATUS_META, stageLabel, TERMS } from "@/lib/vocabulary";
import { daysUntil, dueLabel, queueOrder, suppliersOf, urgencyOrder, withinPeriod, type Period } from "@/features/overview/derive";
import s from "./caseRegister.module.css";

export type View = "decision" | "analysing" | "finished" | "failed" | "all";

export const VIEWS: Array<{ key: View; label: string; statuses: WorkflowStatus[] | null; empty: string }> = [
  { key: "decision", label: "Needs a decision", statuses: ["awaiting_approval", "manual_review"], empty: "No case is waiting for a Supply-Chain Manager." },
  { key: "analysing", label: "Being analysed", statuses: ["in_progress"], empty: "NEXUS is not working on any case right now." },
  { key: "finished", label: "Finished", statuses: ["completed", "closed", "escalated"], empty: "No case has finished yet." },
  { key: "failed", label: "Could not be processed", statuses: ["failed"], empty: "Every report so far could be processed." },
  { key: "all", label: "All cases", statuses: null, empty: "No disruption has been reported yet." },
];

const OPEN: WorkflowStatus[] = ["awaiting_approval", "manual_review", "in_progress"];

export interface RegisterFilters { view: View; q: string; severity: "all" | Severity; supplier: string; period: Period; mine: boolean; status: WorkflowStatus | "" }

export function readFilters(p: URLSearchParams, defaultView: View = "decision"): RegisterFilters {
  const status = (p.get("status") ?? "") as WorkflowStatus | "";
  const view = (p.get("view") as View | null) ?? (status ? "all" : defaultView);
  return { view: VIEWS.some((v) => v.key === view) ? view : defaultView, q: p.get("q") ?? "", severity: (p.get("severity") as Severity | null) ?? "all",
    supplier: p.get("supplier") ?? "all", period: (p.get("period") as Period | null) ?? "all", mine: p.get("mine") === "1", status };
}

function writeFilters(f: RegisterFilters, defaultView: View): URLSearchParams {
  const p = new URLSearchParams();
  if (f.view !== defaultView) p.set("view", f.view);
  if (f.q) p.set("q", f.q);
  if (f.severity !== "all") p.set("severity", f.severity);
  if (f.supplier !== "all") p.set("supplier", f.supplier);
  if (f.period !== "all") p.set("period", f.period);
  if (f.mine) p.set("mine", "1");
  if (f.status) p.set("status", f.status);
  return p;
}

/** Filters other than the view (the view tabs show counts for these). */
export function applyFilters(runs: RunSummary[], f: RegisterFilters, userId: string | null): RunSummary[] {
  const q = f.q.trim().toLowerCase();
  return runs.filter((r) => {
    if (f.mine && r.submitted_by !== userId) return false;
    if (f.status && r.status !== f.status) return false;
    if (f.severity !== "all" && r.severity !== f.severity) return false;
    if (f.supplier !== "all" && r.affected_supplier_id !== f.supplier) return false;
    if (!withinPeriod(r.created_at, f.period)) return false;
    if (q) {
      const hay = [r.case_id, r.affected_supplier_id, r.affected_supplier_name, r.affected_item_id, r.affected_item_description, r.disruption_type]
        .filter(Boolean).join(" ").toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });
}

export function inView(r: RunSummary, v: View): boolean {
  const statuses = VIEWS.find((x) => x.key === v)!.statuses;
  return !statuses || statuses.includes(r.status);
}

/** Plain "what happens next" for open cases; null when the status badge says it all. */
export function nextStepText(r: RunSummary): string | null {
  if (r.status === "awaiting_approval") return "Waiting for a Supply-Chain Manager to choose a plan";
  if (r.status === "manual_review") return "Waiting for a Supply-Chain Manager to review";
  if (r.status === "in_progress") return r.current_node ? `NEXUS: ${stageLabel(r.current_node).toLowerCase()}` : "NEXUS is working on it";
  return null;
}

const supplierName = (r: RunSummary) => (r.affected_supplier_name ?? r.affected_supplier_id ?? "").replace(/\s*\(synthetic\)/i, "");

function Due({ r }: { r: RunSummary }) {
  if (!r.required_by_date) return <span className={s.muted}>—</span>;
  const open = OPEN.includes(r.status);
  const d = daysUntil(r.required_by_date);
  return (
    <span className={cx(s.due, open && d <= 7 && s.dueSoon, open && d < 0 && s.duePast)}>
      <span className="nx-tabular">{formatDate(r.required_by_date)}</span>
      {open && <span className={s.dueRel}>{dueLabel(r.required_by_date)}</span>}
    </span>
  );
}

export function CaseListPage() {
  const { user } = useIdentity();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  // Managers start on the cases waiting for them; everyone else starts on all cases.
  const defaultView: View = user && can(user.role, "decisions:make") ? "decision" : "all";
  const f = readFilters(params, defaultView);
  const set = (patch: Partial<RegisterFilters>) => setParams(writeFilters({ ...f, ...patch }, defaultView), { replace: true });
  const narrow = useMediaQuery("(max-width: 760px)");
  const [showFilters, setShowFilters] = useState(false);
  // On narrow screens the view tabs scroll sideways: keep the selected one in sight.
  const tabsRef = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const tabs = tabsRef.current;
    const on = tabs?.querySelector<HTMLElement>('[aria-selected="true"]');
    if (tabs && on && (on.offsetLeft < tabs.scrollLeft || on.offsetLeft + on.offsetWidth > tabs.scrollLeft + tabs.clientWidth)) tabs.scrollLeft = on.offsetLeft - 12;
  }, [f.view]);
  const q = useQuery({ queryKey: ["runs", "all"], queryFn: ({ signal }) => runsApi.list({ limit: 200 }, signal), refetchInterval: 30_000 });
  const runs = q.data ?? [];
  const base = useMemo(() => applyFilters(runs, f, user?.user_id ?? null), [runs, f.q, f.severity, f.supplier, f.period, f.mine, f.status, user]); // eslint-disable-line
  const counts = useMemo(() => new Map(VIEWS.map((v) => [v.key, base.filter((r) => inView(r, v.key)).length])), [base]);
  const rows = useMemo(() => {
    const list = base.filter((r) => inView(r, f.view));
    return f.view === "finished" || f.view === "failed" ? list.sort((a, b) => b.updated_at.localeCompare(a.updated_at))
      : f.view === "all" ? list.sort(queueOrder) : list.sort(urgencyOrder);
  }, [base, f.view]);
  const suppliers = useMemo(() => suppliersOf(runs), [runs]);
  const extraFilters = f.severity !== "all" || f.supplier !== "all" || f.period !== "all" || !!f.status;
  const anyFilter = extraFilters || !!f.q || f.mine;
  const clear = () => setParams(writeFilters({ view: f.view, q: "", severity: "all", supplier: "all", period: "all", mine: false, status: "" }, defaultView), { replace: true });
  const view = VIEWS.find((v) => v.key === f.view)!;
  const canSubmit = !!user && can(user.role, "cases:submit");

  const columns: Column<RunSummary>[] = [
    { key: "case", header: "Case", sortValue: (r) => r.case_id ?? "", render: (r) => (
      <div className={s.cell}><span className={s.caseId}>{r.case_id ?? "Rejected report"}</span>
        <span className={s.sub}>{r.disruption_type ? humanize(r.disruption_type) : "Report could not be read"}</span></div>) },
    { key: "supplier", header: "Affected supplier", sortValue: (r) => supplierName(r), render: (r) => r.affected_supplier_id
      ? <div className={s.cell}><span>{supplierName(r)}</span><span className={s.sub}>{r.affected_supplier_id}</span></div> : <span className={s.muted}>—</span> },
    { key: "due", header: TERMS.requiredDate, sortValue: (r) => r.required_by_date ?? "9999", render: (r) => <Due r={r} /> },
    { key: "status", header: "Status", sortValue: (r) => STATUS_META[r.status].order, render: (r) => (
      <div className={s.cell}><Badge tone={STATUS_META[r.status].tone} dot>{STATUS_META[r.status].label}</Badge>
        {nextStepText(r) && <span className={s.sub}>{nextStepText(r)}</span>}</div>) },
    { key: "severity", header: "Severity", secondary: true, sortValue: (r) => severityMeta(r.severity)?.order ?? 9,
      render: (r) => { const m = severityMeta(r.severity); return m ? <Badge tone={m.tone}>{m.label}</Badge> : <span className={s.muted}>—</span>; } },
    { key: "updated", header: "Last update", align: "right", secondary: true, sortValue: (r) => r.updated_at,
      render: (r) => <span className={s.muted} title={new Date(r.updated_at).toLocaleString()}>{formatRelative(r.updated_at)}</span> },
  ];

  return (
    <div className={s.page}>
      <PageHeader eyebrow="Operations" title="Disruption cases"
                  info="Every reported disruption and where it stands. Use the views and filters to find a case; open one for its plans, documents, progress and decisions."
                  actions={canSubmit ? <Link to="/cases/new" className={s.primaryLink}><PlusSquare size={15} aria-hidden="true" /> Report a disruption</Link> : undefined} />

      <div className={s.register}>
        <div ref={tabsRef} className={s.views} role="tablist" aria-label="Case views">
          {VIEWS.map((v) => (
            <button key={v.key} type="button" role="tab" aria-selected={f.view === v.key} className={cx(s.viewTab, f.view === v.key && s.viewOn)}
                    onClick={() => set({ view: v.key })}>
              {v.label}<span className={s.viewCount}>{q.isSuccess ? counts.get(v.key) : "…"}</span>
            </button>
          ))}
        </div>

        <div className={s.toolbar}>
          <label className={s.search}>
            <Search size={15} aria-hidden="true" />
            <input type="search" placeholder="Search case, supplier, item or type" value={f.q} onChange={(e) => set({ q: e.target.value })} aria-label="Search cases" />
          </label>
          {narrow && (
            <Button size="sm" variant="secondary" icon={<SlidersHorizontal size={14} />} aria-expanded={showFilters} onClick={() => setShowFilters((v) => !v)}>
              Filters{extraFilters ? " (on)" : ""}</Button>
          )}
          {(!narrow || showFilters) && (
            <div className={s.filters}>
              <select aria-label="Severity" value={f.severity} onChange={(e) => set({ severity: e.target.value as RegisterFilters["severity"] })}>
                <option value="all">Any severity</option>
                {(Object.keys(SEVERITY_META) as Severity[]).map((sv) => <option key={sv} value={sv}>{SEVERITY_META[sv].label}</option>)}
              </select>
              <select aria-label="Affected supplier" value={f.supplier} onChange={(e) => set({ supplier: e.target.value })}>
                <option value="all">Any supplier</option>
                {suppliers.map((sp) => <option key={sp.id} value={sp.id}>{sp.name.replace(/\s*\(synthetic\)/i, "")}</option>)}
              </select>
              <select aria-label="Reported" value={f.period} onChange={(e) => set({ period: e.target.value as Period })}>
                <option value="all">Reported any time</option><option value="7d">Reported in the last 7 days</option><option value="30d">Reported in the last 30 days</option>
              </select>
              {canSubmit && (
                <label className={s.toggle}><input type="checkbox" checked={f.mine} onChange={(e) => set({ mine: e.target.checked })} /> {TERMS.submittedByYou}</label>
              )}
            </div>
          )}
        </div>

        {(f.status || anyFilter) && (
          <div className={s.activeFilters}>
            {f.status && <span className={s.chip}>Status: {STATUS_META[f.status].label}<button type="button" aria-label="Remove status filter" onClick={() => set({ status: "" })}><X size={12} /></button></span>}
            <span className={s.resultCount}>{rows.length} {rows.length === 1 ? "case" : "cases"} shown</span>
            {anyFilter && <button type="button" className={s.clear} onClick={clear}>Clear filters</button>}
          </div>
        )}

        <div className={s.body}>
          {q.isLoading && <div className={s.loading}>{[0, 1, 2, 3].map((i) => <Skeleton key={i} height={44} />)}</div>}
          {q.isError && <ErrorState error={q.error} title="Cases could not be loaded" onRetry={() => void q.refetch()} />}
          {q.isSuccess && rows.length === 0 && (
            anyFilter ? <EmptyState icon={<SlidersHorizontal size={20} />} title="No case matches these filters" action={<Button size="sm" onClick={clear}>Clear filters</Button>} />
              : <EmptyState icon={<Inbox size={20} />} title={view.empty}>{f.view !== "all" && runs.length > 0 ? <button type="button" className={s.clear} onClick={() => set({ view: "all" })}>Show all cases</button> : null}</EmptyState>
          )}
          {q.isSuccess && rows.length > 0 && (narrow ? <CaseCards rows={rows} /> : (
            <DataTable key={f.view} columns={columns} rows={rows} rowKey={(r) => r.run_id} pageSize={12} caption={`${view.label}: disruption cases`}
                       onRowClick={(r) => navigate(`/cases/${r.run_id}`)} rowLabel={(r) => `Open ${r.case_id ?? "run"}`} />
          ))}
        </div>
      </div>
    </div>
  );
}

function CaseCards({ rows }: { rows: RunSummary[] }) {
  const [limit, setLimit] = useState(12);
  return (
    <>
      <ul className={s.cards} aria-label="Disruption cases">
        {rows.slice(0, limit).map((r) => {
          const sev = severityMeta(r.severity);
          return (
            <li key={r.run_id}>
              <Link to={`/cases/${r.run_id}`} className={s.card}>
                <span className={s.cardTop}><span className={s.caseId}>{r.case_id ?? "Rejected report"}</span>
                  <Badge tone={STATUS_META[r.status].tone} dot>{STATUS_META[r.status].label}</Badge></span>
                <span className={s.sub}>{supplierName(r)}{sev ? ` · ${sev.label} severity` : ""}</span>
                {nextStepText(r) && <span className={s.cardNext}>{nextStepText(r)}</span>}
                <span className={s.cardFoot}>
                  {r.required_by_date && <span className={s.cardDue}><CalendarClock size={13} aria-hidden="true" /><Due r={r} /></span>}
                  <ArrowRight size={14} className={s.cardArrow} aria-hidden="true" />
                </span>
              </Link>
            </li>
          );
        })}
      </ul>
      {rows.length > limit && <div className={s.more}><Button size="sm" variant="secondary" onClick={() => setLimit((l) => l + 12)}>Show {Math.min(12, rows.length - limit)} more</Button></div>}
    </>
  );
}
