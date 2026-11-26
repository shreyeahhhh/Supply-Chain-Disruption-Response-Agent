import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App, makeQueryClient } from "@/app/App";
import type { RunHistory } from "@/api/types";
import { activityFromHistory, mergeActivity } from "@/features/overview/derive";
import { json, mockBackend, run } from "@/test/mockBackend";
import { dailyCounts, filterActivity, groupByDay, NO_ACTIVITY_FILTERS } from "./ActivityPage";

const RUN_A = run({ run_id: "e0000000-0000-4000-8000-000000000001", case_id: "DEMO-001", status: "completed",
  created_at: "2026-11-23T09:00:00Z", updated_at: "2026-11-23T09:30:00Z" });
const RUN_B = run({ run_id: "e0000000-0000-4000-8000-000000000002", case_id: "DEMO-005", status: "manual_review",
  created_at: "2026-11-24T10:00:00Z", updated_at: "2026-11-24T10:05:00Z" });

const ev = (step: number, node: string, status: string, at: string, route: string | null = null, detail: Record<string, unknown> | null = null) =>
  ({ step, node, status, route, detail, started_at: at, finished_at: at });

const HISTORY_A: RunHistory = {
  run: RUN_A as RunHistory["run"],
  node_events: [
    ev(1, "signal_intake", "succeeded", "2026-11-23T09:00:01Z", "ok"),
    ev(2, "supplier_context", "succeeded", "2026-11-23T09:00:02Z", "ok", { data_flags: [] }),
    ev(3, "policy_retrieval", "succeeded", "2026-11-23T09:00:03Z", "ok", { retrieval_round: 1, overall: "evidenced" }),
    ev(4, "scenario_generation", "succeeded", "2026-11-23T09:00:20Z", "ok", { scenarios: 3, attempt_in_budget: 1 }),
    ev(5, "constraint_validation", "succeeded", "2026-11-23T09:00:21Z", "ok", { scenarios: 3, feasible: 3, distinct_feasible: 3 }),
    ev(6, "risk_comparison", "succeeded", "2026-11-23T09:00:22Z", "ok"),
    ev(7, "manager_approval", "interrupted", "2026-11-23T09:00:23Z"),
    ev(8, "manager_approval", "succeeded", "2026-11-23T09:20:00Z", "approve"),
    ev(9, "reporting", "succeeded", "2026-11-23T09:20:01Z", "ok"),
  ],
  errors: [], generation_budgets: [],
  generation_attempts: [{ budget_seq: 1, attempt_in_budget: 1, trigger: "initial", outcome: "scenarios_generated", prompt_tokens: 3500,
    completion_tokens: 900, started_at: "2026-11-23T09:00:04Z" }],
  decisions: [{ decision_seq: 1, decision: "approve", rationale: "Lowest cost and on time.", actor_id: "U-MGR-01", decided_at: "2026-11-23T09:20:00Z" }],
  review_cases: [], consultations: [],
};
const HISTORY_B: RunHistory = {
  run: RUN_B as RunHistory["run"],
  node_events: [
    ev(5, "constraint_validation", "succeeded", "2026-11-24T10:01:00Z", "manual_review", { scenarios: 2, feasible: 1, distinct_feasible: 1 }),
    ev(6, "manual_review", "interrupted", "2026-11-24T10:01:01Z"),
  ],
  errors: [{ step: 4, node: "scenario_generation", error_code: "rate_limited", message: "Groq 429", created_at: "2026-11-24T10:00:30Z" }],
  generation_budgets: [],
  generation_attempts: [{ budget_seq: 1, attempt_in_budget: 2, trigger: "auto_retry_insufficient_feasible", outcome: "scenarios_generated",
    prompt_tokens: 3600, completion_tokens: 1400, started_at: "2026-11-24T10:00:40Z" }],
  decisions: [],
  review_cases: [{ review_seq: 1, reason_code: "insufficient_feasible_scenarios", opened_at: "2026-11-24T10:01:01Z" }],
  consultations: [{ review_seq: 1, consulted_user_id: "U-EXP-01", recorded_by: "U-MGR-01", notes: "Check Caldera capacity.", consulted_at: "2026-11-24T10:04:00Z" }],
};

afterEach(() => vi.unstubAllGlobals());

describe("activity derivation", () => {
  it("keeps the Overview's compact feed unchanged by default", () => {
    const compact = activityFromHistory(HISTORY_A).map((i) => i.title);
    expect(compact).not.toContain("Disruption report accepted");
    expect(compact).not.toContain("Generation attempt 1 (budget 1)");
    expect(compact).toContain("Plan approved");
  });

  it("adds every recorded node, generation attempt, review opened and error in detailed mode", () => {
    const a = activityFromHistory(HISTORY_A, { detailed: true });
    expect(a.map((i) => i.title)).toEqual(expect.arrayContaining(["Disruption submitted", "Disruption report accepted", "Supplier data gathered",
      "Supporting documents found", "Generation attempt 1 (budget 1)", "Response plans drafted", "Plans checked against company rules",
      "Eligible plans compared", "Waiting for manager approval", "Manager decision applied", "Plan approved", "Final report issued"]));
    expect(a.find((i) => i.title.startsWith("Generation attempt"))!.detail).toBe("First draft · Plans drafted · 3,500 prompt / 900 completion tokens");
    expect(a.find((i) => i.title === "Plans checked against company rules")!.detail).toBe("3 of 3 plans eligible for approval (3 distinct)");
    const approve = a.find((i) => i.title === "Plan approved")!;
    expect([approve.category, approve.actorId, approve.detail]).toEqual(["decision", "U-MGR-01", "Lowest cost and on time."]);

    const b = activityFromHistory(HISTORY_B, { detailed: true });
    expect(b.find((i) => i.title === "Further review 1 opened")).toMatchObject({ category: "review", detail: "Fewer than two response plans are eligible for approval" });
    expect(b.find((i) => i.title === "Domain Expert consulted")).toMatchObject({ category: "review", actorId: "U-MGR-01" });
    expect(b.find((i) => i.category === "error")).toMatchObject({ title: "Error at “Draft response plans”", detail: "rate_limited: Groq 429" });
    expect(b.find((i) => i.title.startsWith("Generation attempt"))!.detail).toContain("Automatic redraft");
  });

  it("filters by category, case, user, and text, and groups by day", () => {
    const all = mergeActivity([HISTORY_A, HISTORY_B], 1000, { detailed: true });
    const names = new Map([["U-MGR-01", "Demo Supply-Chain Manager A (synthetic)"]]);
    expect(filterActivity(all, { ...NO_ACTIVITY_FILTERS, category: "decision" }, names).map((i) => i.title)).toEqual(["Plan approved"]);
    expect(filterActivity(all, { ...NO_ACTIVITY_FILTERS, caseId: RUN_B.run_id }, names).every((i) => i.caseId === "DEMO-005")).toBe(true);
    expect(filterActivity(all, { ...NO_ACTIVITY_FILTERS, actor: "U-MGR-01" }, names).length).toBe(2); // the approval and the consultation record
    expect(filterActivity(all, { ...NO_ACTIVITY_FILTERS, search: "caldera" }, names).map((i) => i.title)).toEqual(["Domain Expert consulted"]);
    const days = groupByDay(all);
    expect(days).toHaveLength(2);
    expect(days[0]!.items.every((i) => i.caseId === "DEMO-005")).toBe(true); // newest day first
  });
});

describe("Activity History page", () => {
  function renderPage() {
    sessionStorage.setItem("nexus.identity", "U-CMP-01");
    const backend = mockBackend((c) => {
      if (c.path === `/runs/${RUN_A.run_id}/history`) return json(200, HISTORY_A);
      if (c.path === `/runs/${RUN_B.run_id}/history`) return json(200, HISTORY_B);
      return undefined;
    }, { runs: [RUN_B, RUN_A] });
    window.history.pushState({}, "", "/activity");
    render(<App queryClient={makeQueryClient()} />);
    return backend;
  }

  it("shows recorded events with timestamps, cases, responsible users and roles", async () => {
    const { calls } = renderPage();
    expect(await screen.findByText("Lowest cost and on time.")).toBeInTheDocument();
    const approve = screen.getByText("Lowest cost and on time.").closest("li")!;
    const group = approve.closest("section")!; // events are grouped per case within a day
    expect(within(group).getByRole("link", { name: "DEMO-001" })).toHaveAttribute("href", `/cases/${RUN_A.run_id}`);
    expect(within(group).getAllByText("Plan approved")).toHaveLength(2); // the case status and the event
    expect(within(approve).getByText(/Supply-Chain Manager A · Supply-Chain Manager/)).toBeInTheDocument();
    expect(within(approve).getByText("Lowest cost and on time.")).toBeInTheDocument();
    expect(within(approve).getByRole("time")).toHaveAttribute("datetime", "2026-11-23T09:20:00Z");
    expect(calls.filter((c) => c.path.endsWith("/history"))).toHaveLength(2); // only recorded history, no /activity endpoint
    expect(calls.some((c) => c.path.startsWith("/activity"))).toBe(false);
  });

  it("hides generation metadata until technical details are switched on", async () => {
    renderPage();
    const user = userEvent.setup();
    await screen.findByText("Lowest cost and on time.");
    expect(screen.queryByText("Generation attempt 1 (budget 1)")).not.toBeInTheDocument();
    expect(screen.queryByText(/prompt \/ .* completion tokens/)).not.toBeInTheDocument();
    expect(screen.getByText("Response plans drafted", { exact: false })).toBeInTheDocument();
    await user.click(screen.getByRole("switch", { name: /Technical details/ }));
    expect(await screen.findByText("Generation attempt 1 (budget 1)")).toBeInTheDocument();
    expect(screen.getByText(/3,500 prompt \/ 900 completion tokens/)).toBeInTheDocument();
  });

  it("filters with the event-type chips", async () => {
    renderPage();
    const user = userEvent.setup();
    await screen.findByText("Lowest cost and on time.");
    await user.click(screen.getByRole("button", { name: /Further review \d/ }));
    await waitFor(() => expect(screen.queryByText("Lowest cost and on time.")).not.toBeInTheDocument());
    expect(screen.getByText("Further review 1 opened")).toBeInTheDocument();
    expect(screen.getByText("Domain Expert consulted")).toBeInTheDocument();
  });
});

describe("Activity History summary and case cards", () => {
  it("counts events, decisions and errors per day for the 14-day chart", () => {
    const all = mergeActivity([HISTORY_A, HISTORY_B], 1000, { detailed: true });
    const days = dailyCounts(all, 14, new Date("2026-11-25T12:00:00Z"));
    expect(days).toHaveLength(14);
    expect(days.reduce((a, d) => a + d.total, 0)).toBe(all.length);
    expect(days.reduce((a, d) => a + d.decisions, 0)).toBe(all.filter((i) => i.category === "decision").length);
    expect(days.reduce((a, d) => a + d.errors, 0)).toBe(all.filter((i) => i.category === "error").length);
  });

  it("filters from a KPI tile and collapses a case card", async () => {
    sessionStorage.setItem("nexus.identity", "U-CMP-01");
    mockBackend((c) => {
      if (c.path === `/runs/${RUN_A.run_id}/history`) return json(200, HISTORY_A);
      if (c.path === `/runs/${RUN_B.run_id}/history`) return json(200, HISTORY_B);
      return undefined;
    }, { runs: [RUN_B, RUN_A] });
    window.history.pushState({}, "", "/activity");
    render(<App queryClient={makeQueryClient()} />);
    const user = userEvent.setup();
    await screen.findByText("Lowest cost and on time.");
    const summary = screen.getByRole("region", { name: "Activity summary" });
    await user.click(within(summary).getByRole("button", { name: /Decisions/ }));
    await waitFor(() => expect(screen.queryByText("Domain Expert consulted")).not.toBeInTheDocument());
    expect(screen.getByText("Lowest cost and on time.")).toBeInTheDocument();
    await user.click(within(summary).getByRole("button", { name: /Decisions/ })); // second click clears the filter
    const toggle = await screen.findByRole("button", { name: /^Hide \d+ events for DEMO-001/ });
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    await user.click(toggle);
    expect(screen.queryByText("Lowest cost and on time.")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: /^Show \d+ events for DEMO-001/ })).toHaveAttribute("aria-expanded", "false");
  });
});
