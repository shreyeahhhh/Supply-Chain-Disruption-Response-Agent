import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App, makeQueryClient } from "@/app/App";
import { json, mockBackend, run, runDetail, type Call } from "@/test/mockBackend";
import { buildSignal, validate } from "./NewDisruptionPage";

const VALID = {
  case_id: "CASE-UI-001", disruption_type: "Supplier plant shutdown", affected_supplier_id: "SUP-AURORA",
  affected_item_id: "ITEM-VALVE-200", affected_supplier_remaining_capacity: "0", severity: "high",
  signal_date: "2026-12-01", required_by_date: "2026-12-15", required_demand_units: "1000",
  approved_spend_limit: "250000", description: "",
};

const REFERENCE = {
  suppliers: [
    { supplier_id: "SUP-AURORA", name: "Aurora Precision Valves (synthetic)", allowlist_status: "approved", lead_time_days: 21,
      capacity_units: 1200, unit_price_cents: 18500, risk_rating: 2, contract_ref: "CTR-AURORA-2026" },
    { supplier_id: "SUP-BOREAL", name: "Boreal Flow (synthetic)", allowlist_status: "approved", lead_time_days: 9,
      capacity_units: 600, unit_price_cents: 21000, risk_rating: 3, contract_ref: null },
  ],
  inventory_items: [{ item_id: "ITEM-VALVE-200", description: "Industrial control valve (synthetic)", stock_on_hand: 150, reorder_level: 50, demand_units: 1000 }],
  logistics_options: [],
};

const CREATED = run({ run_id: "b0000000-0000-4000-8000-000000000001", case_id: "CASE-UI-001", status: "awaiting_approval", submitted_by: "U-BIZ-01" });
type Res = ReturnType<typeof json>;

afterEach(() => vi.unstubAllGlobals());

describe("validate", () => {
  it("accepts a complete report", () => {
    expect(validate(VALID)).toEqual({});
  });
  it("flags each invalid field with an instruction", () => {
    const e = validate({ ...VALID, case_id: "bad id!", affected_supplier_id: "", required_by_date: "2026-11-30",
      required_demand_units: "0", approved_spend_limit: "12.345", affected_supplier_remaining_capacity: "-1" });
    expect(Object.keys(e).sort()).toEqual(["affected_supplier_id", "affected_supplier_remaining_capacity", "approved_spend_limit",
      "case_id", "required_by_date", "required_demand_units"]);
    expect(e.required_by_date).toMatch(/cannot be before the date you learned/);
  });
});

describe("buildSignal", () => {
  it("produces exactly the DisruptionSignal fields with a decimal-string spend limit", () => {
    expect(buildSignal(VALID)).toEqual({
      schema_version: "1.0", case_id: "CASE-UI-001", disruption_type: "Supplier plant shutdown",
      affected_supplier_id: "SUP-AURORA", affected_item_id: "ITEM-VALVE-200", affected_supplier_remaining_capacity: 0,
      severity: "high", signal_date: "2026-12-01", required_by_date: "2026-12-15", required_demand_units: 1000,
      approved_spend_limit: "250000.00",
    });
  });
  it("includes a trimmed description only when given", () => {
    expect(buildSignal({ ...VALID, description: "  Fire at plant  " }).description).toBe("Fire at plant");
  });
});

function start(handler: (c: Call) => Res | undefined | Promise<Res | undefined>) {
  sessionStorage.setItem("nexus.identity", "U-BIZ-01");
  const backend = mockBackend(async (c) => (c.path === "/reference" ? json(200, REFERENCE) : handler(c)), { runs: [CREATED] });
  window.history.pushState({}, "", "/cases/new");
  render(<App queryClient={makeQueryClient()} />);
  return { ...backend, user: userEvent.setup() };
}

async function fillAll(user: ReturnType<typeof userEvent.setup>) {
  await user.click(await screen.findByRole("button", { name: "Supplier plant shutdown" }));
  await user.selectOptions(screen.getByRole("combobox", { name: /Affected supplier/ }), "SUP-AURORA");
  await user.selectOptions(screen.getByRole("combobox", { name: /Affected item/ }), "ITEM-VALVE-200");
  await user.click(screen.getByRole("radio", { name: /High/ }));
  await user.click(screen.getByRole("button", { name: /Continue to what you need/ }));
  await user.type(await screen.findByLabelText(/Quantity needed/), "1000");
  fireEvent.change(screen.getByLabelText(/Date you learned about it/), { target: { value: "2026-12-01" } });
  fireEvent.change(screen.getByLabelText(/Required delivery date/), { target: { value: "2026-12-15" } });
  await user.click(screen.getByRole("button", { name: /Continue to budget and reference/ }));
  await user.type(await screen.findByLabelText(/Approved spend limit/), "250000");
  await user.type(screen.getByLabelText(/Case reference/), "CASE-UI-001");
  await user.click(screen.getByRole("button", { name: /Continue to review/ }));
}

describe("Report a disruption", () => {
  it("guides through the steps, blocks a step with inline instructions and keeps entries", async () => {
    const { user } = start(() => undefined);
    expect(await screen.findByRole("heading", { name: "What happened?" })).toBeInTheDocument();
    expect(screen.getByText("Step 1 of 4")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Continue to what you need/ }));
    expect(screen.getByRole("heading", { name: "What happened?" })).toBeInTheDocument(); // not advanced
    expect(screen.getByText(/Choose the supplier affected by the disruption/)).toBeInTheDocument();
    expect(screen.getByText(/Choose how severe the disruption is/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Port closure" }));
    expect(screen.getByLabelText(/Type of disruption/)).toHaveValue("Port closure");
    await user.selectOptions(screen.getByRole("combobox", { name: /Affected supplier/ }), "SUP-AURORA");
    expect(screen.getByText(/Normally it can supply 1,200 units/)).toBeInTheDocument();
    await user.selectOptions(screen.getByRole("combobox", { name: /Affected item/ }), "ITEM-VALVE-200");
    await user.click(screen.getByRole("radio", { name: /Critical/ }));
    await user.click(screen.getByRole("button", { name: /Continue to what you need/ }));
    expect(await screen.findByRole("heading", { name: "What do you need?" })).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Back" }));
    expect(screen.getByLabelText(/Type of disruption/)).toHaveValue("Port closure"); // preserved
    expect(screen.getByRole("radio", { name: /Critical/ })).toBeChecked();
  });

  it("shows a review, submits the exact signal once and opens the created case with a confirmation", async () => {
    let release!: () => void;
    const held = new Promise<void>((r) => { release = r; });
    const { calls, fetchMock, user } = start(async (c) => {
      if (c.path === "/cases" && c.method === "POST") {
        await held;
        return json(201, { run_id: CREATED.run_id, status: "awaiting_approval", pending_action: null, case_id: "CASE-UI-001", current_node: "manager_approval" });
      }
      if (c.path.startsWith("/runs?") && c.path.includes("case_id=")) return json(200, []); // not visible yet
      if (c.path === `/runs/${CREATED.run_id}`) return json(200, runDetail(CREATED));
      return undefined;
    });
    await fillAll(user);
    const review = await screen.findByRole("region", { name: "What happened" });
    expect(within(review).getByText("Aurora Precision Valves (SUP-AURORA)")).toBeInTheDocument();
    expect(within(screen.getByRole("region", { name: "Budget and reference" })).getByText("$250,000")).toBeInTheDocument();

    await user.dblClick(screen.getByRole("button", { name: /Submit disruption report/ }));
    // loading state while the real request is open: the form is replaced by the progress view
    expect(await screen.findByRole("heading", { name: "Submitting CASE-UI-001" })).toBeInTheDocument();
    expect(screen.getByText("Sending your report to NEXUS…")).toBeInTheDocument();
    release();
    expect(await screen.findByText("Your disruption report was submitted")).toBeInTheDocument();
    expect(window.location.search).toContain("submitted=1");
    expect(calls.filter((c) => c.path === "/cases" && c.method === "POST")).toHaveLength(1); // no double submission
    const [, init] = fetchMock.mock.calls.find(([u, i]) => String(u).endsWith("/cases") && i?.method === "POST")!;
    const file = (init!.body as FormData).get("file") as File;
    expect(file.name).toBe("CASE-UI-001.json");
    expect(JSON.parse(await file.text())).toEqual(buildSignal(VALID));
  });

  it("shows the backend's recorded progress while the request is running", async () => {
    let release!: () => void;
    const held = new Promise<void>((r) => { release = r; });
    const running = { ...CREATED, status: "in_progress", current_node: "policy_retrieval", created_at: new Date(Date.now() + 1000).toISOString() };
    const ev = (step: number, node: string, status: string) => ({ step, node, status, route: status === "succeeded" ? "ok" : null, detail: null, started_at: running.created_at, finished_at: running.created_at });
    const { user } = start(async (c) => {
      if (c.path === "/cases" && c.method === "POST") { await held; return json(201, { run_id: CREATED.run_id, status: "awaiting_approval", pending_action: null, case_id: "CASE-UI-001", current_node: null }); }
      if (c.path.startsWith("/runs?") && c.path.includes("case_id=CASE-UI-001")) return json(200, [running]);
      if (c.path === `/runs/${CREATED.run_id}/history`) return json(200, { run: running, errors: [], generation_budgets: [], generation_attempts: [], decisions: [], review_cases: [], consultations: [],
        node_events: [ev(1, "signal_intake", "succeeded"), ev(2, "supplier_context", "succeeded"), ev(3, "policy_retrieval", "started")] });
      return undefined;
    });
    await fillAll(user);
    await user.click(await screen.findByRole("button", { name: /Submit disruption report/ }));
    expect(await screen.findByText("Working on it: find supporting documents", {}, { timeout: 4000 })).toBeInTheDocument();
    const steps = screen.getByRole("status").querySelector("ol") as HTMLElement;
    expect(await within(steps).findAllByText("Done")).toHaveLength(2);
    expect(within(steps).getByText("In progress")).toBeInTheDocument();
    release();
  });

  it("during an automatic redraft, later steps are shown as done for the earlier draft, not as done", async () => {
    let release!: () => void;
    const held = new Promise<void>((r) => { release = r; });
    const running = { ...CREATED, status: "in_progress", current_node: "scenario_generation", created_at: new Date(Date.now() + 1000).toISOString() };
    const ev = (step: number, node: string, status: string, route: string | null = null) => ({ step, node, status, route, detail: null, started_at: running.created_at, finished_at: running.created_at });
    const { user } = start(async (c) => {
      if (c.path === "/cases" && c.method === "POST") { await held; return json(201, { run_id: CREATED.run_id, status: "awaiting_approval", pending_action: null, case_id: "CASE-UI-001", current_node: null }); }
      if (c.path.startsWith("/runs?") && c.path.includes("case_id=CASE-UI-001")) return json(200, [running]);
      if (c.path === `/runs/${CREATED.run_id}/history`) return json(200, { run: running, errors: [], generation_budgets: [], generation_attempts: [], decisions: [], review_cases: [], consultations: [],
        node_events: [ev(1, "signal_intake", "succeeded", "ok"), ev(2, "supplier_context", "succeeded", "ok"), ev(3, "policy_retrieval", "succeeded", "ok"),
          ev(4, "scenario_generation", "succeeded", "ok"), ev(5, "constraint_validation", "succeeded", "regenerate"), ev(6, "scenario_generation", "started")] });
      return undefined;
    });
    await fillAll(user);
    await user.click(await screen.findByRole("button", { name: /Submit disruption report/ }));
    expect(await screen.findByText("In progress (new draft)", {}, { timeout: 4000 })).toBeInTheDocument();
    expect(screen.getByText("Done for an earlier draft")).toBeInTheDocument();
    release();
  });

  it("keeps the entries and explains a rejection by the backend", async () => {
    const { user } = start((c) => (c.path === "/cases" && c.method === "POST"
      ? json(422, { error_code: "invalid_input", message: "affected_supplier_id SUP-AURORA is not a known supplier", details: [{ code: "UNKNOWN_SUPPLIER" }], run_id: "f0000000-0000-4000-8000-000000000009" })
      : undefined));
    await fillAll(user);
    await user.click(await screen.findByRole("button", { name: /Submit disruption report/ }));
    expect(await screen.findByText("NEXUS could not accept this report")).toBeInTheDocument();
    expect(screen.getByText(/not a known supplier \(UNKNOWN_SUPPLIER\)/)).toBeInTheDocument();
    expect(screen.getByText(/Your entries are kept/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "See the recorded attempt" })).toHaveAttribute("href", "/cases/f0000000-0000-4000-8000-000000000009");
    expect(within(screen.getByRole("region", { name: "Budget and reference" })).getByText("CASE-UI-001")).toBeInTheDocument();
  });

  it("explains a duplicate case reference and links to the existing case", async () => {
    const { user } = start((c) => (c.path === "/cases" && c.method === "POST"
      ? json(409, { error_code: "duplicate_case_reference", message: "case reference 'CASE-UI-001' already has a run that is awaiting approval; open that case, or submit with a new case reference.",
        details: [{ code: "DUPLICATE_CASE_REFERENCE", field: "case_id", existing_status: "awaiting_approval" }], run_id: "f0000000-0000-4000-8000-000000000011" })
      : undefined));
    await fillAll(user);
    await user.click(await screen.findByRole("button", { name: /Submit disruption report/ }));
    expect(await screen.findByText("This case reference is already in use")).toBeInTheDocument();
    expect(screen.getByText(/No new case was created/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Open the existing case" })).toHaveAttribute("href", "/cases/f0000000-0000-4000-8000-000000000011");
    expect(within(screen.getByRole("region", { name: "Budget and reference" })).getByText("CASE-UI-001")).toBeInTheDocument();
  });

  it("explains a backend error and keeps the entries", { timeout: 15000 }, async () => {
    const { user } = start((c) => (c.path === "/cases" && c.method === "POST" ? json(503, { error_code: "unavailable", message: "the service is starting" }) : undefined));
    await fillAll(user);
    await user.click(await screen.findByRole("button", { name: /Submit disruption report/ }));
    expect(await screen.findByText("The report was not submitted")).toBeInTheDocument();
    expect(screen.getByText(/Try again in a moment/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Submit disruption report/ })).toBeEnabled();
  });

  it("offers JSON upload as a secondary option", async () => {
    const { calls, user } = start((c) => (c.path === "/cases" && c.method === "POST"
      ? json(201, { run_id: CREATED.run_id, status: "awaiting_approval", pending_action: null, case_id: "CASE-UI-001", current_node: null })
      : c.path === `/runs/${CREATED.run_id}` ? json(200, runDetail(CREATED)) : undefined));
    await user.click(await screen.findByRole("button", { name: /Upload a signal file/ }));
    const submit = screen.getByRole("button", { name: /Submit signal file/ });
    expect(submit).toBeDisabled();
    const input = document.querySelector('input[type="file"]') as HTMLInputElement;
    await user.upload(input, new File([JSON.stringify(buildSignal(VALID))], "CASE-UI-001.json", { type: "application/json" }));
    await user.click(screen.getByRole("button", { name: /Submit signal file/ }));
    await waitFor(() => expect(calls.some((c) => c.path === "/cases" && c.method === "POST")).toBe(true));
  });
});
