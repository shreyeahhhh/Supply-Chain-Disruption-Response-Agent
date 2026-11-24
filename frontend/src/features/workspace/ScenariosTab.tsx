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
import { CHECK_LABELS, CHECK_ORDER, claimLabel } from "./labels";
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
    return <Panel><EmptyState title="No scenarios for the current attempt">Scenarios appear after Scenario Generation and Constraint Validation.</EmptyState></Panel>;
  }
  const shown = scenarios.filter((x) => selected.has(x.scenario_id) && (!feasibleOnly || x.validation_status === "feasible"));
  const counter = d.counters;
  const toggle = (id: string) => setSelected((prev) => {
    const next = new Set(prev);
    if (next.has(id)) { if (next.size > 1) next.delete(id); } else next.add(id);
    return next;
  });
  const label = (sc: ScenarioView, i: number) => (sc.proposal as unknown as Proposal).title || `Scenario ${i + 1}`;

  return (
    <div className={s.stack}>
      <Panel title="Compare scenarios"
             description={`Budget ${counter.budget_seq}, attempt ${counter.attempt_in_budget} · feasibility, figures and ranking are computed by the backend; the manager may approve any feasible scenario`}>
        <div className={s.pickers}>
          {scenarios.map((sc, i) => (
            <label key={sc.scenario_id} className={cx(s.picker, selected.has(sc.scenario_id) && s.pickerOn)}>
              <input type="checkbox" checked={selected.has(sc.scenario_id)} onChange={() => toggle(sc.scenario_id)} />
              <span>{label(sc, i)}</span>
              <Badge tone={sc.validation_status === "feasible" ? "success" : "danger"}>{sc.validation_status === "feasible" ? "Feasible" : "Infeasible"}</Badge>
            </label>
          ))}
          <label className={s.toggleLabel}><input type="checkbox" checked={feasibleOnly} onChange={(e) => setFeasibleOnly(e.target.checked)} /> Feasible only</label>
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
                        <Badge tone={sc.validation_status === "feasible" ? "success" : "danger"} dot>{sc.validation_status === "feasible" ? "Feasible" : "Infeasible"}</Badge>
                        {rank && <Badge tone="accent" title="Deterministic ranking (advisory); it never selects a plan">Rank {rank.rank} · score {rank.score.toFixed(2)}</Badge>}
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
              <Row label="Latest delivery">{shown.map((sc) => <td key={sc.scenario_id}>{formatDate(sc.latest_delivery_date ?? null)}{sc.lead_time_days != null ? ` · ${sc.lead_time_days} days` : ""}</td>)}</Row>
              <Row label="Risk score">{shown.map((sc) => <td key={sc.scenario_id}>{formatRisk(sc.risk_score)} <span className={s.sub}>(1 low – 5 high)</span></td>)}</Row>
              <Row label="Actions">{shown.map((sc) => {
                const p = sc.proposal as unknown as Proposal;
                return (
                  <td key={sc.scenario_id}>
                    <ul className={s.actionList}>
                      {p.use_on_hand_units > 0 && <li><span className={s.strong}>On hand</span> {p.use_on_hand_units.toLocaleString()} units</li>}
                      {p.actions.map((a, k) => (
                        <li key={k}><span className={s.strong}>{a.supplier_id}</span> {a.quantity.toLocaleString()} units via {a.logistics_option_id}</li>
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
                        <span className={s.checkHead}>{c.passed ? <Check size={14} /> : <X size={14} />}{c.passed ? "Passed" : "Failed"}</span>
                        <span className={s.sub}>{checkValue(check, c.observed)} · limit {checkValue(check, c.threshold)}</span>
                        {c.violations.map((v) => <span key={v} className={s.violation}>{v}</span>)}
                      </td>
                    );
                  })}
                </Row>
              ))}
              <Row label="Evidence support" hint="Each material action must cite an approved passage carrying the required tag">
                {shown.map((sc) => {
                  const failed = sc.evidence_checks.filter((e) => !e.passed);
                  return (
                    <td key={sc.scenario_id} className={sc.evidence_supported ? s.pass : s.fail}>
                      <span className={s.checkHead}>{sc.evidence_supported ? <Check size={14} /> : <X size={14} />}{sc.evidence_supported ? "Supported" : "Not supported"}</span>
                      {failed.map((e, k) => <span key={k} className={s.violation}>{claimLabel(e.claim_ref)}: {e.failure_reason}</span>)}
                    </td>
                  );
                })}
              </Row>
              <Row label="Citations">{shown.map((sc, idx) => {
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
              <Row label="Comparison rationale" hint="Generated by the deterministic comparison from figures and checks">
                {shown.map((sc) => <td key={sc.scenario_id} className={s.small}>{rationale.get(sc.scenario_id) ?? <span className={s.sub}>Not ranked (only feasible scenarios are compared)</span>}</td>)}
              </Row>
              <Row label="Model narrative" hint="Written by the language model; display only, never used for checks, ranking or routing">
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
