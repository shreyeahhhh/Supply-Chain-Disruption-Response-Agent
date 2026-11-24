/**
 * Scenario comparison explorer. Every figure, check, evidence result, feasibility status and rank shown here is
 * the backend's (T6 validation and comparison). The frontend only lays them side by side.
 */
import { useMemo, useState } from "react";
import { Check, Info, X } from "lucide-react";
import type { Proposal, RunDetail, ScenarioView } from "@/api/types";
import { Badge, EmptyState, Panel } from "@/components/ui";
import { cx } from "@/lib/cx";
import { formatCents, formatDate, formatRisk } from "@/lib/format";
import { CitationChip } from "@/features/evidence/CitationChip";
import { CHECK_LABELS, CHECK_ORDER, shortName } from "./labels";
import { EVIDENCE_SUPPORT, TERMS } from "@/lib/vocabulary";
import { deliveryMargin, explainEvidenceCheck, explainViolation, supplierName } from "./explain";
import s from "./workspace.module.css";

interface RankEntry { scenario_id: string; rank: number; score: number }
interface Rationale { scenario_id: string; text: string }

export function ScenariosTab({ detail: d }: { detail: RunDetail }) {
  const scenarios = d.scenarios;
  const [selected, setSelected] = useState<Set<string>>(() => new Set(scenarios.map((x) => x.scenario_id)));
  const [feasibleOnly, setFeasibleOnly] = useState(false);
  const ranking = useMemo(() => new Map(((d.comparison?.ranking ?? []) as RankEntry[]).map((r) => [r.scenario_id, r])), [d.comparison]);
  const rationale = useMemo(() => new Map(((d.comparison?.rationale ?? []) as Rationale[]).map((r) => [r.scenario_id, r.text])), [d.comparison]);
  const asOf = (d.case?.signal_date as string | undefined) ?? undefined;
  if (scenarios.length === 0) {
    return <Panel><EmptyState title="No response plans yet">Plans appear after NEXUS drafts them and checks them against company rules.</EmptyState></Panel>;
  }
  const shown = scenarios.filter((x) => selected.has(x.scenario_id) && (!feasibleOnly || x.validation_status === "feasible"));
  const counter = d.counters;
  const toggle = (id: string) => setSelected((prev) => {
    const next = new Set(prev);
    if (next.has(id)) { if (next.size > 1) next.delete(id); } else next.add(id);
    return next;
  });
  const label = (sc: ScenarioView, i: number) => (sc.proposal as unknown as Proposal).title || `Plan ${i + 1}`;
  const ctxOf = (sc: ScenarioView) => ({ supplierContext: d.supplier_context, proposal: sc.proposal as unknown as Proposal });
  const eligible = (sc: ScenarioView) => sc.validation_status === "feasible";
  const route = (id: string) => { const o = d.supplier_context?.logistics_options?.[id]; return o ? `${shortName(o.route)} (${o.mode})` : id; };

  return (
    <div className={s.stack}>
      <Panel title="Compare response plans"
             description="Figures, check results, document support and the comparison rank all come from NEXUS validation. The comparison rank is for information only; a Supply-Chain Manager may approve any plan that is eligible."
             actions={<span className={s.sub} title="Plan-drafting round and attempt">Drafting round {counter.budget_seq}, attempt {counter.attempt_in_budget}</span>}>
        <div className={s.pickers}>
          {scenarios.map((sc, i) => (
            <label key={sc.scenario_id} className={cx(s.picker, selected.has(sc.scenario_id) && s.pickerOn)}>
              <input type="checkbox" checked={selected.has(sc.scenario_id)} onChange={() => toggle(sc.scenario_id)} />
              <span>{label(sc, i)}</span>
              <Badge tone={eligible(sc) ? "success" : "danger"}>{eligible(sc) ? "Eligible" : TERMS.notEligible}</Badge>
            </label>
          ))}
          <label className={s.toggleLabel}><input type="checkbox" checked={feasibleOnly} onChange={(e) => setFeasibleOnly(e.target.checked)} /> Eligible plans only</label>
        </div>
      </Panel>

      {shown.length === 0 ? <Panel><EmptyState title="No scenario matches the selection" /></Panel> : (
        <div className={s.matrixWrap}>
          <table className={s.matrix} style={{ minWidth: 200 + shown.length * 260 }}>
            <thead>
              <tr>
                <th className={s.rowHead}>Scenario</th>
                {shown.map((sc) => {
                  const i = scenarios.indexOf(sc);
                  const rank = ranking.get(sc.scenario_id);
                  return (
                    <th key={sc.scenario_id} className={cx(s.colHead, sc.validation_status === "feasible" ? s.colOk : s.colBad)}>
                      <div className={s.colTitle}>{label(sc, i)}</div>
                      <div className={s.colBadges}>
                        <Badge tone={eligible(sc) ? "success" : "danger"} dot>{eligible(sc) ? TERMS.eligible : TERMS.notEligible}</Badge>
                        {rank && <Badge tone="outline" title={`Information only; the comparison never selects a plan (score ${rank.score.toFixed(2)})`}>{TERMS.rankShort} {rank.rank}</Badge>}
                        {d.selected_scenario_id === sc.scenario_id && <Badge tone="info">Approved</Badge>}
                      </div>
                    </th>
                  );
                })}
              </tr>
            </thead>
            <tbody>
              <Row label="Total cost">{shown.map((sc) => <td key={sc.scenario_id} className={s.big}>{formatCents(sc.total_cost_cents)}</td>)}</Row>
              <Row label="Purchase · logistics">{shown.map((sc) => <td key={sc.scenario_id}>{formatCents(sc.purchase_cost_cents)} · {formatCents(sc.logistics_cost_cents)}</td>)}</Row>
              <Row label="Latest delivery">{shown.map((sc) => { const m = deliveryMargin(sc.latest_delivery_date, d.required_by_date); return <td key={sc.scenario_id}>{formatDate(sc.latest_delivery_date ?? null)}{m && <span className={s.sub}> · {m}</span>}</td>; })}</Row>
              <Row label={TERMS.leadTime}>{shown.map((sc) => <td key={sc.scenario_id}>{sc.lead_time_days != null ? `${sc.lead_time_days} days` : "—"}</td>)}</Row>
              <Row label="Risk score">{shown.map((sc) => <td key={sc.scenario_id}>{formatRisk(sc.risk_score)} <span className={s.sub}>(1 low – 5 high)</span></td>)}</Row>
              <Row label="Orders">{shown.map((sc) => {
                const p = sc.proposal as unknown as Proposal;
                return (
                  <td key={sc.scenario_id}>
                    <ul className={s.actionList}>
                      {p.use_on_hand_units > 0 && <li>{p.use_on_hand_units.toLocaleString()} units from on-hand stock</li>}
                      {p.actions.map((a, k) => (
                        <li key={k}>{a.quantity.toLocaleString()} units from <span className={s.strong}>{supplierName(a.supplier_id, ctxOf(sc))}</span> by {route(a.logistics_option_id)}</li>
                      ))}
                    </ul>
                  </td>
                );
              })}</Row>
              {CHECK_ORDER.map((check) => (
                <Row key={check} label={CHECK_LABELS[check]!.title} hint={CHECK_LABELS[check]!.text}>
                  {shown.map((sc) => {
                    const c = sc.checks.find((x) => x.check === check);
                    if (!c) return <td key={sc.scenario_id}>—</td>;
                    return (
                      <td key={sc.scenario_id} className={c.passed ? s.pass : s.fail}>
                        <span className={s.checkHead}>{c.passed ? <Check size={14} /> : <X size={14} />}{c.passed ? "Passed" : "Not passed"}</span>
                        {c.passed ? <span className={s.sub}>{checkValue(check, c.observed)} · limit {checkValue(check, c.threshold)}</span>
                          : c.violations.map((v) => <span key={v} className={s.violation}>{explainViolation(v, ctxOf(sc))}</span>)}
                      </td>
                    );
                  })}
                </Row>
              ))}
              <Row label={EVIDENCE_SUPPORT.title} hint={`${EVIDENCE_SUPPORT.text} Checked separately from the four company checks.`}>
                {shown.map((sc) => {
                  const failed = sc.evidence_checks.filter((e) => !e.passed);
                  return (
                    <td key={sc.scenario_id} className={sc.evidence_supported ? s.pass : s.fail}>
                      <span className={s.checkHead}>{sc.evidence_supported ? <Check size={14} /> : <X size={14} />}{sc.evidence_supported ? "Backed" : "Not backed"}</span>
                      <span className={s.sub}>{sc.evidence_checks.filter((e) => e.passed).length} of {sc.evidence_checks.length} claims backed</span>
                      {failed.map((e, k) => <span key={k} className={s.violation}>{explainEvidenceCheck(e)}</span>)}
                    </td>
                  );
                })}
              </Row>
              <Row label="Documents cited">{shown.map((sc, idx) => {
                const p = sc.proposal as unknown as Proposal;
                const refs: Array<[string, string]> = [
                  ...p.on_hand_evidence_refs.map((r) => [r, "on-hand stock use"] as [string, string]),
                  ...p.actions.flatMap((a, k) => a.evidence_refs.map((r) => [r, `action ${k + 1}`] as [string, string])),
                ];
                const unique = [...new Map(refs.map(([r, w]) => [r, w])).entries()];
                return (
                  <td key={sc.scenario_id}><div className={s.chips}>
                    {unique.map(([r, w]) => <CitationChip key={r} chunkId={r} info={{ asOf, usedFor: `${label(sc, scenarios.indexOf(sc) ?? idx)} · ${w}` }} />)}
                  </div></td>
                );
              })}</Row>
              <Row label="Assumptions">{shown.map((sc) => <td key={sc.scenario_id}><Claims items={(sc.proposal as unknown as Proposal).assumptions} asOf={asOf} /></td>)}</Row>
              <Row label="Trade-offs">{shown.map((sc) => <td key={sc.scenario_id}><Claims items={(sc.proposal as unknown as Proposal).trade_offs} asOf={asOf} /></td>)}</Row>
              <Row label="Comparison notes" hint="Written by the comparison from the figures and checks; information only">
                {shown.map((sc) => <td key={sc.scenario_id} className={s.small}>{rationale.get(sc.scenario_id) ?? <span className={s.sub}>Not compared (only eligible plans are compared)</span>}</td>)}
              </Row>
              <Row label="Risk notes" hint="Written by the plan-drafting model; information only and never used for checks, comparison or routing">
                {shown.map((sc) => <td key={sc.scenario_id} className={s.small}>{(sc.proposal as unknown as Proposal).risk_narrative || <span className={s.sub}>—</span>}</td>)}
              </Row>
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

/** Display formatting only: the spend check reports integer cents. */
export function checkValue(check: string, value: string): string {
  if (check === "spend_limit" && /^\d+$/.test(value)) return formatCents(Number(value));
  if (check === "lead_time" && /^\d{4}-\d{2}-\d{2}$/.test(value)) return formatDate(value);
  if (check === "stock" && /^\d+$/.test(value)) return `${Number(value).toLocaleString()} units`;
  if (check === "supplier_allowlist") return value.replace(/,/g, ", ").replace(/:/g, ": ");
  return value;
}

function Row({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <tr>
      <th scope="row" className={s.rowHead}>
        {label}{hint && <span className={s.hintIcon} title={hint}><Info size={12} aria-label={hint} /></span>}
      </th>
      {children}
    </tr>
  );
}

function Claims({ items, asOf }: { items: Array<{ text: string; evidence_refs: string[] }>; asOf?: string }) {
  if (!items.length) return <span className={s.sub}>None stated</span>;
  return (
    <ul className={s.claims}>
      {items.map((c, i) => (
        <li key={i}>
          <span>{c.text}</span>
          {c.evidence_refs.length
            ? <span className={s.chips}>{c.evidence_refs.map((r) => <CitationChip key={r} chunkId={r} info={{ asOf }} />)}</span>
            : <span className={s.unevidenced}>Not Evidenced: model assumption</span>}
        </li>
      ))}
    </ul>
  );
}
