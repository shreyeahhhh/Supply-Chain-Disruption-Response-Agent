import { describe, expect, it } from "vitest";
import type { Me, RunSummary } from "@/api/types";
import { run } from "@/test/mockBackend";
import { exploreSteps } from "./ExploreGuide";

const me = (role: Me["role"]): Me => ({ user_id: "U-X", display_name: "X", role, active: true } as unknown as Me);
const R = (o: Record<string, unknown>) => run(o) as unknown as RunSummary;

describe("exploreSteps", () => {
  it("links each capability to a real case of the right state, and never invents one", () => {
    const runs = [
      R({ run_id: "a", case_id: "A", status: "awaiting_approval", required_by_date: "2026-12-15" }),
      R({ run_id: "b", case_id: "B", status: "manual_review", required_by_date: "2026-12-08" }),
    ];
    const steps = exploreSteps(runs, me("supply_chain_manager"));
    const to = (title: string) => steps.find((s) => s.title === title)!;
    expect(to("Report a disruption").to).toBe("/cases/new");
    expect(to("Approved evidence").to).toBe("/cases/a?tab=documents");
    expect(to("Deterministic checks").to).toBe("/cases/b?tab=plans");
    expect(to("Manager decision").to).toBe("/cases/a?tab=decision");
    expect(to("Further review").to).toBe("/cases/b?tab=decision");
    expect(to("Final report").to).toBeNull(); // no approved plan yet
    expect(to("Final report").unavailable).toMatch(/once a manager approves/);
    expect(to("Audit trail").to).toBe("/activity");
  });

  it("does not offer reporting to roles that cannot submit", () => {
    const steps = exploreSteps([], me("compliance_reviewer"));
    expect(steps[0]!.to).toBeNull();
    expect(steps[0]!.unavailable).toMatch(/Business User or Supply-Chain Manager/);
    expect(steps.find((s) => s.title === "Manager decision")!.to).toBeNull();
  });
});
