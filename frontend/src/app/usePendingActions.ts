import { useQuery } from "@tanstack/react-query";
import { runsApi } from "@/api/endpoints";
import { useIdentity } from "@/auth/IdentityProvider";
import { can } from "@/auth/permissions";

/** Runs awaiting a manager decision or under manual review, counted from GET /runs (real backend data). */
export function usePendingActions() {
  const { user } = useIdentity();
  const enabled = can(user?.role, "decisions:make");
  const approvals = useQuery({
    queryKey: ["runs", { status: "awaiting_approval" }],
    queryFn: ({ signal }) => runsApi.list({ status: "awaiting_approval", limit: 200 }, signal),
    enabled,
    refetchInterval: 30_000,
  });
  const reviews = useQuery({
    queryKey: ["runs", { status: "manual_review" }],
    queryFn: ({ signal }) => runsApi.list({ status: "manual_review", limit: 200 }, signal),
    enabled,
    refetchInterval: 30_000,
  });
  const ready = enabled && approvals.isSuccess && reviews.isSuccess;
  return {
    enabled,
    ready,
    approvals: approvals.data?.length ?? 0,
    reviews: reviews.data?.length ?? 0,
    total: ready ? (approvals.data?.length ?? 0) + (reviews.data?.length ?? 0) : 0,
  };
}
