import { describe, expect, it } from "vitest";
import type { Role } from "@/api/types";
import { NAV_ITEMS } from "@/app/navigation";
import { can, CAPABILITY_ROLES } from "./permissions";

// The backend role matrix (backend/docs/api.md "Identity and roles"); the frontend must match it exactly.
const BACKEND_MATRIX: Record<string, Role[]> = {
  "POST /cases": ["business_user", "supply_chain_manager"],
  "POST /runs/{id}/decision": ["supply_chain_manager"],
  "POST /runs/{id}/manual-review": ["supply_chain_manager"],
  "POST /runs/{id}/manual-review/consultations": ["supply_chain_manager"],
  "GET /ready": ["administrator"],
};

describe("permissions mirror the backend", () => {
  it.each([
    ["cases:submit", "POST /cases"],
    ["decisions:make", "POST /runs/{id}/decision"],
    ["reviews:act", "POST /runs/{id}/manual-review"],
    ["reviews:consult", "POST /runs/{id}/manual-review/consultations"],
    ["system:read", "GET /ready"],
  ] as const)("%s matches %s", (capability, endpoint) => {
    expect([...CAPABILITY_ROLES[capability]].sort()).toEqual([...BACKEND_MATRIX[endpoint]!].sort());
  });

  it("read capabilities are open to every active role", () => {
    for (const role of ["business_user", "supply_chain_manager", "domain_expert", "administrator",
      "compliance_reviewer"] as Role[]) {
      expect(can(role, "cases:read") && can(role, "knowledge:ask") && can(role, "activity:read")).toBe(true);
    }
  });

  it("no identity has no capability", () => {
    expect(can(null, "cases:read")).toBe(false);
  });

  it.each([
    ["business_user", ["overview", "cases", "new", "knowledge", "ask", "activity"]],
    ["supply_chain_manager", ["overview", "cases", "new", "approvals", "knowledge", "ask", "activity"]],
    ["administrator", ["overview", "cases", "knowledge", "ask", "activity", "system"]],
    ["domain_expert", ["overview", "cases", "knowledge", "ask", "activity"]],
    ["compliance_reviewer", ["overview", "cases", "knowledge", "ask", "activity"]],
  ] as const)("navigation for %s", (role, keys) => {
    expect(NAV_ITEMS.filter((i) => can(role, i.capability)).map((i) => i.key)).toEqual(keys);
  });
});
