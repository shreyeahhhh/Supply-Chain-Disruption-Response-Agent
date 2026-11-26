import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App, makeQueryClient } from "@/app/App";
import { json, mockBackend, runDetail, type Call } from "@/test/mockBackend";

const RUN_ID = "c0000000-0000-4000-8000-000000000004";
const SPEND_CHUNK = "IB-test:POL-SUPPLIER-003:v3:s3:c0";

const CASE = { case_id: "CASE-T-004", disruption_type: "supplier_plant_shutdown", affected_supplier_id: "SUP-AURORA",
  affected_item_id: "ITEM-VALVE-200", affected_supplier_remaining_capacity: 0, severity: "high", signal_date: "2026-12-01",
  required_by_date: "2026-12-15", required_demand_units: 1000, approved_spend_limit_cents: 3_000_000, description: "Synthetic." };

const REVIEW = runDetail({
  run_id: RUN_ID, case_id: "CASE-T-004", status: "manual_review", current_node: "manual_review", case: CASE,
  pending_action: { kind: "manual_review", allowed_actions: ["regenerate", "close", "escalate"], review_seq: 1,
    reason_code: "insufficient_feasible_scenarios", detail: { feasible_count: 0 } },
});

function plan(total: number, delivery: string, actions: Array<[string, number, string]>) {
  return { use_on_hand_units: 200, supply_units: 1000, total_cost_cents: total, latest_delivery_date: delivery, risk_score: 2,
    checks: { stock: true, lead_time: true, spend_limit: true, supplier_allowlist: true },
    actions: actions.map(([name, q, mode]) => ({ supplier_id: `SUP-${name.toUpperCase()}`, supplier_name: `${name} (synthetic)`,
      allowlist_status: "approved", quantity: q, logistics_option_id: `LOG-${mode.toUpperCase()}-01`, mode, delivery_date: delivery })) };
}

const ANALYSIS = {
  run_id: RUN_ID, review_seq: 1, analysis_seq: 1, requested_by: "U-MGR-01", created_at: "2026-12-01T10:00:00+00:00",
  assessment_status: "assessed", llm_model: "openai/gpt-oss-120b", index_build_id: "IB-test",
  options: {
    case: { case_id: "CASE-T-004", required_demand_units: 1000, required_by_date: "2026-12-15", approved_spend_limit_cents: 3_000_000,
      signal_date: "2026-12-01", severity: "high", available_on_hand_units: 200 },
    sources: { supplier_ids: ["SUP-BRIGHTON", "SUP-CALDERA"], logistics_option_ids: ["LOG-AIR-01", "LOG-ROAD-01"], on_hand_allowed: true,
      excluded_logistics_option_ids: [] },
    candidates_evaluated: 15, currently_feasible: 0,
    options: [
      { option_id: "OPT-SPEND", kind: "spend_limit", available: true, current: { approved_spend_limit_cents: 3_000_000 },
        required: { approved_spend_limit_cents: 4_150_000, cheapest_compliant_cost_cents: 3_800_000, increase_cents: 1_150_000 },
        plans: [plan(3_800_000, "2026-12-12", [["Brighton", 600, "road"], ["Caldera", 200, "road"]]),
          plan(4_150_000, "2026-12-10", [["Brighton", 600, "road"], ["Caldera", 200, "air"]])], reason: null },
      { option_id: "OPT-DATE", kind: "required_date", available: false, current: { required_by_date: "2026-12-15" }, required: null,
        plans: [], reason: "fewer than two plans meet stock, spend limit and allowlist at any delivery date" },
      { option_id: "OPT-UNAPPROVED", kind: "unapproved_supplier", available: true, current: {}, count: 2,
        required: { suppliers_needed: ["SUP-DUNMORE"] }, reason: null,
        suppliers: [{ supplier_id: "SUP-DUNMORE", name: "Dunmore Valve Works (synthetic)", allowlist_status: "not_approved" }],
        plans: [plan(2_650_000, "2026-12-08", [["Dunmore", 800, "road"]])] },
    ],
  },
  assessment: { validation_errors: [], assessments: [
    { option_id: "OPT-SPEND", policy_status: "requires_new_authorisation", model_status: "requires_new_authorisation", override: null,
      explanation: "The policy says the total must not exceed the approved limit in the disruption notice.",
      citations: [{ chunk_id: SPEND_CHUNK, doc_id: "POL-SUPPLIER-003", doc_name: "Supplier Policy", version: 3, page: 1, section_id: "s3" }] },
    { option_id: "OPT-UNAPPROVED", policy_status: "not_permitted", model_status: "permitted",
      override: "master data marks these suppliers as not approved or suspended; the allowlist check can never pass for them",
      explanation: "Dunmore failed a quality audit and is not on the approved list.",
      citations: [{ chunk_id: SPEND_CHUNK, doc_id: "POL-SUPPLIER-003", doc_name: "Supplier Policy", version: 3, page: 1, section_id: "s2" }] },
  ] },
};

function history(analyses: unknown[]) {
  return { run: REVIEW, node_events: [], errors: [], generation_budgets: [], generation_attempts: [], decisions: [],
    review_cases: [], consultations: [], recovery_analyses: analyses };
}

function renderCase(userId: string, detail: Record<string, unknown>, handler: (c: Call) => ReturnType<typeof json> | undefined) {
  sessionStorage.setItem("nexus.identity", userId);
  const backend = mockBackend((c) => handler(c) ?? (c.path === `/runs/${RUN_ID}` ? json(200, detail) : undefined), { runs: [detail] });
  window.history.pushState({}, "", `/cases/${RUN_ID}?tab=decision`);
  render(<App queryClient={makeQueryClient()} />);
  return backend;
}

afterEach(() => vi.unstubAllGlobals());

describe("Recovery options panel", () => {
  it("lets a manager request an analysis and shows hypothetical, cited options", async () => {
    let stored: unknown[] = [];
    const backend = renderCase("U-MGR-01", REVIEW, (c) => {
      if (c.path === `/runs/${RUN_ID}/recovery-analysis` && c.method === "POST") { stored = [ANALYSIS]; return json(201, ANALYSIS); }
      if (c.path === `/runs/${RUN_ID}/history`) return json(200, history(stored));
      return undefined;
    });
    const panel = (await screen.findByRole("heading", { name: /^Recovery options/ })).closest("section")!;
    expect(within(panel).getByText("Hypothetical options")).toBeInTheDocument();
    await userEvent.click(within(panel).getByRole("button", { name: /Analyse recovery options/ }));
    expect(await within(panel).findByLabelText(/Spend limit \$30,000 → \$41,500/)).toBeInTheDocument();
    expect(backend.calls.filter((c) => c.method === "POST" && c.path.endsWith("/recovery-analysis"))).toHaveLength(1);
    const spend = within(panel).getByRole("article", { name: "Raise the spend limit" });
    expect(within(spend).getByText("Needs new authorisation")).toBeInTheDocument();
    expect(within(spend).getByText(/cheapest compliant plan \$38,000/)).toBeInTheDocument();
    expect(within(spend).getByTitle(`Open cited passage ${SPEND_CHUNK}`)).toBeInTheDocument();
    const unapproved = within(panel).getByRole("article", { name: "Use an unapproved supplier" });
    expect(within(unapproved).getByText("Not permitted")).toBeInTheDocument();
    expect(within(unapproved).getByText("Rule applied")).toBeInTheDocument();
    await userEvent.click(within(unapproved).getByRole("button", { name: "More information: NEXUS rule applied" }));
    expect(screen.getByRole("note", { name: "NEXUS rule applied" })).toHaveTextContent(/not approved or suspended/);
    expect(within(unapproved).queryByRole("button", { name: /Prepare revised report/ })).not.toBeInTheDocument();
    expect(within(panel).getByText("Changes that would not help on their own")).toBeInTheDocument();
    // The existing review actions are unchanged.
    expect(screen.getByRole("button", { name: "Draft new plans" })).toBeInTheDocument();
  });

  it("prepares a revised report pre-filled with the changed value", async () => {
    renderCase("U-MGR-01", REVIEW, (c) => (c.path === `/runs/${RUN_ID}/history` ? json(200, history([ANALYSIS])) : c.path === "/reference"
      ? json(200, { suppliers: [], inventory_items: [], logistics_options: [] }) : undefined));
    const spend = await screen.findByRole("article", { name: "Raise the spend limit" });
    await userEvent.click(within(spend).getByRole("button", { name: "Prepare revised report" }));
    expect(await screen.findByText("Revised report for CASE-T-004")).toBeInTheDocument();
    expect(screen.getByText(/Spend limit \$30,000 → \$41,500/)).toBeInTheDocument();
    await waitFor(() => expect(window.location.pathname).toBe("/cases/new"));
  });

  it("is read-only for other roles and shows the stored analysis", async () => {
    renderCase("U-CMP-01", REVIEW, (c) => (c.path === `/runs/${RUN_ID}/history` ? json(200, history([ANALYSIS])) : undefined));
    const panel = (await screen.findByRole("heading", { name: /^Recovery options/ })).closest("section")!;
    expect(await within(panel).findByLabelText(/Spend limit \$30,000 → \$41,500/)).toBeInTheDocument();
    expect(within(panel).queryByRole("button", { name: /Analyse/ })).not.toBeInTheDocument();
    expect(within(panel).queryByRole("button", { name: /Prepare revised report/ })).not.toBeInTheDocument();
  });

  it("shows the backend's refusal when asked again too soon", async () => {
    renderCase("U-MGR-01", REVIEW, (c) => {
      if (c.path === `/runs/${RUN_ID}/recovery-analysis`) return json(429, { error_code: "rate_limited", message: "an analysis was made moments ago; wait 90 s before asking again" });
      if (c.path === `/runs/${RUN_ID}/history`) return json(200, history([]));
      return undefined;
    });
    await userEvent.click(await screen.findByRole("button", { name: /Analyse recovery options/ }));
    expect(await screen.findByText(/wait 90 s before asking again/)).toBeInTheDocument();
  });

  it("is not offered for evidence-related reviews", async () => {
    const other = runDetail({ ...REVIEW, pending_action: { kind: "manual_review", allowed_actions: ["close", "escalate"], review_seq: 1,
      reason_code: "not_evidenced", detail: {} } });
    renderCase("U-MGR-01", other, () => undefined);
    expect(await screen.findByRole("button", { name: "Close case" })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: /^Recovery options/ })).not.toBeInTheDocument();
  });
});
