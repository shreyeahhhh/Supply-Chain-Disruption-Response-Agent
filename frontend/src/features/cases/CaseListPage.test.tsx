import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App, makeQueryClient } from "@/app/App";
import { json, mockBackend, run, runDetail } from "@/test/mockBackend";

const id = (n: number) => `d0000000-0000-4000-8000-${String(n).padStart(12, "0")}`;
const RUNS = [
  run({ run_id: id(1), case_id: "DEMO-001", status: "awaiting_approval", submitted_by: "U-BIZ-01" }),
  run({ run_id: id(2), case_id: "DEMO-002", status: "manual_review", severity: "critical", affected_supplier_id: "SUP-BOREAL",
    affected_supplier_name: "Boreal Flow (synthetic)", submitted_by: "U-MGR-01" }),
  run({ run_id: id(3), case_id: "DEMO-003", status: "completed", severity: "medium", submitted_by: "U-BIZ-01" }),
  // 13 more completed cases so the list paginates at 12 per page
  ...Array.from({ length: 13 }, (_, i) => run({ run_id: id(10 + i), case_id: `HIST-${String(i + 1).padStart(2, "0")}`, status: "completed", submitted_by: "U-BIZ-01" })),
];

function renderAt(path: string, userId = "U-MGR-01", handler?: Parameters<typeof mockBackend>[0]) {
  sessionStorage.setItem("nexus.identity", userId);
  const backend = mockBackend(handler, { runs: RUNS });
  window.history.pushState({}, "", path);
  render(<App queryClient={makeQueryClient()} />);
  return backend;
}

afterEach(() => vi.unstubAllGlobals());

describe("Disruption case register", () => {
  it("opens managers on the cases needing a decision, with counts for every view", async () => {
    renderAt("/cases");
    const tabs = await screen.findByRole("tablist", { name: "Case views" });
    await waitFor(() => expect(within(tabs).getByRole("tab", { name: /Needs a decision/ })).toHaveTextContent("2"));
    expect(within(tabs).getByRole("tab", { name: /Needs a decision/ })).toHaveAttribute("aria-selected", "true");
    expect(within(tabs).getByRole("tab", { name: /Finished/ })).toHaveTextContent("14");
    expect(within(tabs).getByRole("tab", { name: /All cases/ })).toHaveTextContent("16");
    const table = screen.getByRole("table");
    expect(within(table).getAllByRole("row")).toHaveLength(3); // header + 2
    expect(within(table).getByText("Waiting for a Supply-Chain Manager to choose a plan")).toBeInTheDocument();
    expect(within(table).getByText("Waiting for a Supply-Chain Manager to review")).toBeInTheDocument();
    expect(within(table).queryByText("DEMO-003")).not.toBeInTheDocument();
  });

  it("switches views, paginates, and filters by search and severity", async () => {
    renderAt("/cases");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("tab", { name: /All cases/ }));
    expect(within(screen.getByRole("table")).getAllByRole("row")).toHaveLength(13); // header + 12 per page
    await user.click(screen.getByRole("button", { name: "Next page" }));
    await waitFor(() => expect(within(screen.getByRole("table")).getAllByRole("row")).toHaveLength(5));

    await user.type(screen.getByRole("searchbox", { name: "Search cases" }), "boreal");
    expect(await screen.findByText("1 case shown")).toBeInTheDocument();
    expect(within(screen.getByRole("table")).getByText("DEMO-002")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Clear filters" }));

    await user.selectOptions(screen.getByRole("combobox", { name: "Severity" }), "critical");
    expect(await screen.findByText("1 case shown")).toBeInTheDocument();
  });

  it("reads filters from the URL, including a removable status filter and the submitter's own cases", async () => {
    renderAt("/cases?status=completed");
    const user = userEvent.setup();
    expect(await screen.findByText("14 cases shown")).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /All cases/ })).toHaveAttribute("aria-selected", "true");
    await user.click(screen.getByRole("button", { name: "Remove status filter" }));
    await waitFor(() => expect(screen.queryByText(/Status: /)).not.toBeInTheDocument());
  });

  it("filters a Business User's register to the cases submitted by them", async () => {
    renderAt("/cases?mine=1", "U-BIZ-01");
    expect(await screen.findByText("15 cases shown")).toBeInTheDocument(); // DEMO-002 was submitted by the manager
    expect(screen.getByRole("tab", { name: /All cases/ })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("checkbox", { name: /Submitted by you/ })).toBeChecked();
    expect(screen.getByRole("link", { name: /Report a disruption/ })).toHaveAttribute("href", "/cases/new");
  });

  it("opens the case workspace from a row", async () => {
    renderAt("/cases", "U-MGR-01", (c) => c.path === `/runs/${id(2)}` ? json(200, runDetail(RUNS[1] as Record<string, unknown>)) : undefined);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("row", { name: "Open DEMO-002" }));
    expect(await screen.findByRole("heading", { name: "DEMO-002" })).toBeInTheDocument();
  });

  it("only submitters see the Report a disruption action", async () => {
    renderAt("/cases", "U-CMP-01");
    await screen.findByRole("table");
    expect(screen.queryByRole("link", { name: /Report a disruption/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("checkbox", { name: /Submitted by you/ })).not.toBeInTheDocument();
  });
});

describe("Decisions page", () => {
  it("lists every waiting case in one list, most urgent first, with the backend reason, and filters by type", async () => {
    renderAt("/approvals", "U-MGR-01", (c) => {
      if (c.path === `/runs/${id(1)}`) return json(200, runDetail({ ...(RUNS[0] as object),
        pending_action: { kind: "manager_approval", allowed_actions: ["approve"], feasible_scenario_ids: ["S1", "S2", "S3"] } }));
      if (c.path === `/runs/${id(2)}`) return json(200, runDetail({ ...(RUNS[1] as object),
        pending_action: { kind: "manual_review", allowed_actions: ["close"], reason_code: "stale_source" } }));
      return undefined;
    });
    const list = await screen.findByRole("list", { name: "Decisions waiting" });
    expect(await within(list).findByText(/3 plans eligible for approval/)).toBeInTheDocument();
    expect(await within(list).findByText(/A supporting document is out of date/)).toBeInTheDocument();
    const rows = within(list).getAllByRole("link");
    // same required delivery date: the critical case comes first
    expect(rows[0]).toHaveTextContent("DEMO-002");
    expect(rows[0]).toHaveAttribute("href", `/cases/${id(2)}?tab=decision`);
    expect(rows[1]).toHaveTextContent("DEMO-001");
    expect(screen.queryByText("DEMO-003")).not.toBeInTheDocument();
    await userEvent.setup().click(screen.getByRole("button", { name: /Approve a plan 1/ }));
    expect(within(screen.getByRole("list", { name: "Decisions waiting" })).getAllByRole("link")).toHaveLength(1);
  });

  it("is limited to Supply-Chain Managers", async () => {
    renderAt("/approvals", "U-BIZ-01");
    expect(await screen.findByText(/not available|permission|access/i)).toBeInTheDocument();
  });
});
