import { describe, expect, it } from "vitest";
import type { Proposal, SupplierContext } from "@/api/types";
import { deliveryMargin, explainEvidenceCheck, explainViolation } from "./explain";

const ctx = {
  supplierContext: {
    affected_supplier_id: "SUP-AURORA",
    suppliers: {
      "SUP-DUNMORE": { supplier_id: "SUP-DUNMORE", name: "Dunmore Valve Works (synthetic)", allowlist_status: "not_approved", case_capacity: 2000 },
      "SUP-EASTLAKE": { supplier_id: "SUP-EASTLAKE", name: "Eastlake Components (synthetic)", allowlist_status: "suspended", case_capacity: 900 },
      "SUP-CALDERA": { supplier_id: "SUP-CALDERA", name: "Caldera Industrial Supply (synthetic)", allowlist_status: "approved", case_capacity: 500 },
    },
    logistics_options: {},
  } as unknown as SupplierContext,
  proposal: { actions: [{ supplier_id: "SUP-CALDERA", quantity: 400 }, { supplier_id: "SUP-CALDERA", quantity: 300 }] } as unknown as Proposal,
};

describe("explainViolation (backend codes, actual values)", () => {
  it("stock shortfall states units covered and missing", () => {
    expect(explainViolation("SHORTFALL:900<1000")).toBe("Covers 900 of the 1,000 units needed (100 units short).");
  });
  it("on-hand over-use states how many too many", () => {
    expect(explainViolation("ON_HAND_EXCEEDS_AVAILABLE:250>200")).toBe("Uses 250 units of on-hand stock, but only 200 are available (50 units too many).");
  });
  it("capacity uses the stored capacity and the plan's own quantities", () => {
    expect(explainViolation("CAPACITY_EXCEEDED:SUP-CALDERA", ctx)).toBe("Orders 700 units from Caldera Industrial Supply (SUP-CALDERA), which can supply only 500 (200 units over).");
  });
  it("late delivery states how many days after the required date", () => {
    expect(explainViolation("LATE_DELIVERY:action1:2026-12-18>2026-12-15")).toBe("Delivery 2 arrives 18 Dec 2026, 3 days after the required delivery date (15 Dec 2026).");
  });
  it("spend over limit states the excess", () => {
    expect(explainViolation("OVER_LIMIT:5200000>5000000")).toBe("Costs $52,000, which is $2,000 over the approved spend limit of $50,000.");
  });
  it("supplier status names the supplier and distinguishes suspended", () => {
    expect(explainViolation("NOT_ALLOWLISTED:SUP-DUNMORE", ctx)).toBe("Uses Dunmore Valve Works (SUP-DUNMORE), which is not an approved supplier.");
    expect(explainViolation("NOT_ALLOWLISTED:SUP-EASTLAKE", ctx)).toBe("Uses Eastlake Components (SUP-EASTLAKE), which is a suspended supplier.");
  });
  it("shows unknown codes unchanged rather than guessing", () => {
    expect(explainViolation("SOMETHING_NEW:x")).toBe("SOMETHING_NEW:x");
  });
});

describe("explainEvidenceCheck", () => {
  it("rewords the backend's evidence failure reasons", () => {
    expect(explainEvidenceCheck({ claim_ref: "action:0", required_tag: "expedited_air_freight", failure_reason: "IB:SOP:v1:s4:c0:TAG_MISSING" }))
      .toBe("Order 1 (expedited air freight) cites a passage that does not permit this action.");
    expect(explainEvidenceCheck({ claim_ref: "on_hand:0", required_tag: "use_on_hand_inventory", failure_reason: "NO_CITED_EVIDENCE" }))
      .toBe("On-hand stock use (using on-hand stock) cites no supporting document.");
    expect(explainEvidenceCheck({ claim_ref: "action:1", required_tag: "alternate_supplier_sourcing", failure_reason: "IB:CTR:v2:s3:c0:CHUNK_NOT_USABLE:stale_review_expired" }))
      .toBe("Order 2 (using an alternate supplier) cites a document that is stale review expired.");
  });
});

describe("deliveryMargin", () => {
  it("compares the latest delivery with the required date", () => {
    expect(deliveryMargin("2026-12-12", "2026-12-15")).toBe("3 days before the required date");
    expect(deliveryMargin("2026-12-15", "2026-12-15")).toBe("on the required date");
    expect(deliveryMargin("2026-12-16", "2026-12-15")).toBe("1 day after the required date");
  });
});
