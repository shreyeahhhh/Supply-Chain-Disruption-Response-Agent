/** Final report: requested only when the backend says it is available (completed after manager approval). */
import { Check, FileCheck2, X } from "lucide-react";
import { Badge, EmptyState, ErrorState, KeyValue, Panel, Skeleton } from "@/components/ui";
import { formatCents, formatDate, formatDateTime, formatRisk, humanize, personName } from "@/lib/format";
import { CitationChip } from "@/features/evidence/CitationChip";
import { CHECK_LABELS } from "./labels";
import { checkValue } from "./ScenariosTab";
import type { CaseData } from "./useCase";
import s from "./workspace.module.css";

interface Citation { chunk_id: string; doc_id: string; doc_name?: string; version: number; page: number; section_id: string; score?: number; query_id?: string }
interface ReportAction { action_idx: number; supplier_id: string; quantity: number; logistics_option_id: string; delivery_date: string | null;
  line_purchase_cost_cents: number | null; required_tags: string[]; citations: Citation[] }

export function ReportTab({ data }: { data: CaseData }) {
  const d = data.detail.data!;
  if (!d.report_available) {
    return <Panel><EmptyState icon={<FileCheck2 size={20} />} title="No report yet">
      A final report is produced only after a Supply-Chain Manager approves a feasible scenario.</EmptyState></Panel>;
  }
  const q = data.report;
  if (q.isLoading) return <Panel><Skeleton height={240} /></Panel>;
  if (q.isError || !q.data) return <Panel><ErrorState error={q.error} title="The report could not be loaded" onRetry={() => void q.refetch()} /></Panel>;
  const r = q.data.report as Record<string, unknown>;
  const sc = r.selected_scenario as Record<string, unknown>;
  const decision = r.decision as Record<string, string>;
  const checks = r.checks as Array<{ check: string; passed: boolean; observed: string; threshold: string; violation: string | null }>;
  const caseInfo = r.case as Record<string, unknown>;
  const asOf = String(caseInfo.signal_date);
  const actions = sc.actions as ReportAction[];
  return (
    <div className={s.report}>
      <Panel title={`Final report · ${String(caseInfo.case_id)}`} description={`Issued ${formatDateTime(q.data.created_at)} after manager approval`}
             actions={<Badge tone="success" dot>Approved plan</Badge>}>
        <div className={s.reportGrid}>
          <KeyValue items={[
            ["Selected scenario", String(sc.title)],
            ["Total cost", formatCents(Number(sc.total_cost_cents))],
            ["Purchase · logistics", `${formatCents(Number(sc.purchase_cost_cents))} · ${formatCents(Number(sc.logistics_cost_cents))}`],
            ["Latest delivery", `${formatDate(String(sc.latest_delivery_date))} (${String(sc.lead_time_days)} days)`],
            ["Risk score", formatRisk(sc.risk_score as number)],
            ["On-hand stock used", `${Number(sc.use_on_hand_units).toLocaleString()} units`],
          ]} />
          <KeyValue items={[
            ["Decision", humanize(decision.decision)],
            ["Approver", `${personName(decision.approver_name ?? decision.approver_id ?? "")} (${decision.approver_id ?? ""})`],
            ["Decided", formatDateTime(decision.decided_at)],
            ["Rationale", decision.rationale],
            ["Case", `${String(caseInfo.case_id)} · ${humanize(String(caseInfo.disruption_type))}`],
            ["Required by", `${formatDate(String(caseInfo.required_by_date))} · ${Number(caseInfo.required_demand_units).toLocaleString()} units`],
          ]} />
        </div>
      </Panel>
      <Panel title="Planned actions and supporting evidence" flush>
        <div className={s.tableScroll}>
          <table className={s.simpleTable}>
            <thead><tr><th>#</th><th>Supplier</th><th className={s.num}>Quantity</th><th>Logistics</th><th>Delivery</th><th className={s.num}>Purchase cost</th><th>Evidence</th></tr></thead>
            <tbody>
              {actions.map((a) => (
                <tr key={a.action_idx}>
                  <td>{a.action_idx + 1}</td>
                  <td className={s.strong}>{a.supplier_id}</td>
                  <td className={s.num}>{a.quantity.toLocaleString()}</td>
                  <td>{a.logistics_option_id}</td>
                  <td>{formatDate(a.delivery_date)}</td>
                  <td className={s.num}>{formatCents(a.line_purchase_cost_cents)}</td>
                  <td><div className={s.chips}>{a.citations.map((c) => (
                    <CitationChip key={c.chunk_id} chunkId={c.chunk_id} info={{ asOf, score: c.score, queryId: c.query_id, usedFor: `action ${a.action_idx + 1}` }} />))}</div></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Panel>
      <Panel title="Validation results">
        <ul className={s.checkList}>
          {checks.map((c) => (
            <li key={c.check} className={c.passed ? s.pass : s.fail}>
              {c.passed ? <Check size={14} /> : <X size={14} />}
              <span className={s.strong}>{CHECK_LABELS[c.check]?.title ?? c.check}</span>
              <span className={s.sub}>{checkValue(c.check, c.observed)} · limit {checkValue(c.check, c.threshold)}</span>
            </li>
          ))}
        </ul>
      </Panel>
    </div>
  );
}
