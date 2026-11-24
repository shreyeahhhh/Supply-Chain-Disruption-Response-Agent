/**
 * Final report: requested only when the backend says it is available (completed after manager approval) and
 * rendered from GET /runs/{id}/report exactly as stored (the Reporting node's deterministic, evidence-linked
 * payload). Formatting only: no figure, check or decision is recomputed here.
 */
import { Check, FileCheck2, Printer, X } from "lucide-react";
import { Badge, Button, EmptyState, ErrorState, KeyValue, Panel, Skeleton, TechnicalDetails } from "@/components/ui";
import { EVIDENCE_SUPPORT, TERMS } from "@/lib/vocabulary";
import { formatCents, formatDate, formatDateTime, formatRisk, humanize, personName } from "@/lib/format";
import { severityMeta } from "@/lib/status";
import { CitationChip, citationLabel } from "@/features/evidence/CitationChip";
import { useEvidence } from "@/features/evidence/EvidenceProvider";
import { CHECK_LABELS, CHECK_ORDER, claimLabel } from "./labels";
import { checkValue } from "./ScenariosTab";
import type { CaseData } from "./useCase";
import s from "./workspace.module.css";

export interface ReportCitation { chunk_id: string; doc_id?: string; doc_name?: string; version?: number; page?: number; section_id?: string;
  doc_type?: string; score?: number; query_id?: string; evidence_status?: string; missing?: boolean }
interface ReportAction { action_idx: number; supplier_id: string; item_id?: string; quantity: number; logistics_option_id: string;
  delivery_date: string | null; line_purchase_cost_cents: number | null; required_tags: string[]; citations: ReportCitation[] }
type Claim = string | { text: string; evidence_refs?: string[] };

/** Unique cited passages across the plan (on-hand use and every action), first use first. */
export function supportingEvidence(sc: Record<string, unknown>): Array<ReportCitation & { usedFor: string[] }> {
  const out = new Map<string, ReportCitation & { usedFor: string[] }>();
  const add = (c: ReportCitation, use: string) => {
    const e = out.get(c.chunk_id) ?? { ...c, usedFor: [] };
    if (!e.usedFor.includes(use)) e.usedFor.push(use);
    out.set(c.chunk_id, e);
  };
  for (const c of (sc.on_hand_citations as ReportCitation[] | undefined) ?? []) add(c, "on-hand stock use");
  for (const a of (sc.actions as ReportAction[] | undefined) ?? []) for (const c of a.citations) add(c, `action ${a.action_idx + 1}`);
  return [...out.values()];
}

export function ReportTab({ data }: { data: CaseData }) {
  const d = data.detail.data!;
  if (!d.report_available) {
    return <Panel><EmptyState icon={<FileCheck2 size={20} />} title="No report yet">
      A final report is produced only after a Supply-Chain Manager approves a feasible scenario.</EmptyState></Panel>;
  }
  const q = data.report;
  if (q.isLoading) return <Panel><Skeleton height={240} /></Panel>;
  if (q.isError || !q.data) return <Panel><ErrorState error={q.error} title="The report could not be loaded" onRetry={() => void q.refetch()} /></Panel>;
  return <ReportDocument report={q.data.report} issuedAt={q.data.created_at} />;
}

export function ReportDocument({ report: r, issuedAt }: { report: Record<string, unknown>; issuedAt: string }) {
  const { open } = useEvidence();
  const sc = (r.selected_scenario as Record<string, unknown>) ?? {};
  const decision = (r.decision as Record<string, string | number>) ?? {};
  const checks = (r.checks as Array<{ check: string; passed: boolean; observed: string; threshold: string; violation: string | null }>) ?? [];
  const evidenceChecks = (r.evidence_checks as Array<{ claim_ref: string; required_tag: string; passed: boolean; supporting_chunk_ids: string[] }>) ?? [];
  const c = (r.case as Record<string, unknown>) ?? {};
  const asOf = String(c.signal_date);
  const actions = (sc.actions as ReportAction[]) ?? [];
  const evidence = supportingEvidence(sc);
  const comparison = (r.comparison as { ranking?: Array<{ scenario_id: string; rank: number; score: number }>; rationale?: Array<{ scenario_id: string; text: string }> } | null) ?? null;
  const retrieval = (r.retrieval as { retrieval_round?: number; per_query?: Record<string, string>; index_metadata?: Record<string, unknown> }) ?? {};
  const generation = (r.generation as Record<string, number>) ?? {};
  const model = (r.model_config as Record<string, unknown>) ?? {};
  const sev = severityMeta(String(c.severity ?? ""));
  const sortedChecks = [...checks].sort((a, b) => CHECK_ORDER.indexOf(a.check) - CHECK_ORDER.indexOf(b.check));
  const flags = (r.data_flags as unknown[]) ?? [];

  return (
    <article className={s.report} aria-label="Final report">
      <div className={s.reportCover}>
        <div>
          <div className={s.reportEyebrow}>NEXUS · Final disruption response report</div>
          <h2 className={s.reportTitle}>{String(c.case_id)} · {humanize(String(c.disruption_type ?? ""))}</h2>
          <div className={s.reportMeta}>Issued {formatDateTime(issuedAt)} after manager approval · run <span className="nx-mono">{String(r.run_id)}</span></div>
        </div>
        <div className={s.reportCoverActions}>
          <Badge tone="success" dot>Approved plan</Badge>
          <Button variant="secondary" size="sm" icon={<Printer size={14} />} onClick={() => window.print()} className="nx-no-print">Print or save as PDF</Button>
        </div>
      </div>

      <Panel title="1. Case details">
        <div className={s.reportGrid}>
          <KeyValue items={[
            ["Case", String(c.case_id)],
            ["Disruption", humanize(String(c.disruption_type ?? ""))],
            ["Severity", sev ? sev.label : String(c.severity ?? "—")],
            ["Affected supplier", `${String(c.affected_supplier_id)} (remaining capacity ${Number(c.affected_supplier_remaining_capacity ?? 0).toLocaleString()} units)`],
            ["Affected item", String(c.affected_item_id)],
          ]} />
          <KeyValue items={[
            ["Signal date", formatDate(String(c.signal_date))],
            ["Required by", formatDate(String(c.required_by_date))],
            ["Required demand", `${Number(c.required_demand_units).toLocaleString()} units`],
            ["Approved spend limit", formatCents(Number(c.approved_spend_limit_cents))],
            ["Data flags", flags.length ? `${flags.length} recorded` : "None"],
          ]} />
        </div>
        {typeof c.description === "string" && c.description && <p className={s.reportNote}>{c.description}</p>}
      </Panel>

      <Panel title="2. Approved response plan" description={String(sc.title ?? "")}>
        <div className={s.reportFigures}>
          <Figure label="Total cost" value={formatCents(Number(sc.total_cost_cents))}
                  sub={`${formatCents(Number(sc.purchase_cost_cents))} purchase · ${formatCents(Number(sc.logistics_cost_cents))} logistics`} />
          <Figure label="Latest delivery" value={formatDate(String(sc.latest_delivery_date))} sub={`${TERMS.leadTime}: ${String(sc.lead_time_days)} days`} />
          <Figure label="Risk score" value={formatRisk(sc.risk_score as number)} sub="1 low – 5 high" />
          <Figure label="On-hand stock used" value={`${Number(sc.use_on_hand_units).toLocaleString()} units`}
                  sub={`attempt ${String(sc.attempt_in_budget)} of budget ${String(sc.budget_seq)}`} />
        </div>
        <div className={s.tableScroll}>
          <table className={s.simpleTable}>
            <caption className={s.reportCaption}>Planned actions</caption>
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
                  <td><div className={s.chips}>{a.citations.map((ct) => (
                    <CitationChip key={ct.chunk_id} chunkId={ct.chunk_id} info={{ asOf, score: ct.score, queryId: ct.query_id, usedFor: `action ${a.action_idx + 1}` }} />))}</div></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className={s.reportGrid}>
          <ClaimList title="Assumptions" items={(sc.assumptions as Claim[]) ?? []} asOf={asOf} />
          <ClaimList title="Trade-offs" items={(sc.trade_offs as Claim[]) ?? []} asOf={asOf} />
        </div>
        {typeof sc.risk_narrative === "string" && sc.risk_narrative && (
          <p className={s.reportNote}><span className={s.strong}>Risk narrative</span> (written by the language model; display only): {sc.risk_narrative}</p>
        )}
      </Panel>

      <Panel title="3. Supporting documents" description={`Approved document passages the plan relies on; validity checked on the reporting date (${formatDate(asOf)})`} flush>
        <ol className={s.evidenceList}>
          {evidence.map((e, i) => (
            <li key={e.chunk_id}>
              <button type="button" className={s.evidenceRow}
                      onClick={() => open(e.chunk_id, { asOf, score: e.score, queryId: e.query_id, usedFor: e.usedFor.join(", ") })}>
                <span className={s.evidenceNo}>{i + 1}</span>
                <span className={s.evidenceMain}>
                  <span className={s.strong}>{e.missing ? e.chunk_id : e.doc_name}</span>
                  <span className={s.sub}>{e.missing ? "Passage not found in the run's retrieved evidence"
                    : `${e.doc_id} · version ${e.version} · section ${String(e.section_id).replace(/^s/, "")} · page ${e.page}`} · used for {e.usedFor.join(", ")}</span>
                </span>
                {typeof e.score === "number" && <span className={s.sub}>score {e.score.toFixed(3)}</span>}
                <span className={s.evidenceRef}>{citationLabel(e.chunk_id)}</span>
              </button>
            </li>
          ))}
        </ol>
      </Panel>

      <Panel title="4. Checks against company rules" description="The four checks recorded for the approved plan">
        <ul className={s.checkList}>
          {sortedChecks.map((ck) => (
            <li key={ck.check} className={ck.passed ? s.pass : s.fail}>
              {ck.passed ? <Check size={14} /> : <X size={14} />}
              <span className={s.strong}>{CHECK_LABELS[ck.check]?.title ?? ck.check}</span>
              <span className={s.sub}>{checkValue(ck.check, ck.observed)} · limit {checkValue(ck.check, ck.threshold)}</span>
            </li>
          ))}
        </ul>
        {evidenceChecks.length > 0 && (
          <div className={s.tableScroll}>
            <table className={s.simpleTable}>
              <caption className={s.reportCaption}>{EVIDENCE_SUPPORT.title} (checked separately for each material claim)</caption>
              <thead><tr><th>Claim</th><th>Required permission</th><th>Result</th><th>Supporting passages</th></tr></thead>
              <tbody>
                {evidenceChecks.map((e) => (
                  <tr key={`${e.claim_ref}:${e.required_tag}`}>
                    <td>{claimLabel(e.claim_ref)}</td>
                    <td className="nx-mono">{e.required_tag}</td>
                    <td>{e.passed ? <Badge tone="success">Backed</Badge> : <Badge tone="danger">Not backed</Badge>}</td>
                    <td><div className={s.chips}>{e.supporting_chunk_ids.map((id) => <CitationChip key={id} chunkId={id} info={{ asOf }} />)}</div></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>

      <Panel title="5. Manager decision">
        <div className={s.reportGrid}>
          <KeyValue items={[
            ["Decision", humanize(String(decision.decision))],
            ["Approver", `${personName(String(decision.approver_name ?? decision.approver_id ?? ""))} (${String(decision.approver_id ?? "")})`],
            ["Decided", formatDateTime(String(decision.decided_at))],
            ["Decision record", `#${String(decision.decision_seq)}`],
          ]} />
          <div>
            <div className={s.sub}>{TERMS.rationale}</div>
            <blockquote className={s.rationale}>{String(decision.rationale)}</blockquote>
          </div>
        </div>
      </Panel>

      {comparison?.ranking && comparison.ranking.length > 0 && (
        <Panel title="6. Other plans that passed every check" description="The comparison orders plans by cost, delivery and risk for information only; the manager may approve any plan that passes every check">
          <ul className={s.altList}>
            {[...comparison.ranking].sort((a, b) => a.rank - b.rank).map((rk) => (
              <li key={rk.scenario_id} className={rk.scenario_id === sc.scenario_id ? s.altSelected : undefined}>
                <Badge tone={rk.scenario_id === sc.scenario_id ? "success" : "outline"}>{TERMS.rankShort} {rk.rank}</Badge>
                <span>{comparison.rationale?.find((x) => x.scenario_id === rk.scenario_id)?.text ?? rk.scenario_id}</span>
                {rk.scenario_id === sc.scenario_id && <Badge tone="success">Approved</Badge>}
              </li>
            ))}
          </ul>
        </Panel>
      )}

      <Panel>
        <TechnicalDetails hint="how this report was produced">
        <div className={s.reportGrid}>
          <KeyValue items={[
            ["Retrieval round", String(retrieval.retrieval_round ?? "—")],
            ["Evidence per query", retrieval.per_query ? Object.entries(retrieval.per_query).map(([k, v]) => `${k}: ${humanize(v)}`).join(" · ") : "—"],
            ["Index build", <span key="ib" className="nx-mono">{String(retrieval.index_metadata?.index_build_id ?? model.index_build_id ?? "—")}</span>],
            ["Embedding model", <span key="em" className="nx-mono">{String(retrieval.index_metadata?.embedding_model ?? "—")}</span>],
          ]} />
          <KeyValue items={[
            ["Generation attempts", String(generation.total_generation_attempts ?? "—")],
            ["Manual-review retries used", String(generation.manual_review_retries_used ?? 0)],
            ["Language model", <span key="lm" className="nx-mono">{model.llm_model ? `${String(model.llm_model)}${model.llm_provider ? ` (${String(model.llm_provider)})` : ""}` : "—"}</span>],
          ]} />
        </div>
        </TechnicalDetails>
      </Panel>
    </article>
  );
}

function Figure({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return <div className={s.figure}><div className={s.sub}>{label}</div><div className={s.figureValue}>{value}</div>{sub && <div className={s.sub}>{sub}</div>}</div>;
}

function ClaimList({ title, items, asOf }: { title: string; items: Claim[]; asOf: string }) {
  return (
    <div>
      <div className={s.reportSubhead}>{title}</div>
      {items.length === 0 ? <span className={s.sub}>None stated</span> : (
        <ul className={s.claims}>
          {items.map((it, i) => {
            const text = typeof it === "string" ? it : it.text;
            const refs = typeof it === "string" ? [] : it.evidence_refs ?? [];
            return (
              <li key={i}><span>{text}</span>
                {refs.length ? <span className={s.chips}>{refs.map((ref) => <CitationChip key={ref} chunkId={ref} info={{ asOf }} />)}</span>
                  : <span className={s.unevidenced}>Not Evidenced: model assumption</span>}
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
