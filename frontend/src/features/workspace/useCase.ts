import { useQuery } from "@tanstack/react-query";
import { identityApi, runsApi } from "@/api/endpoints";

/** Everything the case workspace shows, from existing endpoints. Keys are shared so a decision refreshes all. */
export function useCase(runId: string) {
  // While the backend reports the run as in progress, re-read it so the page shows the current step.
  const detail = useQuery({ queryKey: ["case", runId], queryFn: ({ signal }) => runsApi.get(runId, signal),
    refetchInterval: (q) => (q.state.data?.status === "in_progress" ? 5_000 : false) });
  // Keyed on the run's last update, so the history is re-read whenever the run changes (and shared prefix
  // ["case", runId] still invalidates it after a decision).
  const history = useQuery({ queryKey: ["case", runId, "history", detail.data?.updated_at ?? ""],
    queryFn: ({ signal }) => runsApi.history(runId, signal), enabled: detail.isSuccess, placeholderData: (prev) => prev });
  const report = useQuery({ queryKey: ["case", runId, "report"], queryFn: ({ signal }) => runsApi.report(runId, signal),
    enabled: detail.data?.report_available === true });
  const identities = useQuery({ queryKey: ["identities"], queryFn: ({ signal }) => identityApi.identities(signal),
    retry: false, staleTime: 300_000 });
  const names = new Map((identities.data?.identities ?? []).map((i) => [i.user_id, i.display_name]));
  return { detail, history, report, identities, names };
}

export type CaseData = ReturnType<typeof useCase>;
