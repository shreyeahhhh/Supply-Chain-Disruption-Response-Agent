/**
 * Side-by-side view of one case's drafted plans for the manager overview: cost against the approved spend limit,
 * delivery against the required date, risk, and the four deterministic checks. Every figure, check result,
 * eligibility and comparison rank is the backend's; the order is the backend's comparison rank (information only),
 * and nothing is selected here. The decision itself happens on the case's decision screen.
 */
import { useState } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, Check, X } from "lucide-react";
import type { RunDetail, ScenarioView } from "@/api/types";
import { cx } from "@/lib/cx";
import { formatCents, formatDate, formatRisk } from "@/lib/format";
import { CHECK_LABELS, CHECK_ORDER, TERMS } from "@/lib/vocabulary";
import { planTitle } from "@/features/workspace/DecisionTab";
import { deliveryMargin } from "@/features/workspace/explain";
import s from "./dashboard.module.css";

function daysBetween(a: string, b: string) { return Math.round((Date.parse(`${b}T00:00:00Z`) - Date.parse(`${a}T00:00:00Z`)) / 86_400_000); }

export function PlanComparison({ detail }: { detail: RunDetail }) {
  const [showAll, setShowAll] = useState(false);
  const ranking = new Map(((detail.comparison?.ranking ?? []) as Array<{ scenario_id: string; rank: number }>).map((r) => [r.scenario_id, r.rank]));
  const eligibleIds = new Set(detail.pending_action?.feasible_scenario_ids ?? detail.feasible_scenario_ids);
  const limit = typeof detail.case?.approved_spend_limit_cents === "number" ? detail.case.approved_spend_limit_cents : null;
  const required = detail.required_by_date ?? null;
  const ordered = [...detail.scenarios].sort((a, b) => (ranking.get(a.scenario_id) ?? 99) - (ranking.get(b.scenario_id) ?? 99));
  const eligible = ordered.filter((x) => eligibleIds.has(x.scenario_id));
  const shown = showAll ? ordered : eligible;
  if (detail.scenarios.length === 0) return null;
  const maxCost = Math.max(limit ?? 0, ...detail.scenarios.map((x) => x.total_cost_cents ?? 0), 1);

  return (
    <div className={s.compare}>
      <div className={s.compareHead}>
        <div>
          <span className={s.compareCase}>{detail.case_id}</span>
          <span className={s.meta}> · {eligible.length} of {detail.scenarios.length} plans eligible{required ? ` · needed by ${formatDate(required)}` : ""}</span>
        </div>
        {detail.scenarios.length > eligible.length && (
          <div className={s.segment} role="group" aria-label="Plans shown">
            <button type="button" aria-pressed={!showAll} className={cx(!showAll && s.segOn)} onClick={() => setShowAll(false)}>Eligible</button>
            <button type="button" aria-pressed={showAll} className={cx(showAll && s.segOn)} onClick={() => setShowAll(true)}>All drafted</button>
          </div>
        )}
      </div>

      <ul className={s.planRows} aria-label={`Plans for ${detail.case_id}`}>
        {shown.map((sc) => <PlanRow key={sc.scenario_id} sc={sc} all={detail.scenarios} rank={ranking.get(sc.scenario_id)} eligible={eligibleIds.has(sc.scenario_id)}
                                    limit={limit} maxCost={maxCost} required={required} />)}
      </ul>

      <div className={s.compareFoot}>
        <span className={s.meta}>{TERMS.rankShort} is information only; NEXUS does not choose a plan.</span>
        <Link to={`/cases/${detail.run_id}?tab=decision`} className={s.compareCta}>Open decision <ArrowRight size={14} aria-hidden="true" /></Link>
      </div>
    </div>
  );
}

function PlanRow({ sc, all, rank, eligible, limit, maxCost, required }: {
  sc: ScenarioView; all: ScenarioView[]; rank?: number; eligible: boolean; limit: number | null; maxCost: number; required: string | null;
}) {
  const cost = sc.total_cost_cents ?? null;
  const over = cost !== null && limit !== null && cost > limit;
  const late = sc.latest_delivery_date && required ? daysBetween(required, sc.latest_delivery_date) > 0 : false; // arrives after the required date
  const checks = CHECK_ORDER.map((k) => ({ k, c: sc.checks.find((x) => x.check === k) }));
  return (
    <li className={cx(s.planRow, !eligible && s.planRowOff)}>
      <div className={s.planName}>
        <span className={s.strong}>{planTitle(sc, all)}</span>
        <span className={s.meta}>{eligible ? (rank ? `${TERMS.rankShort} ${rank}` : "Eligible") : "Not eligible"}</span>
      </div>
      <div className={s.planMetric} title="Total cost against the approved spend limit">
        <span className={s.metricLabel}>Cost</span>
        <span className={s.costTrack}>
          {cost !== null && <span className={cx(s.costBar, over && s.costOver)} style={{ width: `${(cost / maxCost) * 100}%` }} />}
          {limit !== null && <span className={s.limitMark} style={{ left: `${(limit / maxCost) * 100}%` }} aria-hidden="true" />}
        </span>
        <span className={cx(s.metricValue, over && s.bad)}>{formatCents(cost)}</span>
      </div>
      <div className={s.planMetric}>
        <span className={s.metricLabel}>Delivery</span>
        <span className={cx(s.metricValue, late && s.bad)}>{sc.latest_delivery_date ? formatDate(sc.latest_delivery_date) : "—"}</span>
        <span className={s.meta}>{deliveryMargin(sc.latest_delivery_date, required) ?? (sc.lead_time_days != null ? `${sc.lead_time_days} days` : "")}</span>
      </div>
      <div className={s.planMetric}>
        <span className={s.metricLabel}>Risk</span>
        <span className={s.riskDots} aria-label={`Risk ${formatRisk(sc.risk_score)} on a 1 to 5 scale`}>
          {[1, 2, 3, 4, 5].map((i) => <span key={i} className={cx(s.riskDot, sc.risk_score != null && i <= Math.round(sc.risk_score) && s.riskOn)} />)}
        </span>
        <span className={s.metricValue}>{formatRisk(sc.risk_score)}</span>
      </div>
      <ul className={s.checkPills} aria-label="Company checks">
        {checks.map(({ k, c }) => (
          <li key={k} className={cx(s.checkPill, c ? (c.passed ? s.pass : s.fail) : s.pending)} title={`${CHECK_LABELS[k]?.title ?? k}: ${c ? (c.passed ? "passed" : "failed") : "not run"}`}>
            {c?.passed ? <Check size={11} aria-hidden="true" /> : c ? <X size={11} aria-hidden="true" /> : null}
            <span>{CHECK_LABELS[k]?.title ?? k}</span>
          </li>
        ))}
      </ul>
    </li>
  );
}
