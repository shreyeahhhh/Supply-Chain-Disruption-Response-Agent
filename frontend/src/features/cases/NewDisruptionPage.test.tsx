import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App, makeQueryClient } from "@/app/App";
import { json, mockBackend, run } from "@/test/mockBackend";
import { buildSignal, validate } from "./NewDisruptionPage";

const VALID = {
  case_id: "CASE-UI-001", disruption_type: "supplier_plant_shutdown", affected_supplier_id: "SUP-AURORA",
  affected_item_id: "ITEM-VALVE-200", affected_supplier_remaining_capacity: "0", severity: "high",
  signal_date: "2026-12-01", required_by_date: "2026-12-15", required_demand_units: "1000",
  approved_spend_limit: "250000", description: "",
};

afterEach(() => vi.unstubAllGlobals());

describe("validate", () => {
  it("accepts a complete signal", () => {
    expect(validate(VALID)).toEqual({});
  });
  it("flags each invalid field", () => {
    const e = validate({ ...VALID, case_id: "bad id!", affected_supplier_id: "", required_by_date: "2026-11-30",
      required_demand_units: "0", approved_spend_limit: "12.345", affected_supplier_remaining_capacity: "-1" });
    expect(Object.keys(e).sort()).toEqual(["affected_supplier_id", "affected_supplier_remaining_capacity", "approved_spend_limit",
      "case_id", "required_by_date", "required_demand_units"]);
  });
});

describe("buildSignal", () => {
  it("produces exactly the DisruptionSignal fields with a decimal-string spend limit", () => {
    expect(buildSignal(VALID)).toEqual({
      schema_version: "1.0", case_id: "CASE-UI-001", disruption_type: "supplier_plant_shutdown",
      affected_supplier_id: "SUP-AURORA", affected_item_id: "ITEM-VALVE-200", affected_supplier_remaining_capacity: 0,
      severity: "high", signal_date: "2026-12-01", required_by_date: "2026-12-15", required_demand_units: 1000,
      approved_spend_limit: "250000.00",
    });
  });
  it("includes a trimmed description only when given", () => {
    expect(buildSignal({ ...VALID, description: "  Fire at plant  " }).description).toBe("Fire at plant");
  });
});

describe("New disruption page", () => {
  const REFERENCE = {
    suppliers: [
      { supplier_id: "SUP-AURORA", name: "Aurora Precision Valves (synthetic)", allowlist_status: "approved", lead_time_days: 21,
        capacity_units: 1200, unit_price_cents: 18500, risk_rating: 2, contract_ref: "CTR-AURORA-2026" },
      { supplier_id: "SUP-BOREAL", name: "Boreal Flow (synthetic)", allowlist_status: "approved", lead_time_days: 9,
        capacity_units: 600, unit_price_cents: 21000, risk_rating: 3, contract_ref: null },
    ],
    inventory_items: [{ item_id: "ITEM-VALVE-200", description: "Industrial control valve (synthetic)", stock_on_hand: 150,
      reorder_level: 200, demand_units: 1000 }],
    logistics_options: [],
  };


  it("uploads the signal as a JSON file to POST /cases and opens the new case", async () => {
    const created = run({ run_id: "b0000000-0000-4000-8000-000000000001", case_id: "CASE-UI-001", status: "awaiting_approval" });
    sessionStorage.setItem("nexus.identity", "U-BIZ-01");
    mockBackend((call) => {
      if (call.path === "/reference") return json(200, REFERENCE);
      if (call.path === "/cases" && call.method === "POST") return json(201, { run_id: created.run_id, status: "awaiting_approval",
        pending_action: null, case_id: "CASE-UI-001", current_node: "manager_approval" });
      return undefined;
    }, { runs: [created] });
    const fetchMock = globalThis.fetch as unknown as ReturnType<typeof vi.fn>;
    window.history.pushState({}, "", "/cases/new");
    render(<App queryClient={makeQueryClient()} />);
    const user = userEvent.setup();

    await user.type(await screen.findByLabelText(/Case ID/), "CASE-UI-001");
    await user.selectOptions(await screen.findByRole("combobox", { name: /Affected supplier/ }), "SUP-AURORA");
    await user.selectOptions(screen.getByRole("combobox", { name: /Affected item/ }), "ITEM-VALVE-200");
    fireEvent.change(screen.getByLabelText(/Signal date/), { target: { value: "2026-12-01" } });
    fireEvent.change(screen.getByLabelText(/Required by/), { target: { value: "2026-12-15" } });
    await user.type(screen.getByLabelText(/Required demand/), "1000");
    await user.type(screen.getByLabelText(/spend limit/i), "250000");
    await user.click(screen.getByRole("button", { name: /Submit disruption/ }));

    await waitFor(() => expect(fetchMock.mock.calls.some(([u, i]) => String(u).endsWith("/cases") && i?.method === "POST")).toBe(true));
    const [, init] = fetchMock.mock.calls.find(([u, i]) => String(u).endsWith("/cases") && i?.method === "POST")!;
    const file = (init!.body as FormData).get("file") as File;
    const uploaded = JSON.parse(await file.text()) as Record<string, unknown>;
    expect(file.name).toBe("CASE-UI-001.json");
    expect(uploaded).toMatchObject({ schema_version: "1.0", case_id: "CASE-UI-001", approved_spend_limit: "250000.00", required_demand_units: 1000 });
    expect(await screen.findByRole("heading", { name: "CASE-UI-001" })).toBeInTheDocument();
  });
});
