import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App, makeQueryClient } from "@/app/App";
import { json, mockBackend, run } from "@/test/mockBackend";

const RUNS = [
  run({ run_id: "a0000000-0000-4000-8000-000000000001", case_id: "DEMO-001", status: "awaiting_approval", submitted_by: "U-BIZ-01" }),
  run({ run_id: "a0000000-0000-4000-8000-000000000002", case_id: "DEMO-002", status: "manual_review", severity: "critical", submitted_by: "U-MGR-01" }),
  run({ run_id: "a0000000-0000-4000-8000-000000000003", case_id: "DEMO-003", status: "completed", submitted_by: "U-BIZ-01" }),
  run({ run_id: "a0000000-0000-4000-8000-000000000004", case_id: null, status: "failed", severity: null, affected_supplier_id: null,
    affected_supplier_name: null, required_by_date: null, submitted_by: "U-BIZ-01" }),
];

function renderAs(userId: string, runs: unknown[] = RUNS, handler?: Parameters<typeof mockBackend>[0]) {
  sessionStorage.setItem("nexus.identity", userId);
  mockBackend(handler, { runs });
  window.history.pushState({}, "", "/");
  return render(<App queryClient={makeQueryClient()} />);
}

afterEach(() => vi.unstubAllGlobals());

describe("Overview", () => {
  it("manager KPIs, decision list and queue come from backend runs", async () => {
    renderAs("U-MGR-01");
    expect(await screen.findByText(/2 cases need your decision/)).toBeInTheDocument();
    const kpis = screen.getByRole("group", { name: "Operational summary" });
    expect(within(kpis).getByRole("button", { name: /Awaiting manager approval\s*1/ })).toBeInTheDocument();
    expect(within(kpis).getByRole("button", { name: /Needs further review\s*1/ })).toBeInTheDocument();
    expect(within(kpis).getByRole("button", { name: /Completed\s*1/ })).toBeInTheDocument();
    expect(screen.getByText("DEMO-001 · awaiting your approval")).toBeInTheDocument();
    const table = screen.getByRole("table", { name: "Disruption cases" });
    // decisions first: awaiting approval, then manual review, then failed, then completed
    const ids = within(table).getAllByRole("row").slice(1).map((r) => r.textContent ?? "");
    expect(ids[0]).toContain("DEMO-001");
    expect(ids[1]).toContain("DEMO-002");
  });

  it("clicking a KPI filters the queue", async () => {
    renderAs("U-MGR-01");
    const user = userEvent.setup();
    const kpis = await screen.findByRole("group", { name: "Operational summary" });
    await user.click(await within(kpis).findByRole("button", { name: /Completed\s*1/ }));
    const table = screen.getByRole("table", { name: "Disruption cases" });
    await waitFor(() => expect(within(table).getAllByRole("row")).toHaveLength(2));
    expect(within(table).getByText("DEMO-003")).toBeInTheDocument();
    expect(within(kpis).getByRole("button", { name: /Completed\s*1/ })).toHaveAttribute("aria-pressed", "true");
  });

  it("business users start with their own submissions", async () => {
    renderAs("U-BIZ-01");
    expect(await screen.findByText(/You have submitted 3 disruptions; 1 still in the workflow/)).toBeInTheDocument();
    const table = screen.getByRole("table", { name: "Disruption cases" });
    expect(within(table).queryByText("DEMO-002")).not.toBeInTheDocument(); // submitted by the manager
    expect(screen.getByRole("checkbox", { name: "My submissions" })).toBeChecked();
    expect(screen.getByRole("link", { name: /New disruption/ })).toBeInTheDocument();
  });

  it("administrators see readiness, not decision actions", async () => {
    renderAs("U-ADM-01");
    expect(await screen.findByText(/All required services are ready/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Platform readiness\s*Ready/ })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /New disruption/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Review queue/ })).not.toBeInTheDocument();
  });

  it("domain experts see knowledge health with stale documents flagged", async () => {
    renderAs("U-EXP-01");
    const kpis = await screen.findByRole("group", { name: "Operational summary" });
    expect(await within(kpis).findByRole("button", { name: /Needs further review\s*1/ })).toBeInTheDocument();
    expect(await screen.findByText("SOP-DISR-001 v1 · not usable as evidence")).toBeInTheDocument();
  });

  it("handles an empty dataset without inventing figures", async () => {
    renderAs("U-MGR-01", []);
    expect(await screen.findByText("No disruption cases yet")).toBeInTheDocument();
    expect(screen.getByText("No workflow activity yet")).toBeInTheDocument();
    expect(screen.getByText("Distributions appear once cases exist.")).toBeInTheDocument();
    expect(screen.getByText("No cases need your decision right now.", { exact: false })).toBeInTheDocument();
    const kpis = screen.getByRole("group", { name: "Operational summary" });
    expect(within(kpis).getAllByText("0")).toHaveLength(4);
  });

  it("shows a retryable error when cases cannot be loaded", { timeout: 15000 }, async () => {
    renderAs("U-MGR-01", [], (call) => (call.path.startsWith("/runs?limit") ? json(503, { error_code: "server_error", message: "database unavailable" }) : undefined));
    // 5xx answers are retried twice with backoff before the error is shown
    expect(await screen.findByText("Cases could not be loaded", {}, { timeout: 9000 })).toBeInTheDocument();
    expect(screen.getByText("database unavailable")).toBeInTheDocument();
  });

  it("opens the case summary from a queue row", async () => {
    renderAs("U-MGR-01");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("row", { name: "Open DEMO-002" }));
    expect(await screen.findByRole("heading", { name: "DEMO-002" })).toBeInTheDocument();
    expect(window.location.pathname).toBe("/cases/a0000000-0000-4000-8000-000000000002");
  });
});
