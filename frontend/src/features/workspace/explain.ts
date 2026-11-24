/**
 * Plain-language explanations of the backend's validation results.
 *
 * Pass/fail always comes from the backend. These functions only reword the backend's structured violation codes
 * (constraint_service: "SHORTFALL:900<1000", "LATE_DELIVERY:action0:2026-12-18>2026-12-15", "OVER_LIMIT:a>b",
 * "NOT_ALLOWLISTED:SUP-X", ...) and evidence failure reasons (evidence_validator), using the values those codes
 * carry plus the stored supplier context for names and capacities. Gaps such as "100 units short" or "3 days
 * late" are simple arithmetic on those two backend values, for display only. Unknown codes are shown as-is.
 */
import type { Proposal, ScenarioView, SupplierContext } from "@/api/types";
import { formatCents, formatDate } from "@/lib/format";
import { claimLabel, shortName } from "./labels";

export interface ExplainContext {
  supplierContext?: SupplierContext | null;
  proposal?: Proposal | null;
}

const DAY = 86_400_000;
function daysBetween(later: string, earlier: string): number {
  return Math.round((Date.parse(`${later}T00:00:00Z`) - Date.parse(`${earlier}T00:00:00Z`)) / DAY);
}
const n = (v: string | number) => Number(v).toLocaleString();
const plural = (k: number, one: string, many: string) => `${k.toLocaleString()} ${k === 1 ? one : many}`;

export function supplierName(id: string, ctx: ExplainContext): string {
  const sp = ctx.supplierContext?.suppliers?.[id];
  return sp ? `${shortName(sp.name)} (${id})` : id;
}

/** One sentence for one backend violation code. */
export function explainViolation(code: string, ctx: ExplainContext = {}): string {
  const [kind, ...rest] = code.split(":");
  const arg = rest.join(":");
  switch (kind) {
    case "SHORTFALL": {
      const [have, need] = arg.split("<");
      if (have && need) return `Covers ${n(have)} of the ${n(need)} units needed (${plural(Number(need) - Number(have), "unit", "units")} short).`;
      break;
    }
    case "ON_HAND_EXCEEDS_AVAILABLE": {
      const [use, avail] = arg.split(">");
      if (use && avail) return `Uses ${n(use)} units of on-hand stock, but only ${n(avail)} are available (${plural(Number(use) - Number(avail), "unit", "units")} too many).`;
      break;
    }
    case "CAPACITY_EXCEEDED": {
      const cap = ctx.supplierContext?.suppliers?.[arg]?.case_capacity;
      const ordered = ctx.proposal?.actions.filter((a) => a.supplier_id === arg).reduce((t, a) => t + a.quantity, 0);
      if (cap != null && ordered) return `Orders ${n(ordered)} units from ${supplierName(arg, ctx)}, which can supply only ${n(cap)} (${plural(ordered - cap, "unit", "units")} over).`;
      return `Orders more from ${supplierName(arg, ctx)} than it can supply.`;
    }
    case "LATE_DELIVERY": {
      const [action, dates] = [rest[0] ?? "", rest.slice(1).join(":")];
      const [arrives, required] = dates.split(">");
      const idx = Number(action.replace("action", ""));
      if (arrives && required) {
        const late = daysBetween(arrives, required);
        return `${Number.isFinite(idx) ? `Delivery ${idx + 1}` : "A delivery"} arrives ${formatDate(arrives)}, ${plural(late, "day", "days")} after the required delivery date (${formatDate(required)}).`;
      }
      break;
    }
    case "OVER_LIMIT": {
      const [cost, limit] = arg.split(">");
      if (cost && limit) return `Costs ${formatCents(Number(cost))}, which is ${formatCents(Number(cost) - Number(limit))} over the approved spend limit of ${formatCents(Number(limit))}.`;
      break;
    }
    case "NOT_ALLOWLISTED": {
      const status = ctx.supplierContext?.suppliers?.[arg]?.allowlist_status;
      return `Uses ${supplierName(arg, ctx)}, which is ${status === "suspended" ? "a suspended supplier" : "not an approved supplier"}.`;
    }
    case "ITEM_MISMATCH": {
      const idx = Number(arg.replace("action", ""));
      return `${Number.isFinite(idx) ? `Order ${idx + 1}` : "An order"} is for a different item than the one affected.`;
    }
    case "MISSING_DATA":
      return `Required data is missing (${arg.replace(/_/g, " ")}), so the check cannot pass.`;
  }
  return code;
}

const EVIDENCE_REASON: Record<string, string> = {
  NO_CITED_EVIDENCE: "cites no supporting document",
  CHUNK_NOT_IN_RUN_EVIDENCE: "cites a passage that the document search for this case did not find",
  DOC_TYPE_NOT_ALLOWED: "cites a type of document that cannot permit this",
  TAG_MISSING: "cites a passage that does not permit this action",
  SUPPLIER_OUT_OF_SCOPE: "cites a passage that does not cover this supplier",
  MODE_OUT_OF_SCOPE: "cites a passage that does not cover this transport mode",
};

const TAG_TEXT: Record<string, string> = {
  alternate_supplier_sourcing: "using an alternate supplier",
  expedited_air_freight: "expedited air freight",
  standard_freight: "standard freight",
  use_on_hand_inventory: "using on-hand stock",
  supplier_allowlist_policy: "the approved supplier policy",
  spend_approval_policy: "the spend approval policy",
  membership_only: "this statement",
};

/** Plain reason for one evidence failure reason string (possibly "chunk:REASON; chunk:REASON"). */
export function explainEvidenceReason(reason: string | null): string {
  if (!reason) return "is not backed by a supporting document";
  if (reason.startsWith("invalid or unusable evidence")) return "cites passages that cannot be used as evidence";
  const parts = reason.split(";").map((p) => p.trim()).filter(Boolean).map((p) => {
    const code = p.includes(":") ? p.split(":").slice(-1)[0]! : p;
    const usable = p.match(/CHUNK_NOT_USABLE:([a-z_]+)/);
    if (usable) return `cites a document that is ${usable[1]!.replace(/_/g, " ")}`;
    const sev = p.match(/SEVERITY_NOT_PERMITTED:([a-z]+)/);
    if (sev) return `cites a passage that does not allow this at ${sev[1]} severity`;
    if (p.startsWith("UNKNOWN_LOGISTICS_OPTION")) return "uses a delivery option that does not exist";
    return EVIDENCE_REASON[code] ?? EVIDENCE_REASON[p] ?? p;
  });
  return [...new Set(parts)].join("; ");
}

/** "Delivery 1 (expedited air freight) cites a passage that does not permit this action." */
export function explainEvidenceCheck(check: { claim_ref: string; required_tag: string; failure_reason: string | null }): string {
  const what = TAG_TEXT[check.required_tag] ?? check.required_tag.replace(/_/g, " ");
  const claim = claimLabel(check.claim_ref).replace(/^Action /, "Order ");
  return `${claim} (${what}) ${explainEvidenceReason(check.failure_reason)}.`;
}

/** How the plan's latest delivery compares with the required date (display arithmetic on backend dates). */
export function deliveryMargin(latest: string | null | undefined, required: string | null | undefined): string | null {
  if (!latest || !required) return null;
  const d = daysBetween(required, latest);
  if (d > 0) return `${plural(d, "day", "days")} before the required date`;
  if (d === 0) return "on the required date";
  return `${plural(-d, "day", "days")} after the required date`;
}

/** Summary of the four checks and of evidence support for one plan, kept separate. */
export function planAssessment(sc: ScenarioView) {
  const checksPassed = sc.checks.filter((c) => c.passed).length;
  const claims = sc.evidence_checks.length;
  const claimsBacked = sc.evidence_checks.filter((e) => e.passed).length;
  return { checksPassed, checksTotal: sc.checks.length, claims, claimsBacked, evidenceSupported: sc.evidence_supported === true };
}
