import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import type { RunDetail, RunHistory } from "@/api/types";
import { runDetail } from "@/test/mockBackend";
import { CaseSummary, nextStep } from "./CaseSummary";

const names = new Map([["U-MGR-01", "Demo Supply-Chain Manager A (synthetic)"]]);
const detail = (o: Record<string, unknown>) => runDetail(o) as unknown as RunDetail;
const history = (o: Partial<RunHistory> = {}) => ({ run: {} as RunHistory["run"], node_events: [], errors: [], generation_budgets: [],
  generation_attempts: [], decisions: [], review_cases: [], consultations: [], ...o }) as RunHistory;

const AWAITING = detail({ status: "awaiting_approval", pending_action: { kind: "manager_approval", allowed_actions: ["approve", "reject", "request_changes"],
  feasible_scenario_ids: ["a", "b"] }, case: { approved_spend_limit_cents: 5_000_000 } });
const REVIEW = detail({ status: "manual_review", current_node: "manual_review", pending_action: { kind: "manual_review", allowed_actions: ["regenerate", "close", "escalate"],
  reason_code: "insufficient_feasible_scenarios", detail: { feasible_count: 1, distinct_feasible_count: 1 } } });

describe("nextStep", () => {
  it("awaiting approval: states the backend's plan count and that NEXUS does not choose", () => {
    const n = nextStep(AWAITING, history(), names);
    expect(n.headline).toBe("Ready for a decision");
    expect(n.sub).toBe("2 eligible plans");
    expect(n.detail).toMatch(/passed all four company checks and has approved supporting documents/);
    expect(n.detail).toMatch(/NEXUS does not choose a plan/);
    expect(n.whoActs).toBe("Supply-Chain Manager");
  });

  it("further review: plain reason, the recorded counts and only the currently allowed actions", () => {
    const n = nextStep(REVIEW, history(), names);
    expect(n.headline).toBe("Further review needed");
    expect(n.sub).toBe("Fewer than 2 eligible plans");
    expect(n.detail).toContain("In the last attempt, 1 plan was eligible for approval.");
    expect(n.detail).toContain("can now draft new plans, close the case or escalate it outside NEXUS.");
    expect(n.detail).not.toMatch(/search the documents again/); // retry_retrieval was not allowed
  });

  it("completed: names the approved plan and the approver from the recorded decision", () => {
    const d = detail({ status: "completed", selected_scenario_id: "s1", report_available: true,
      scenarios: [{ scenario_id: "s1", validation_status: "feasible", proposal: { title: "Air for Brighton" }, checks: [], evidence_checks: [] }] });
    const n = nextStep(d, history({ decisions: [{ decision: "approve", actor_id: "U-MGR-01", decided_at: "2026-11-24T12:23:00Z", rationale: "ok" }] }), names);
    expect(n.headline).toBe("Plan approved");
    expect(n.sub).toBe("“Air for Brighton”");
    expect(n.detail).toMatch(/^Approved by Supply-Chain Manager A on/);
    expect(n.whoActs).toBeNull();
  });

  it("in progress: shows the current step from the backend", () => {
    const n = nextStep(detail({ status: "in_progress", current_node: "policy_retrieval" }), undefined, names);
    expect(n.headline).toBe("NEXUS is working");
    expect(n.sub).toBe("Find supporting documents");
  });
});

describe("CaseSummary", () => {
  it("gives the manager one primary action", () => {
    const onOpen = vi.fn();
    render(<CaseSummary detail={AWAITING} history={history()} names={names} canDecide onOpen={onOpen} />);
    const region = screen.getByRole("region", { name: "Case summary" });
    expect(within(region).getByText("You act")).toBeInTheDocument();
    // the explanation is one click away
    fireEvent.click(within(region).getByRole("button", { name: "More information: Ready for a decision" }));
    expect(screen.getByRole("note", { name: "Ready for a decision" })).toHaveTextContent(/NEXUS does not choose a plan/);
    within(region).getByRole("button", { name: /Review plans and decide/ }).click();
    expect(onOpen).toHaveBeenCalledWith("decision");
    expect(within(region).getByText("$50,000")).toBeInTheDocument();
  });

  it("tells other roles who acts and that nothing is needed from them, with no decision button", () => {
    render(<CaseSummary detail={REVIEW} history={history()} names={names} canDecide={false} onOpen={() => undefined} />);
    expect(screen.getByText("Waiting for Supply-Chain Manager")).toHaveAttribute("title", "No action is needed from you");
    expect(screen.queryByRole("button", { name: /Resolve further review|Review plans/ })).not.toBeInTheDocument();
  });

  it("shows 'Final report ready' separately, only when the backend reports it", () => {
    const base = { status: "completed", selected_scenario_id: null };
    const { unmount } = render(<CaseSummary detail={detail({ ...base, report_available: false })} history={history()} names={names} canDecide onOpen={() => undefined} />);
    expect(screen.queryByText("Final report ready")).not.toBeInTheDocument();
    unmount();
    render(<CaseSummary detail={detail({ ...base, report_available: true })} history={history()} names={names} canDecide onOpen={() => undefined} />);
    expect(screen.getByText("Final report ready")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Open final report/ })).toBeInTheDocument();
  });
});
