import { describe, expect, it } from "vitest";
import { BRD_STAGES, deriveStages, stageState, type NodeEventView } from "./timeline";

const ev = (step: number, node: string, status: NodeEventView["status"], route: string | null = null): Record<string, unknown> =>
  ({ step, node, status, route, detail: null, started_at: "2026-12-01T10:00:00Z", finished_at: null });

describe("workflow timeline", () => {
  it("always lists the eight BRD stages in order", () => {
    const { stages, control } = deriveStages([], { status: "in_progress", current_node: "signal_intake" });
    expect(stages.map((s) => s.node)).toEqual(BRD_STAGES);
    expect(stages).toHaveLength(8);
    expect(stages[0]!.state).toBe("active");
    expect(stages[1]!.state).toBe("pending");
    expect(control).toEqual([]);
  });

  it("marks completed stages and the awaiting manager approval from recorded events", () => {
    const events = [ev(1, "signal_intake", "succeeded"), ev(2, "supplier_context", "succeeded"), ev(3, "policy_retrieval", "succeeded"),
      ev(4, "scenario_generation", "succeeded"), ev(5, "constraint_validation", "succeeded"), ev(6, "risk_comparison", "succeeded"),
      ev(7, "manager_approval", "interrupted")];
    const { stages } = deriveStages(events.reverse(), { status: "awaiting_approval", current_node: "manager_approval" });
    expect(stages.slice(0, 6).every((s) => s.state === "completed")).toBe(true);
    expect(stages[6]!.state).toBe("awaiting");
    expect(stages[7]!.state).toBe("not_reached"); // reporting is never predicted
  });

  it("shows routing to manual review and the control nodes only when they ran", () => {
    const events = [ev(1, "signal_intake", "succeeded"), ev(2, "supplier_context", "succeeded"),
      ev(3, "policy_retrieval", "succeeded", "manual_review"), ev(4, "manual_review", "interrupted")];
    const { stages, control } = deriveStages(events, { status: "manual_review", current_node: "manual_review" });
    expect(stages[2]!.state).toBe("routed");
    expect(stages[3]!.state).toBe("not_reached");
    expect(control.map((c) => [c.node, c.state])).toEqual([["manual_review", "paused"]]);
  });

  it("reports failures and controlled errors as failed", () => {
    expect(stageState("signal_intake", [ev(1, "signal_intake", "failed") as unknown as NodeEventView], { status: "failed", current_node: null })).toBe("failed");
    expect(stageState("supplier_context", [ev(2, "supplier_context", "succeeded", "controlled_error") as unknown as NodeEventView],
      { status: "failed", current_node: null })).toBe("failed");
  });

  it("uses the latest event of a node that ran more than once", () => {
    const events = [ev(4, "scenario_generation", "succeeded"), ev(9, "scenario_generation", "started")];
    const { stages } = deriveStages(events, { status: "in_progress", current_node: "scenario_generation" });
    expect(stages[3]!.state).toBe("active");
    expect(stages[3]!.events.map((e) => e.step)).toEqual([4, 9]);
  });
});
