import { describe, expect, it } from "vitest";
import { CHECK_LABELS, CHECK_ORDER, EVIDENCE_SUPPORT, NODE_LABELS, REPORT_READY, REVIEW_REASON_LABELS, STAGE_META, STATUS_META, TERMS } from "./vocabulary";

const JARGON = /\b(LangGraph|node|embedding|index build|chunk|LLM|retrieval|allowlist|scenario|feasible|manual review|signal intake|constraint validation)\b/i;

describe("display vocabulary", () => {
  it("uses plain business wording for every status, stage and review reason", () => {
    for (const m of Object.values(STATUS_META)) expect(m.label).not.toMatch(JARGON);
    for (const label of Object.values(NODE_LABELS)) expect(label).not.toMatch(JARGON);
    for (const label of Object.values(REVIEW_REASON_LABELS)) expect(label).not.toMatch(JARGON);
    expect(STATUS_META.awaiting_approval.label).toBe("Awaiting manager approval");
    expect(STATUS_META.manual_review.label).toBe("Needs further review");
  });

  it("keeps the backend's technical stage name available for technical details", () => {
    expect(STAGE_META.constraint_validation.technical).toBe("Constraint Validation");
    expect(STAGE_META.constraint_validation.label).toBe("Check plans against company rules");
  });

  it("further review is amber, not the error colour", () => {
    expect(STATUS_META.manual_review.tone).toBe("warning");
    expect(STATUS_META.failed.tone).toBe("danger");
  });

  it("'Plan approved' and 'Final report ready' are distinct states", () => {
    expect(STATUS_META.completed.label).toBe("Plan approved");
    expect(REPORT_READY.label).toBe("Final report ready");
    expect(STATUS_META.completed.label).not.toBe(REPORT_READY.label);
  });

  it("separates lead time from the required delivery date", () => {
    expect(TERMS.leadTime).toBe("Expected delivery time");
    expect(TERMS.requiredDate).toBe("Required delivery date");
  });

  it("never implies that NEXUS selects a plan", () => {
    expect(TERMS.rank).toBe("Position in comparison");
    expect(TERMS.rankShort).toBe("Comparison rank");
    const all = JSON.stringify({ STATUS_META, STAGE_META, TERMS });
    expect(all).not.toMatch(/recommend|suggested order|best plan/i);
  });

  it("keeps the four deterministic checks separate from evidence support", () => {
    expect([...CHECK_ORDER]).toEqual(["stock", "lead_time", "spend_limit", "supplier_allowlist"]);
    expect(Object.keys(CHECK_LABELS)).toHaveLength(4);
    expect(Object.values(CHECK_LABELS).map((c) => c.title)).not.toContain(EVIDENCE_SUPPORT.title);
    expect(CHECK_LABELS.supplier_allowlist!.title).toBe("Approved suppliers only");
  });
});
