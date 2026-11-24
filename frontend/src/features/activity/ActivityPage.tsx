/**
 * Activity History: an audit-style timeline derived from each case's recorded history (GET /runs/{id}/history).
 * There is no /activity endpoint by design; events are only those the backend recorded (node events, generation
 * attempts, review cases, decisions, consultations, errors) with their timestamps and responsible users.
 */
import { useMemo, useState } from "react";
import { useQueries, useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Activity, RotateCcw, Search } from "lucide-react";
import { identityApi, runsApi } from "@/api/endpoints";
import type { RunHistory } from "@/api/types";
import { ROLE_LABELS } from "@/auth/permissions";
import { PageHeader } from "@/components/layout/PageHeader";
import { Badge, Button, EmptyState, ErrorState, Panel, Skeleton } from "@/components/ui";
import { cx } from "@/lib/cx";
import { formatRelative, personName } from "@/lib/format";
import { ACTIVITY_CATEGORIES, mergeActivity, withinPeriod, type ActivityCategory, type ActivityItem, type Period } from "@/features/overview/derive";
import o from "@/features/overview/overview.module.css";
import s from "./activity.module.css";

/** Histories are loaded for the most recently updated cases only; the page says so. */
export const ACTIVITY_CASE_LIMIT = 40;
const PAGE = 60;

export interface ActivityFilters { category: "all" | ActivityCategory; caseId: string; actor: string; period: Period; search: string }
export const NO_ACTIVITY_FILTERS: ActivityFilters = { category: "all", caseId: "all", actor: "all", period: "all", search: "" };

export function filterActivity(items: ActivityItem[], f: ActivityFilters, names: Map<string, string>, now?: Date): ActivityItem[] {
  const q = f.search.trim().toLowerCase();
  return items.filter((i) => (f.category === "all" || i.category === f.category)
    && (f.caseId === "all" || i.runId === f.caseId)
    && (f.actor === "all" || i.actorId === f.actor)
    && withinPeriod(i.at, f.period, now)
    && (!q || `${i.caseId ?? ""} ${i.title} ${i.detail ?? ""} ${i.actorId ? names.get(i.actorId) ?? i.actorId : ""}`.toLowerCase().includes(q)));
}

/** Groups (already sorted, newest first) items by local calendar day. */
export function groupByDay(items: ActivityItem[]): Array<{ day: string; label: string; items: ActivityItem[] }> {
  const groups: Array<{ day: string; label: string; items: ActivityItem[] }> = [];
  for (const i of items) {
    const d = new Date(i.at);
    const day = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
    let g = groups[groups.length - 1];
    if (!g || g.day !== day) {
      g = { day, label: d.toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long", year: "numeric" }), items: [] };
      groups.push(g);
    }
    g.items.push(i);
  }
  return groups;
}

export function ActivityPage() {
  const [filters, setFilters] = useState<ActivityFilters>(NO_ACTIVITY_FILTERS);
  const [limit, setLimit] = useState(PAGE);
  const runsQuery = useQuery({ queryKey: ["runs", "all"], queryFn: ({ signal }) => runsApi.list({ limit: 200 }, signal), refetchInterval: 30_000 });
  const identities = useQuery({ queryKey: ["identities"], queryFn: ({ signal }) => identityApi.identities(signal), retry: false, staleTime: 300_000 });
  const runs = runsQuery.data ?? [];
  const recent = useMemo(() => [...runs].sort((a, b) => b.updated_at.localeCompare(a.updated_at)).slice(0, ACTIVITY_CASE_LIMIT), [runs]);
  const historyQueries = useQueries({
    queries: recent.map((r) => ({
      queryKey: ["history", r.run_id, r.updated_at], // shared with the Overview feed
      queryFn: ({ signal }: { signal: AbortSignal }) => runsApi.history(r.run_id, signal),
      staleTime: 60_000,
    })),
  });
  const histories: RunHistory[] = historyQueries.flatMap((q) => (q.data ? [q.data] : []));
  const failed = historyQueries.filter((q) => q.isError).length;
  const loadingHistories = historyQueries.some((q) => q.isLoading);
  const names = useMemo(() => new Map((identities.data?.identities ?? []).map((i) => [i.user_id, i.display_name])), [identities.data]);
  const roles = useMemo(() => new Map((identities.data?.identities ?? []).map((i) => [i.user_id, i.role])), [identities.data]);
  // recompute only when the set of loaded histories changes (useQueries returns a new array every render)
  const historyKey = histories.map((h) => `${h.run.run_id}@${h.run.updated_at}`).join("|");
  const all = useMemo(() => mergeActivity(histories, Number.MAX_SAFE_INTEGER, { detailed: true }), [historyKey]); // eslint-disable-line
  const rows = useMemo(() => filterActivity(all, filters, names), [all, filters, names]);
  const actors = useMemo(() => [...new Set(all.map((i) => i.actorId).filter((a): a is string => !!a))].sort(), [all]);
  const cases = useMemo(() => recent.map((r) => ({ id: r.run_id, label: r.case_id ?? `Rejected signal · ${r.run_id.slice(0, 8)}` })), [recent]);
  const set = (patch: Partial<ActivityFilters>) => { setLimit(PAGE); setFilters((f) => ({ ...f, ...patch })); };
  const filtered = JSON.stringify(filters) !== JSON.stringify(NO_ACTIVITY_FILTERS);
  const groups = groupByDay(rows.slice(0, limit));
  const counts = useMemo(() => {
    const m = new Map<string, number>();
    for (const i of all) m.set(i.category, (m.get(i.category) ?? 0) + 1);
    return m;
  }, [all]);

  return (
    <>
      <PageHeader eyebrow="Governance" title="Activity History"
                  description="Submissions, workflow transitions, scenario generation, validation results, manager decisions and manual reviews, with timestamps and responsible users." />
      <div className={s.chips} role="group" aria-label="Event types">
        <button type="button" className={cx(s.chip, filters.category === "all" && s.chipOn)} aria-pressed={filters.category === "all"}
                onClick={() => set({ category: "all" })}>All events <span className={s.chipCount}>{all.length}</span></button>
        {(Object.keys(ACTIVITY_CATEGORIES) as ActivityCategory[]).map((c) => (
          <button key={c} type="button" className={cx(s.chip, filters.category === c && s.chipOn)} aria-pressed={filters.category === c}
                  onClick={() => set({ category: filters.category === c ? "all" : c })}>
            {ACTIVITY_CATEGORIES[c]} <span className={s.chipCount}>{counts.get(c) ?? 0}</span>
          </button>
        ))}
      </div>
      <Panel flush>
        <div className={o.filters}>
          <label className={o.search}>
            <Search size={15} aria-hidden="true" />
            <input type="search" placeholder="Search case, event, user or rationale" value={filters.search}
                   onChange={(e) => set({ search: e.target.value })} aria-label="Search activity" />
          </label>
          <select aria-label="Case" value={filters.caseId} onChange={(e) => set({ caseId: e.target.value })}>
            <option value="all">All cases</option>
            {cases.map((c) => <option key={c.id} value={c.id}>{c.label}</option>)}
          </select>
          <select aria-label="Responsible user" value={filters.actor} onChange={(e) => set({ actor: e.target.value })}>
            <option value="all">Any user</option>
            {actors.map((a) => <option key={a} value={a}>{personName(names.get(a) ?? a)}</option>)}
          </select>
          <select aria-label="Period" value={filters.period} onChange={(e) => set({ period: e.target.value as Period })}>
            <option value="all">Any time</option><option value="7d">Last 7 days</option><option value="30d">Last 30 days</option>
          </select>
          {filtered && <button type="button" className={o.clear} onClick={() => set(NO_ACTIVITY_FILTERS)}><RotateCcw size={13} aria-hidden="true" /> Reset</button>}
          <span className={s.count}>{runsQuery.isSuccess ? `${rows.length} events · ${recent.length} cases` : ""}</span>
        </div>

        {runsQuery.isLoading || (loadingHistories && all.length === 0) ? (
          <div className={s.loading}>{[0, 1, 2, 3, 4].map((i) => <Skeleton key={i} height={40} />)}</div>
        ) : runsQuery.isError ? (
          <ErrorState error={runsQuery.error} title="Activity could not be loaded" onRetry={() => void runsQuery.refetch()} />
        ) : all.length === 0 ? (
          <EmptyState icon={<Activity size={20} />} title="No activity recorded yet">Submitted disruptions and their workflow events appear here.</EmptyState>
        ) : rows.length === 0 ? (
          <EmptyState title="No event matches these filters" action={<Button size="sm" onClick={() => set(NO_ACTIVITY_FILTERS)}>Reset filters</Button>} />
        ) : (
          <div className={s.timeline}>
            {groups.map((g) => (
              <section key={g.day} aria-label={g.label}>
                <h2 className={s.day}>{g.label}</h2>
                <ol className={s.list}>
                  {g.items.map((i) => <Event key={i.id} item={i} names={names} roles={roles} />)}
                </ol>
              </section>
            ))}
            {rows.length > limit && (
              <div className={s.more}><Button variant="secondary" size="sm" onClick={() => setLimit((l) => l + PAGE)}>
                Show {Math.min(PAGE, rows.length - limit)} more of {rows.length - limit}</Button></div>
            )}
          </div>
        )}
        <p className={s.footnote}>
          Derived from the recorded history of the {Math.min(ACTIVITY_CASE_LIMIT, runs.length)} most recently updated cases
          {runs.length > ACTIVITY_CASE_LIMIT ? ` (of ${runs.length})` : ""}.{failed > 0 ? ` ${failed} case histories could not be loaded.` : ""}
        </p>
      </Panel>
    </>
  );
}

function Event({ item, names, roles }: { item: ActivityItem; names: Map<string, string>; roles: Map<string, string> }) {
  const actor = item.actorId ? personName(names.get(item.actorId) ?? item.actorId) : null;
  const role = item.actorId ? roles.get(item.actorId) : undefined;
  const time = new Date(item.at);
  return (
    <li className={s.event}>
      <time className={s.time} dateTime={item.at} title={time.toLocaleString()}>
        {time.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })}
        <span className={s.ago}>{formatRelative(item.at)}</span>
      </time>
      <span className={cx(s.dot, s[`dot-${item.tone}`])} aria-hidden="true" />
      <div className={s.body}>
        <div className={s.top}>
          <Link to={`/cases/${item.runId}`} className={s.case}>{item.caseId ?? `Run ${item.runId.slice(0, 8)}`}</Link>
          <span className={s.title}>{item.title}</span>
          <Badge tone="outline">{ACTIVITY_CATEGORIES[item.category]}</Badge>
        </div>
        {item.detail && <div className={s.detail}>{item.detail}</div>}
        {actor && <div className={s.actor}>{actor}{role ? ` · ${ROLE_LABELS[role as keyof typeof ROLE_LABELS] ?? role}` : ""} <span className="nx-mono">{item.actorId}</span></div>}
      </div>
    </li>
  );
}
