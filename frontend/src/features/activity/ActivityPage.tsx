/**
 * Activity History: an audit timeline built from each case's recorded history (GET /runs/{id}/history), grouped by
 * day and, within a day, by case. There is no /activity endpoint by design; events are only those the backend
 * recorded, with their timestamps and responsible users. Generation and routing metadata is hidden by default.
 */
import { useMemo, useState, type ReactNode } from "react";
import { useQueries, useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { Activity, AlertTriangle, ClipboardCheck, FilePlus2, GitBranch, ListChecks, RotateCcw, Search, Workflow, XCircle } from "lucide-react";
import { identityApi, runsApi } from "@/api/endpoints";
import type { RunHistory, RunSummary } from "@/api/types";
import { ROLE_LABELS } from "@/auth/permissions";
import { PageHeader } from "@/components/layout/PageHeader";
import { Badge, Button, EmptyState, ErrorState, Skeleton } from "@/components/ui";
import { cx } from "@/lib/cx";
import { personName } from "@/lib/format";
import { STATUS_META } from "@/lib/vocabulary";
import { ACTIVITY_CATEGORIES, mergeActivity, withinPeriod, type ActivityCategory, type ActivityItem, type Period } from "@/features/overview/derive";
import s from "./activity.module.css";

/** Histories are loaded for the most recently updated cases only; the page says so. */
export const ACTIVITY_CASE_LIMIT = 40;
const PAGE = 80;

export const CATEGORY_ICONS: Record<ActivityCategory, ReactNode> = {
  submission: <FilePlus2 size={14} />, transition: <Workflow size={14} />, generation: <GitBranch size={14} />, validation: <ListChecks size={14} />,
  decision: <ClipboardCheck size={14} />, review: <AlertTriangle size={14} />, error: <XCircle size={14} />,
};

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

/** Within one day: one group per case, ordered by the case's latest event (items keep newest-first order). */
export function groupByCase(items: ActivityItem[]): Array<{ runId: string; caseId: string | null; items: ActivityItem[] }> {
  const map = new Map<string, { runId: string; caseId: string | null; items: ActivityItem[] }>();
  for (const i of items) {
    const g = map.get(i.runId) ?? { runId: i.runId, caseId: i.caseId, items: [] };
    g.items.push(i);
    map.set(i.runId, g);
  }
  return [...map.values()];
}

export function ActivityPage() {
  const [filters, setFilters] = useState<ActivityFilters>(NO_ACTIVITY_FILTERS);
  const [technical, setTechnical] = useState(false);
  const [limit, setLimit] = useState(PAGE);
  const runsQuery = useQuery({ queryKey: ["runs", "all"], queryFn: ({ signal }) => runsApi.list({ limit: 200 }, signal), refetchInterval: 30_000 });
  const identities = useQuery({ queryKey: ["identities"], queryFn: ({ signal }) => identityApi.identities(signal), retry: false, staleTime: 300_000 });
  const runs = runsQuery.data ?? [];
  const recent = useMemo(() => [...runs].sort((a, b) => b.updated_at.localeCompare(a.updated_at)).slice(0, ACTIVITY_CASE_LIMIT), [runs]);
  const runById = useMemo(() => new Map<string, RunSummary>(runs.map((r) => [r.run_id, r])), [runs]);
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
  const everything = useMemo(() => mergeActivity(histories, Number.MAX_SAFE_INTEGER, { detailed: true }), [historyKey]); // eslint-disable-line
  const all = useMemo(() => (technical ? everything : everything.filter((i) => !i.technical)), [everything, technical]);
  const hiddenTechnical = everything.length - all.length;
  const rows = useMemo(() => filterActivity(all, filters, names), [all, filters, names]);
  const actors = useMemo(() => [...new Set(all.map((i) => i.actorId).filter((a): a is string => !!a))].sort(), [all]);
  const cases = useMemo(() => recent.map((r) => ({ id: r.run_id, label: r.case_id ?? `Rejected report · ${r.run_id.slice(0, 8)}` })), [recent]);
  const set = (patch: Partial<ActivityFilters>) => { setLimit(PAGE); setFilters((f) => ({ ...f, ...patch })); };
  const filtered = JSON.stringify(filters) !== JSON.stringify(NO_ACTIVITY_FILTERS);
  const days = groupByDay(rows.slice(0, limit));
  const counts = useMemo(() => {
    const m = new Map<string, number>();
    for (const i of all) m.set(i.category, (m.get(i.category) ?? 0) + 1);
    return m;
  }, [all]);

  return (
    <>
      <PageHeader eyebrow="Governance" title="Activity History"
                  actions={(
                    <label className={s.techToggle}>
                      <input type="checkbox" role="switch" checked={technical} onChange={(e) => setTechnical(e.target.checked)} />
                      <span className={s.switch} aria-hidden="true" />
                      Technical details{!technical && hiddenTechnical > 0 ? <span className={s.hiddenCount}> ({hiddenTechnical} hidden)</span> : null}
                    </label>
                  )} />

      <div className={s.chips} role="group" aria-label="Event types">
        <button type="button" className={cx(s.chip, filters.category === "all" && s.chipOn)} aria-pressed={filters.category === "all"}
                onClick={() => set({ category: "all" })}>All <span className={s.chipCount}>{all.length}</span></button>
        {(Object.keys(ACTIVITY_CATEGORIES) as ActivityCategory[]).filter((c) => (counts.get(c) ?? 0) > 0 || filters.category === c).map((c) => (
          <button key={c} type="button" className={cx(s.chip, s[`chip-${c}`], filters.category === c && s.chipOn)} aria-pressed={filters.category === c}
                  onClick={() => set({ category: filters.category === c ? "all" : c })}>
            <span className={s.chipIcon} aria-hidden="true">{CATEGORY_ICONS[c]}</span>{ACTIVITY_CATEGORIES[c]} <span className={s.chipCount}>{counts.get(c) ?? 0}</span>
          </button>
        ))}
      </div>

      <div className={s.filters}>
        <label className={s.search}>
          <Search size={15} aria-hidden="true" />
          <input type="search" placeholder="Search case, event, user or reason" value={filters.search}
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
        {filtered && <button type="button" className={s.reset} onClick={() => set(NO_ACTIVITY_FILTERS)}><RotateCcw size={13} aria-hidden="true" /> Reset</button>}
        <span className={s.count}>{runsQuery.isSuccess ? `${rows.length} events · ${recent.length} cases` : ""}</span>
      </div>

      {runsQuery.isLoading || (loadingHistories && all.length === 0) ? (
        <div className={s.loading}>{[0, 1, 2, 3].map((i) => <Skeleton key={i} height={56} />)}</div>
      ) : runsQuery.isError ? (
        <ErrorState error={runsQuery.error} title="Activity could not be loaded" onRetry={() => void runsQuery.refetch()} />
      ) : all.length === 0 ? (
        <EmptyState icon={<Activity size={20} />} title="No activity recorded yet" />
      ) : rows.length === 0 ? (
        <EmptyState title="No event matches these filters" action={<Button size="sm" onClick={() => set(NO_ACTIVITY_FILTERS)}>Reset filters</Button>} />
      ) : (
        <div className={s.timeline}>
          {days.map((d) => (
            <section key={d.day} className={s.day} aria-label={d.label}>
              <h2 className={s.dayHead}><span>{d.label}</span><span className={s.dayCount}>{d.items.length} events</span></h2>
              {groupByCase(d.items).map((g) => {
                const run = runById.get(g.runId);
                const st = run ? STATUS_META[run.status] : null;
                return (
                  <section key={g.runId} className={s.caseGroup} aria-label={`${g.caseId ?? "Rejected report"}, ${d.label}`}>
                    <header className={s.caseHead}>
                      <Link to={`/cases/${g.runId}`} className={s.caseLink}>{g.caseId ?? `Rejected report ${g.runId.slice(0, 8)}`}</Link>
                      {st && <Badge tone={st.tone} dot>{st.label}</Badge>}
                      <span className={s.caseCount}>{g.items.length} {g.items.length === 1 ? "event" : "events"}</span>
                    </header>
                    <ol className={s.events}>
                      {g.items.map((i) => <Event key={i.id} item={i} names={names} roles={roles} technical={technical} />)}
                    </ol>
                  </section>
                );
              })}
            </section>
          ))}
          {rows.length > limit && (
            <div className={s.more}><Button variant="secondary" size="sm" onClick={() => setLimit((l) => l + PAGE)}>
              Show {Math.min(PAGE, rows.length - limit)} more of {rows.length - limit}</Button></div>
          )}
        </div>
      )}
      <p className={s.footnote}>
        From the recorded history of the {Math.min(ACTIVITY_CASE_LIMIT, runs.length)} most recently updated cases
        {runs.length > ACTIVITY_CASE_LIMIT ? ` (of ${runs.length})` : ""}.{failed > 0 ? ` ${failed} case histories could not be loaded.` : ""}
      </p>
    </>
  );
}

function Event({ item, names, roles, technical }: { item: ActivityItem; names: Map<string, string>; roles: Map<string, string>; technical: boolean }) {
  const actor = item.actorId ? personName(names.get(item.actorId) ?? item.actorId) : null;
  const role = item.actorId ? roles.get(item.actorId) : undefined;
  const time = new Date(item.at);
  return (
    <li className={cx(s.event, item.technical && s.eventTech)}>
      <time className={s.time} dateTime={item.at} title={time.toLocaleString()}>{time.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" })}</time>
      <span className={cx(s.icon, s[`tone-${item.tone}`])} title={ACTIVITY_CATEGORIES[item.category]}>
        {CATEGORY_ICONS[item.category]}<span className="sr-only">{ACTIVITY_CATEGORIES[item.category]}</span>
      </span>
      <div className={s.body}>
        <span className={s.title}>{item.title}</span>
        {item.detail && <span className={item.kind === "decision" || item.kind === "consultation" ? s.quote : s.detail}>{item.detail}</span>}
        {actor && <span className={s.actor}>{actor}{role ? ` · ${ROLE_LABELS[role as keyof typeof ROLE_LABELS] ?? role}` : ""}{technical && <span className="nx-mono"> {item.actorId}</span>}</span>}
      </div>
    </li>
  );
}
