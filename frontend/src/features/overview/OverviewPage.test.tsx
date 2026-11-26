import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { App, makeQueryClient } from "@/app/App";
import userEvent from "@testing-library/user-event";
import { json, mockBackend, run, runDetail, type Call } from "@/test/mockBackend";

const id = (n: number) => `a0000000-0000-4000-8000-00000000000${n}`;
const RUNS = [
  run({ run_id: id(1), case_id: "DEMO-001", status: "awaiting_approval", submitted_by: "U-BIZ-01", required_by_date: "2026-12-15", severity: "high" }),
  run({ run_id: id(2), case_id: "DEMO-002", status: "manual_review", submitted_by: "U-MGR-01", required_by_date: "2026-12-20", severity: "high" }),
  run({ run_id: id(3), case_id: "DEMO-003", status: "manual_review", submitted_by: "U-BIZ-01", required_by_date: "2026-12-08", severity: "critical" }),
  run({ run_id: id(4), case_id: "DEMO-004", status: "completed", submitted_by: "U-BIZ-01", required_by_date: "2026-12-10" }),
  run({ run_id: id(5), case_id: null, status: "failed", severity: null, affected_supplier_id: null, affected_supplier_name: null, required_by_date: null, submitted_by: "U-CMP-02" }),
];

const DETAILS: Record<string, Record<string, unknown>> = {
  [id(1)]: { pending_action: { kind: "manager_approval", allowed_actions: ["approve"], feasible_scenario_ids: ["s1", "s2", "s3"] } },
  [id(2)]: { pending_action: { kind: "manual_review", allowed_actions: ["close"], reason_code: "stale_source" } },
  [id(3)]: { pending_action: { kind: "manual_review", allowed_actions: ["close"], reason_code: "insufficient_feasible_scenarios" } },
  [id(4)]: { report_available: true, selected_scenario_id: "s1" },
};

const HISTORIES: Record<string, Record<string, unknown>> = {
  [id(2)]: { consultations: [
    { review_seq: 1, consulted_user_id: "U-EXP-01", recorded_by: "U-MGR-01", notes: "Policy v3 still applies to Caldera.", consulted_at: "2026-11-24T10:04:00Z" },
    { review_seq: 1, consulted_user_id: "U-EXP-99", recorded_by: "U-MGR-01", notes: "Another expert's advice.", consulted_at: "2026-11-24T10:05:00Z" },
  ] },
  [id(4)]: { decisions: [{ decision_seq: 1, kind: "approval", decision: "approve", actor_id: "U-MGR-01", rationale: "Lowest cost, on time.", decided_at: "2026-11-23T09:20:00Z" }] },
};

function handler(c: Call) {
  const m = c.path.match(/^\/runs\/([^/?]+)(\/history)?$/);
  if (!m) return undefined;
  const r = RUNS.find((x) => x.run_id === m[1]);
  if (!r) return undefined;
  if (m[2]) return json(200, { run: r, node_events: [], errors: [], generation_budgets: [], generation_attempts: [], decisions: [], review_cases: [], consultations: [], ...(HISTORIES[r.run_id] ?? {}) });
  return json(200, runDetail({ ...r, ...(DETAILS[r.run_id] ?? {}) }));
}

function renderAs(userId: string, runs: unknown[] = RUNS, h: (c: Call) => ReturnType<typeof json> | undefined = handler) {
  sessionStorage.setItem("nexus.identity", userId);
  mockBackend(h, { runs });
  window.history.pushState({}, "", "/");
  return render(<App queryClient={makeQueryClient()} />);
}

afterEach(() => vi.unstubAllGlobals());

describe("Supply-Chain Manager dashboard", () => {
  it("leads with decisions, most urgent first (required delivery date, then severity)", async () => {
    renderAs("U-MGR-01");
    const hero = await screen.findByRole("region", { name: "Your next decision" });
    expect(await within(hero).findByText("3 cases need your decision: 1 plan to approve and 2 further reviews.")).toBeInTheDocument();
    expect(within(hero).getByRole("link", { name: /Open DEMO-003/ })).toHaveAttribute("href", `/cases/${id(3)}?tab=decision`);
    const queue = screen.getByRole("list", { name: "Decision queue" });
    const order = within(queue).getAllByRole("link").map((l) => l.textContent ?? "");
    expect(order[0]).toContain("DEMO-003"); // 8 Dec
    expect(order[1]).toContain("DEMO-001"); // 15 Dec
    expect(order[2]).toContain("DEMO-002"); // 20 Dec
    expect(await within(queue).findByText(/3 plans eligible for approval/)).toBeInTheDocument();
    expect(await within(queue).findByText(/A supporting document is out of date/)).toBeInTheDocument();
    const tiles = screen.getByRole("group", { name: "Decision workload" });
    expect(within(tiles).getByRole("link", { name: /1\s*Plans to approve/ })).toBeInTheDocument();
    expect(within(tiles).getByRole("link", { name: /2\s*Further reviews/ })).toBeInTheDocument();
    const lanes = screen.getByRole("list", { name: /required delivery date/ });
    expect(within(lanes).getAllByRole("listitem")).toHaveLength(3);
  });

  it("compares the most urgent approval case's plans from the backend, in comparison-rank order, without choosing one", async () => {
    const check = (sid: string, k: string, passed: boolean) => ({ scenario_id: sid, check: k, passed, observed: "", threshold: "", violations: [] });
    const sc = (sid: string, title: string, cost: number, date: string, risk: number, ok: boolean) => ({
      scenario_id: sid, validation_status: ok ? "feasible" : "infeasible", evidence_supported: ok, total_cost_cents: cost, latest_delivery_date: date, risk_score: risk,
      lead_time_days: 9, proposal: { title }, evidence_checks: [],
      checks: ["stock", "lead_time", "spend_limit", "supplier_allowlist"].map((k) => check(sid, k, ok || k !== "spend_limit")) });
    renderAs("U-MGR-01", RUNS, (c) => {
      if (c.path === `/runs/${id(1)}`) return json(200, runDetail({ ...(RUNS[0] as object),
        pending_action: { kind: "manager_approval", allowed_actions: ["approve"], feasible_scenario_ids: ["s1", "s2"] },
        case: { approved_spend_limit_cents: 5_000_000 }, comparison: { ranking: [{ scenario_id: "s2", rank: 1 }, { scenario_id: "s1", rank: 2 }] },
        scenarios: [sc("s1", "Air for Brighton", 4_150_000, "2026-12-12", 1.6, true), sc("s2", "Road for Caldera", 4_300_000, "2026-12-10", 1.7, true),
          sc("s3", "All by air", 6_200_000, "2026-12-05", 1.2, false)] }));
      return handler(c);
    });
    const plans = await screen.findByRole("list", { name: "Plans for DEMO-001" });
    const rows = within(plans).getAllByRole("listitem").filter((li) => li.parentElement === plans);
    expect(rows.map((r) => r.textContent)).toEqual([expect.stringContaining("Road for Caldera"), expect.stringContaining("Air for Brighton")]);
    expect(within(rows[0]!).getByText("Comparison rank 1")).toBeInTheDocument();
    expect(within(rows[1]!).getByText("$41,500")).toBeInTheDocument();
    expect(screen.getByText(/2 of 3 plans eligible/)).toBeInTheDocument();
    expect(screen.getByText(/NEXUS does not choose a plan/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Open decision/ })).toHaveAttribute("href", `/cases/${id(1)}?tab=decision`);
    await userEvent.setup().click(screen.getByRole("button", { name: "All drafted" }));
    expect(within(plans).getByText("All by air")).toBeInTheDocument();
    expect(within(plans).getByText("Not eligible")).toBeInTheDocument();
  });

  it("shows the manager's own recorded decisions", async () => {
    renderAs("U-MGR-01");
    expect(await screen.findByText(/Lowest cost, on time/)).toBeInTheDocument();
  });
});

describe("Business User dashboard", () => {
  it("shows only their own submissions and says nothing is needed from them", async () => {
    renderAs("U-BIZ-01");
    const hero = await screen.findByRole("region", { name: "What you need to do" });
    expect(await within(hero).findByText("Nothing needs your action right now.")).toBeInTheDocument();
    expect(within(hero).getByRole("link", { name: /Report a disruption/ })).toHaveAttribute("href", "/cases/new");
    const tiles = screen.getByRole("group", { name: "Your reports at a glance" });
    expect(within(tiles).getByRole("link", { name: /3\s*Reported by you/ })).toHaveAttribute("href", "/cases?view=all&mine=1");
    expect(within(tiles).getByRole("link", { name: /2\s*With a manager/ })).toBeInTheDocument();
    expect(within(tiles).getByRole("link", { name: /1\s*Resolved/ })).toBeInTheDocument();
    const list = screen.getByRole("list", { name: "Your cases" });
    // each case shows its progress through the four phases, from the backend status
    expect(within(list).getByRole("list", { name: "DEMO-001 progress: Decision" })).toBeInTheDocument();
    expect(within(list).queryByText("DEMO-002")).not.toBeInTheDocument(); // submitted by the manager
    expect(await within(list).findByText(/Next: a Supply-Chain Manager chooses a plan/)).toBeInTheDocument();
    expect(await within(list).findByText(/Plan approved · final report ready/)).toBeInTheDocument();
    expect(screen.queryByRole("list", { name: "Decision queue" })).not.toBeInTheDocument();
  });

  it("asks them to act only when a report could not be processed", async () => {
    renderAs("U-BIZ-01", [...RUNS, run({ run_id: id(6), case_id: null, status: "failed", submitted_by: "U-BIZ-01" })]);
    expect(await screen.findByText("1 of your reports could not be processed.")).toBeInTheDocument();
  });
});

describe("Domain Expert dashboard", () => {
  it("lists only consultations actually recorded with this expert and never claims incoming requests", async () => {
    renderAs("U-EXP-01");
    const hero = await screen.findByRole("region", { name: "Your consultations" });
    expect(await within(hero).findByText("1 consultation has been recorded with you.")).toBeInTheDocument();
    fireEvent.click(within(hero).getByRole("button", { name: "More information: Your consultations" }));
    expect(screen.getByRole("note", { name: "Your consultations" })).toHaveTextContent("Only consultations a manager records in NEXUS appear here.");
    expect(screen.getByText(/Policy v3 still applies to Caldera/)).toBeInTheDocument();
    expect(screen.queryByText(/Another expert's advice/)).not.toBeInTheDocument();
    expect(within(hero).getByRole("link", { name: /Check documents/ })).toHaveAttribute("href", "/knowledge");
    expect(await screen.findByText("Stale: review overdue")).toBeInTheDocument(); // SOP-DISR-001 from the backend sources
    expect(screen.queryByRole("link", { name: /Report a disruption|Review and decide/ })).not.toBeInTheDocument();
  });

  it("says plainly when nothing has been recorded", async () => {
    renderAs("U-EXP-01", RUNS, (c) => (c.path.endsWith("/history") ? undefined : handler(c)));
    expect(await screen.findByText("No consultation has been recorded with you yet.")).toBeInTheDocument();
  });
});

describe("Compliance Reviewer dashboard", () => {
  it("routes to recorded decisions, final reports and the audit trail, with no actions", async () => {
    renderAs("U-CMP-01");
    const hero = await screen.findByRole("region", { name: "Read-only audit access" });
    expect(await within(hero).findByText("1 decision recorded · 1 plan approved.")).toBeInTheDocument();
    expect(within(hero).getByRole("link", { name: /Open audit trail/ })).toHaveAttribute("href", "/activity");
    expect(screen.getByText(/By Supply-Chain Manager A/)).toBeInTheDocument();
    const tiles = screen.getByRole("group", { name: "Audit records" });
    expect(within(tiles).getByText("Decisions recorded").previousSibling).toHaveTextContent("1");
    expect(within(tiles).getByText("Plans approved").previousSibling).toHaveTextContent("1");
    expect(screen.getByRole("img", { name: /Recorded decisions by type\. Approvals: 1/ })).toBeInTheDocument();
    expect(await screen.findByRole("link", { name: "Open report" })).toHaveAttribute("href", `/cases/${id(4)}?tab=report`);
    expect(screen.queryByRole("link", { name: /Report a disruption|Review and decide/ })).not.toBeInTheDocument();
  });
});

describe("Administrator dashboard", () => {
  it("leads with platform readiness in plain words; technical values stay collapsed", async () => {
    renderAs("U-ADM-01");
    const hero = await screen.findByRole("region", { name: "Platform readiness" });
    expect(await within(hero).findByText("All required services are ready.")).toBeInTheDocument();
    expect(within(hero).getByRole("link", { name: /Open System Health/ })).toHaveAttribute("href", "/system");
    const services = screen.getByRole("list", { name: "Service health" });
    expect(within(services).getByText("Plan-drafting service")).toBeInTheDocument();
    expect(within(services).getAllByText("Ready").length).toBeGreaterThan(0);
    expect(await screen.findByRole("img", { name: /Cases by status\. Awaiting manager approval: 1, Needs further review: 2, Could not be processed: 1, Plan approved: 1/ })).toBeInTheDocument();
    expect(screen.getByText("Technical details").closest("details")!.open).toBe(false);
    expect(screen.queryByRole("list", { name: "Decision queue" })).not.toBeInTheDocument();
  });
});

describe("dashboards differ by role", () => {
  it.each([
    ["U-BIZ-01", "What you need to do", /Report a disruption/],
    ["U-MGR-01", "Your next decision", /Open DEMO-003/],
    ["U-EXP-01", "Your consultations", /Check documents/],
    ["U-CMP-01", "Read-only audit access", /Open audit trail/],
    ["U-ADM-01", "Platform readiness", /Open System Health/],
  ])("%s gets its own focus and primary action", async (user, heroLabel, primary) => {
    renderAs(user);
    const hero = await screen.findByRole("region", { name: heroLabel });
    const first = await within(hero).findByRole("link", { name: primary });
    expect(within(hero).getAllByRole("link")[0]).toBe(first); // the primary action comes first
  });
});

describe("empty and error states", () => {
  it("shows no invented figures for an empty dataset", async () => {
    renderAs("U-MGR-01", []);
    expect(await screen.findByText("No decisions are waiting for you.")).toBeInTheDocument();
    expect(screen.getByText("Nothing to decide")).toBeInTheDocument();
  });

  it("shows a retryable error when cases cannot be loaded", { timeout: 15000 }, async () => {
    renderAs("U-BIZ-01", [], (call) => (call.path.startsWith("/runs?limit") ? json(503, { error_code: "server_error", message: "database unavailable" }) : undefined));
    expect(await screen.findByText("Cases could not be loaded", {}, { timeout: 9000 })).toBeInTheDocument();
  });
});
