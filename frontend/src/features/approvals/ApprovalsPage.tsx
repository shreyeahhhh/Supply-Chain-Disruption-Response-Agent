/** Approvals & Reviews (Supply-Chain Managers): runs awaiting a decision and runs in manual review, from GET /runs. */
import { useQueries, useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { ArrowRight, ClipboardCheck, Inbox } from "lucide-react";
import { runsApi } from "@/api/endpoints";
import type { RunSummary } from "@/api/types";
import { PageHeader } from "@/components/layout/PageHeader";
import { Badge, EmptyState, ErrorState, Panel, Skeleton } from "@/components/ui";
import { formatDate, formatRelative } from "@/lib/format";
import { REVIEW_REASON_LABELS, severityMeta } from "@/lib/status";
import s from "./approvals.module.css";

export function ApprovalsPage() {
  const approvals = useQuery({ queryKey: ["runs", { status: "awaiting_approval" }], queryFn: ({ signal }) => runsApi.list({ status: "awaiting_approval", limit: 200 }, signal) });
  const reviews = useQuery({ queryKey: ["runs", { status: "manual_review" }], queryFn: ({ signal }) => runsApi.list({ status: "manual_review", limit: 200 }, signal) });
  const all = [...(approvals.data ?? []), ...(reviews.data ?? [])];
  const details = useQueries({ queries: all.map((r) => ({
    queryKey: ["case", r.run_id], queryFn: ({ signal }: { signal: AbortSignal }) => runsApi.get(r.run_id, signal), staleTime: 30_000,
  })) });
  const detailOf = (id: string) => details.find((q) => q.data?.run_id === id)?.data;

  return (
    <>
      <PageHeader eyebrow="Operations" title="Approvals & Reviews"
                  description="Cases waiting for a Supply-Chain Manager: feasible scenarios to approve, and cases routed to manual review." />
      <div className={s.grid}>
        <Queue title="Awaiting approval" description="At least two distinct feasible scenarios, validated and ranked by the backend"
               query={approvals} icon={<ClipboardCheck size={20} />} emptyText="No scenarios are waiting for approval."
               meta={(r) => { const d = detailOf(r.run_id); return d ? `${d.feasible_scenario_ids.length} feasible scenarios` : null; }}
               cta="Review and decide" />
        <Queue title="Manual review" description="Cases the workflow could not complete on its own"
               query={reviews} icon={<Inbox size={20} />} emptyText="No cases are in manual review."
               meta={(r) => { const code = detailOf(r.run_id)?.pending_action?.reason_code; return code ? (REVIEW_REASON_LABELS[code] ?? code) : null; }}
               cta="Resolve review" />
      </div>
    </>
  );
}

function Queue({ title, description, query, icon, emptyText, meta, cta }: {
  title: string; description: string; icon: React.ReactNode; emptyText: string; cta: string;
  query: { data?: RunSummary[]; isLoading: boolean; isError: boolean; error: unknown; refetch: () => unknown };
  meta: (r: RunSummary) => string | null;
}) {
  const rows = query.data ?? [];
  return (
    <Panel flush title={title} description={description} actions={query.data ? <Badge tone="outline">{rows.length}</Badge> : undefined}>
      {query.isLoading && <div className={s.loading}>{[0, 1].map((i) => <Skeleton key={i} height={56} />)}</div>}
      {query.isError && <ErrorState error={query.error} onRetry={() => void query.refetch()} />}
      {query.data && rows.length === 0 && <EmptyState icon={icon} title={emptyText} />}
      {rows.length > 0 && (
        <ul className={s.list}>
          {rows.map((r) => {
            const sev = severityMeta(r.severity);
            const m = meta(r);
            return (
              <li key={r.run_id}>
                <Link to={`/cases/${r.run_id}?tab=decision`} className={s.row}>
                  <div className={s.main}>
                    <div className={s.top}><span className={s.case}>{r.case_id}</span>{sev && <Badge tone={sev.tone}>{sev.label}</Badge>}</div>
                    <div className={s.sub}>{(r.affected_supplier_name ?? "").replace(/\s*\(synthetic\)/i, "")} · required by {formatDate(r.required_by_date)}
                      {m ? ` · ${m}` : ""}</div>
                  </div>
                  <span className={s.when}>{formatRelative(r.updated_at)}</span>
                  <span className={s.cta}>{cta} <ArrowRight size={14} aria-hidden="true" /></span>
                </Link>
              </li>
            );
          })}
        </ul>
      )}
    </Panel>
  );
}
