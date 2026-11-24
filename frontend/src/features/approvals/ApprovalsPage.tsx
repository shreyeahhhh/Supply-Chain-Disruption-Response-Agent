/**
 * Decisions (Supply-Chain Managers): every case waiting for a manager in one list, most urgent first, with a
 * filter for plan approvals and further reviews. Data: GET /runs plus GET /runs/{id} for the reason of each case.
 */
import { useState } from "react";
import { useQueries, useQuery } from "@tanstack/react-query";
import { ClipboardCheck } from "lucide-react";
import { runsApi } from "@/api/endpoints";
import type { RunDetail } from "@/api/types";
import { PageHeader } from "@/components/layout/PageHeader";
import { EmptyState, ErrorState, Panel, Skeleton } from "@/components/ui";
import { cx } from "@/lib/cx";
import { decisionQueue } from "@/features/overview/derive";
import { DecisionQueue } from "./DecisionQueue";
import s from "./approvals.module.css";

type Filter = "all" | "awaiting_approval" | "manual_review";

export function ApprovalsPage() {
  const [filter, setFilter] = useState<Filter>("all");
  const q = useQuery({ queryKey: ["runs", "all"], queryFn: ({ signal }) => runsApi.list({ limit: 200 }, signal), refetchInterval: 30_000 });
  const queue = decisionQueue(q.data ?? []);
  const detailQueries = useQueries({ queries: queue.map((r) => ({
    queryKey: ["run", r.run_id, r.updated_at], queryFn: ({ signal }: { signal: AbortSignal }) => runsApi.get(r.run_id, signal), staleTime: 60_000,
  })) });
  const details = new Map<string, RunDetail>();
  detailQueries.forEach((dq) => { if (dq.data) details.set(dq.data.run_id, dq.data); });
  const counts = { all: queue.length, awaiting_approval: queue.filter((r) => r.status === "awaiting_approval").length,
    manual_review: queue.filter((r) => r.status === "manual_review").length };
  const shown = filter === "all" ? queue : queue.filter((r) => r.status === filter);
  const chips: Array<[Filter, string]> = [["all", "All decisions"], ["awaiting_approval", "Approve a plan"], ["manual_review", "Further review"]];

  return (
    <>
      <PageHeader eyebrow="Operations" title="Decisions"
                  description="Most urgent first: earliest required delivery date, then severity." />
      <div className={s.chips} role="group" aria-label="Decision type">
        {chips.map(([k, label]) => (
          <button key={k} type="button" className={cx(s.chip, filter === k && s.chipOn)} aria-pressed={filter === k} onClick={() => setFilter(k)}>
            {label} <span className={s.chipCount}>{q.isSuccess ? counts[k] : "…"}</span>
          </button>
        ))}
      </div>
      <Panel flush>
        {q.isLoading && <div className={s.loading}>{[0, 1, 2].map((i) => <Skeleton key={i} height={56} />)}</div>}
        {q.isError && <ErrorState error={q.error} title="Decisions could not be loaded" onRetry={() => void q.refetch()} />}
        {q.isSuccess && shown.length === 0 && (
          <EmptyState icon={<ClipboardCheck size={20} />} title={queue.length === 0 ? "No decisions are waiting for you" : "No decisions of this type"}>
            {queue.length === 0 ? "New cases appear here when plans are ready for approval or a case needs further review." : null}
          </EmptyState>
        )}
        {shown.length > 0 && <DecisionQueue runs={shown} details={details} loadingDetails={detailQueries.some((d) => d.isLoading)} label="Decisions waiting" />}
      </Panel>
    </>
  );
}
