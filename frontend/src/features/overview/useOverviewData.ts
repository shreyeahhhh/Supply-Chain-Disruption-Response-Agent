/**
 * Data for the Overview, from existing endpoints only:
 * - GET /runs (with the A4 case fields) for the queue, counts and breakdowns;
 * - GET /runs/{id} for the runs a role dashboard shows (pending action, review reason, eligible count, report status);
 * - GET /runs/{id}/history for the most recent runs (activity feed; no /activity endpoint, per refinement 3);
 * - GET /knowledge/sources for knowledge health; GET /ready for administrators.
 */
import { useQueries, useQuery } from "@tanstack/react-query";
import { identityApi, knowledgeApi, runsApi, systemApi } from "@/api/endpoints";
import type { RunDetail, RunHistory, RunSummary } from "@/api/types";
import type { Me } from "@/api/types";
import { can } from "@/auth/permissions";

export const HISTORY_LIMIT = 20;
export const DETAIL_LIMIT = 12;

export function useOverviewData(user: Me) {
  const runsQuery = useQuery({
    queryKey: ["runs", "all"],
    queryFn: ({ signal }) => runsApi.list({ limit: 200 }, signal),
    refetchInterval: 30_000,
  });
  const runs: RunSummary[] = runsQuery.data ?? [];

  const sourcesQuery = useQuery({ queryKey: ["knowledge", "sources"], queryFn: ({ signal }) => knowledgeApi.sources({}, signal) });
  const readyQuery = useQuery({
    queryKey: ["ready"], queryFn: ({ signal }) => systemApi.ready(signal), enabled: can(user.role, "system:read"),
  });
  const identitiesQuery = useQuery({
    queryKey: ["identities"], queryFn: ({ signal }) => identityApi.identities(signal), retry: false, staleTime: 300_000,
  });

  // Details (pending action, review reason, eligible-plan count, report_available) only for the runs a role's
  // dashboard shows: decisions waiting, the Business User's own submissions, and approved plans (report status).
  const attention = runs.filter((r) => r.status === "awaiting_approval" || r.status === "manual_review").slice(0, DETAIL_LIMIT);
  const mine = user.role === "business_user" ? runs.filter((r) => r.submitted_by === user.user_id).slice(0, DETAIL_LIMIT) : [];
  const approved = user.role === "compliance_reviewer" ? runs.filter((r) => r.status === "completed").slice(0, DETAIL_LIMIT) : [];
  const detailRuns = [...new Map([...attention, ...mine, ...approved].map((r) => [r.run_id, r])).values()];
  const detailQueries = useQueries({
    queries: detailRuns.map((r) => ({
      queryKey: ["run", r.run_id, r.updated_at],
      queryFn: ({ signal }: { signal: AbortSignal }) => runsApi.get(r.run_id, signal),
      staleTime: 60_000,
    })),
  });
  const details = new Map<string, RunDetail>();
  detailQueries.forEach((q) => { if (q.data) details.set(q.data.run_id, q.data); });

  const recent = [...runs].sort((a, b) => b.updated_at.localeCompare(a.updated_at)).slice(0, HISTORY_LIMIT);
  const historyQueries = useQueries({
    queries: recent.map((r) => ({
      queryKey: ["history", r.run_id, r.updated_at],
      queryFn: ({ signal }: { signal: AbortSignal }) => runsApi.history(r.run_id, signal),
      staleTime: 60_000,
    })),
  });
  const histories: RunHistory[] = historyQueries.flatMap((q) => (q.data ? [q.data] : []));

  const names = new Map<string, string>((identitiesQuery.data?.identities ?? []).map((i) => [i.user_id, i.display_name]));

  return {
    runsQuery,
    runs,
    sourcesQuery,
    readyQuery,
    details,
    detailsLoading: detailQueries.some((q) => q.isLoading),
    histories,
    historiesLoading: historyQueries.some((q) => q.isLoading),
    historyCapped: runs.length > HISTORY_LIMIT,
    names,
  };
}

export type OverviewData = ReturnType<typeof useOverviewData>;
