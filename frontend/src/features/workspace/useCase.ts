import { useQuery } from "@tanstack/react-query";
import { identityApi, runsApi } from "@/api/endpoints";

/** Everything the case workspace shows, from existing endpoints. Keys are shared so a decision refreshes all. */
export function useCase(runId: string) {
  const detail = useQuery({ queryKey: ["case", runId], queryFn: ({ signal }) => runsApi.get(runId, signal) });
  const history = useQuery({ queryKey: ["case", runId, "history"], queryFn: ({ signal }) => runsApi.history(runId, signal),
    enabled: detail.isSuccess });
  const report = useQuery({ queryKey: ["case", runId, "report"], queryFn: ({ signal }) => runsApi.report(runId, signal),
    enabled: detail.data?.report_available === true });
  const identities = useQuery({ queryKey: ["identities"], queryFn: ({ signal }) => identityApi.identities(signal),
    retry: false, staleTime: 300_000 });
  const names = new Map((identities.data?.identities ?? []).map((i) => [i.user_id, i.display_name]));
  return { detail, history, report, identities, names };
}

export type CaseData = ReturnType<typeof useCase>;
