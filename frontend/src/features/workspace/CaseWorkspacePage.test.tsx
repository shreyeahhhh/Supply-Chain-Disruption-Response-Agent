import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App, makeQueryClient } from "@/app/App";
import { json, mockBackend, runDetail, type Call } from "@/test/mockBackend";

const RUN_ID = "c0000000-0000-4000-8000-000000000001";
const CHUNK = "IB-test:SOP-DISR-001:v1:s5:c0";

function check(name: string, passed = true) {
  return { check: name, passed, observed: name === "spend_limit" ? "18500000" : "ok", threshold: name === "spend_limit" ? "25000000" : "ok",
    violations: passed ? [] : name === "lead_time" ? ["LATE_DELIVERY:action0:2026-12-18>2026-12-15"] : [`${name} violated`] };
}
function scenario(id: string, title: string, feasible: boolean, total: number) {
  return {
    scenario_id: id, validation_status: feasible ? "feasible" : "infeasible", evidence_supported: feasible,
    total_cost_cents: total, purchase_cost_cents: total - 100000, logistics_cost_cents: 100000, lead_time_days: 9,
    latest_delivery_date: "2026-12-10", risk_score: 2,
    proposal: { title, use_on_hand_units: 150, on_hand_evidence_refs: [CHUNK],
      actions: [{ supplier_id: "SUP-BOREAL", item_id: "ITEM-VALVE-200", quantity: 850, logistics_option_id: "LOG-ROAD-1", evidence_refs: [CHUNK] }],
      assumptions: [{ text: "Road capacity is available", evidence_refs: [] }], trade_offs: [], risk_narrative: "Moderate risk." },
    checks: ["stock", "lead_time", "spend_limit", "supplier_allowlist"].map((c) => check(c, feasible || c !== "lead_time")),
    evidence_checks: [],
  };
}
const SCENARIOS = [scenario("S1", "Expedite Boreal by road", true, 18_500_000), scenario("S2", "Split Boreal and Cobalt", true, 19_900_000),
  scenario("S3", "Wait for Aurora", false, 12_000_000)];

const AWAITING = runDetail({
  run_id: RUN_ID, case_id: "CASE-T-001", status: "awaiting_approval", current_node: "manager_approval",
  case: { case_id: "CASE-T-001", signal_date: "2026-12-01", required_by_date: "2026-12-15" },
  scenarios: SCENARIOS, feasible_scenario_ids: ["S1", "S2"],
  comparison: { ranking: [{ scenario_id: "S1", rank: 1, score: 0.82 }, { scenario_id: "S2", rank: 2, score: 0.64 }], rationale: [] },
  pending_action: { kind: "manager_approval", allowed_actions: ["approve", "reject", "request_changes"], budget_seq: 1,
    attempt_in_budget: 1, feasible_scenario_ids: ["S1", "S2"] },
});
const REVIEW = runDetail({
  run_id: RUN_ID, case_id: "CASE-T-001", status: "manual_review", current_node: "manual_review",
  pending_action: { kind: "manual_review", allowed_actions: ["retry_retrieval", "close", "escalate"], review_seq: 1,
    reason_code: "not_evidenced", detail: { per_query: { "Q-SPEND": "not_evidenced" } } },
});

function renderCase(userId: string, detail: Record<string, unknown>, handler?: (c: Call) => ReturnType<typeof json> | undefined, tab = "") {
  sessionStorage.setItem("nexus.identity", userId);
  const backend = mockBackend((c) => handler?.(c) ?? (c.path === `/runs/${RUN_ID}` ? json(200, detail) : undefined), { runs: [detail] });
  window.history.pushState({}, "", `/cases/${RUN_ID}${tab ? `?tab=${tab}` : ""}`);
  render(<App queryClient={makeQueryClient()} />);
  return backend;
}

afterEach(() => vi.unstubAllGlobals());

describe("Case workspace · manager approval", () => {
  it("opens on the decision tab and offers only the backend's feasible scenarios", async () => {
    renderCase("U-MGR-01", AWAITING);
    expect(await screen.findByRole("heading", { name: "CASE-T-001" })).toBeInTheDocument();
    const group = await screen.findByRole("radiogroup", { name: "Plans eligible for approval" });
    const radios = within(group).getAllByRole("radio");
    expect(radios.map((r) => (r as HTMLInputElement).value)).toEqual(["S1", "S2"]);
    expect(within(group).queryByText("Wait for Aurora")).not.toBeInTheDocument();
    expect(within(group).getByText("Comparison rank 1")).toBeInTheDocument();
    expect(within(group).getAllByRole("radio").every((r) => !(r as HTMLInputElement).checked)).toBe(true); // nothing preselected
  });

  it("requires a selection and a rationale, confirms, then posts exactly the decision", async () => {
    const { calls } = renderCase("U-MGR-01", AWAITING, (c) => c.method === "POST" && c.path.endsWith("/decision")
      ? json(200, { ...AWAITING, status: "completed", pending_action: null, selected_scenario_id: "S2", report_available: true }) : undefined);
    const user = userEvent.setup();
    const approve = await screen.findByRole("button", { name: "Approve selected plan" });
    expect(approve).toBeDisabled();
    await user.click(screen.getByRole("radio", { name: /Split Boreal and Cobalt/ }));
    expect(approve).toBeDisabled(); // rationale still missing
    await user.type(screen.getByLabelText(/Reason for the decision/), "Short");
    expect(approve).toBeDisabled();
    await user.type(screen.getByLabelText(/Reason for the decision/), " but enough to justify the split");
    expect(approve).toBeEnabled();
    await user.click(approve);
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText("Split Boreal and Cobalt")).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST")).toBe(false); // nothing sent before confirmation
    await user.click(within(dialog).getByRole("button", { name: "Approve plan" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.path.endsWith("/decision"))).toBe(true));
    const post = calls.find((c) => c.method === "POST")!;
    expect(post.path).toBe(`/runs/${RUN_ID}/decision`);
    expect(post.body).toEqual({ decision: "approve", rationale: "Short but enough to justify the split", scenario_id: "S2" });
    expect(post.headers["X-User-Id"]).toBe("U-MGR-01");
  });

  it("reject sends no scenario id", async () => {
    const { calls } = renderCase("U-MGR-01", AWAITING, (c) => c.method === "POST" ? json(200, { ...AWAITING, status: "manual_review" }) : undefined);
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText(/Reason for the decision/), "None of these protect the deadline");
    await user.click(screen.getByRole("button", { name: "Reject all plans" }));
    await user.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Reject all plans" }));
    await waitFor(() => expect(calls.find((c) => c.method === "POST")?.body).toEqual({ decision: "reject", rationale: "None of these protect the deadline" }));
  });

  it("each eligible plan shows the four checks and document support separately, and every consequence is stated", async () => {
    renderCase("U-MGR-01", AWAITING);
    const group = await screen.findByRole("radiogroup", { name: "Plans eligible for approval" });
    const card = within(group).getByRole("radio", { name: "Expedite Boreal by road" }).closest("label")!;
    expect(within(card).getByText(/Company checks: 4 of 4 passed/)).toBeInTheDocument();
    expect(within(card).getByText(/Backed by supporting documents: 0 of 0 claims backed/)).toBeInTheDocument();
    expect(within(card).getByText("$185,000")).toBeInTheDocument();
    // every consequence is stated behind the "i" on "Record your decision"
    fireEvent.click(screen.getByRole("button", { name: "More information: Record your decision" }));
    const note = screen.getByRole("note", { name: "Record your decision" });
    expect(note).toHaveTextContent(/records your approval of the selected plan and produces the final report/);
    expect(note).toHaveTextContent(/NEXUS drafts new plans, using your reason as guidance \(drafting attempt 1 of 3 used/);
    expect(note).toHaveTextContent(/no plan is selected and the case moves to further review/);
    expect(screen.getByRole("status")).toHaveTextContent("To approve, select a plan and write a reason of at least 10 characters.");
    // the destructive action stays secondary until the confirmation
    expect(screen.getByRole("button", { name: "Reject all plans" }).className).toMatch(/dangerOutline/);
  });

  it("explains why a plan is not eligible, from the backend's violation values", async () => {
    const user = userEvent.setup();
    renderCase("U-MGR-01", AWAITING);
    await user.click(await screen.findByText(/1 plan is not eligible/));
    expect(screen.getByText("Delivery 1 arrives 18 Dec 2026, 3 days after the required delivery date (15 Dec 2026).")).toBeInTheDocument();
  });

  it("non-managers see the pending decision read-only", async () => {
    renderCase("U-BIZ-01", AWAITING, undefined, "decision");
    expect((await screen.findAllByText("2 eligible plans")).length).toBeGreaterThan(0);
    fireEvent.click(screen.getByRole("button", { name: /^More information: Waiting for a Supply-Chain Manager/ }));
    expect(screen.getByRole("note")).toHaveTextContent(/Only a Supply-Chain Manager can approve one, reject them or request new plans/);
    expect(screen.queryByRole("radio")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Approve/ })).not.toBeInTheDocument();
  });
});

describe("Case workspace · manual review", () => {
  it("shows the reason and only the currently allowed actions", async () => {
    const { calls } = renderCase("U-MGR-01", REVIEW, (c) => c.method === "POST" && c.path.endsWith("/manual-review")
      ? json(200, { ...REVIEW, status: "escalated", pending_action: null }) : undefined);
    const user = userEvent.setup();
    expect((await screen.findAllByText("No supporting document")).length).toBeGreaterThan(0);
    expect(screen.getByRole("button", { name: "Search documents again" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Close case" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Escalate case" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Draft new plans" })).not.toBeInTheDocument();
    expect(screen.getByText(/Not offered: draft new plans/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "More information: Escalate case" }));
    expect(screen.getByRole("note", { name: "Escalate case" })).toHaveTextContent(/Ends the case in NEXUS and marks it for handling outside NEXUS/);
    fireEvent.keyDown(document, { key: "Escape" });
    expect(screen.queryByRole("note", { name: "Escalate case" })).not.toBeInTheDocument();
    expect(screen.getByText("Record a Domain Expert consultation")).toBeInTheDocument();
    await user.type(screen.getByLabelText(/^Reason for the decision/), "Contract terms unclear, escalate");
    await user.click(screen.getByRole("button", { name: "Escalate case" }));
    await user.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Escalate case" }));
    await waitFor(() => expect(calls.find((c) => c.method === "POST")?.body).toEqual({ action: "escalate", rationale: "Contract terms unclear, escalate" }));
    expect(calls.find((c) => c.method === "POST")!.path).toBe(`/runs/${RUN_ID}/manual-review`);
  });
});

describe("Case workspace · evidence and report", () => {
  it("a citation opens the evidence drawer with the backend's passage text and validity", async () => {
    const { calls } = renderCase("U-MGR-01", AWAITING, (c) => decodeURIComponent(c.path).startsWith(`/knowledge/chunks/${CHUNK}`)
      ? json(200, { chunk_id: CHUNK, doc_id: "SOP-DISR-001", version: 1, doc_name: "Supply Disruption Response Procedure", doc_type: "sop",
        approval_status: "approved", approved_by: "U-EXP-01", effective_date: "2026-02-01", review_due_date: "2027-03-31", expiry_date: null,
        page: 3, section_id: "s5", section_heading: "5. Alternate sourcing", text: "Alternate approved suppliers may be engaged when the primary supplier cannot deliver.",
        char_start: 0, char_end: 90, tags: [{ tag: "alternate_supplier", scope_supplier_ids: null, scope_modes: null }],
        index_build_id: "IB-test", in_active_index: true, validity: "usable", as_of: "2026-12-01" }) : undefined, "scenarios");
    const user = userEvent.setup();
    const chips = await screen.findAllByRole("button", { name: /SOP-DISR-001 v1 §5/ });
    await user.click(chips[0]!);
    const drawer = await screen.findByRole("dialog");
    expect(await within(drawer).findByText(/Alternate approved suppliers may be engaged/)).toBeInTheDocument();
    expect(within(drawer).getByText(/5\. Alternate sourcing/)).toBeInTheDocument();
    const req = calls.find((c) => c.path.includes("/knowledge/chunks/"))!;
    expect(req.path).toContain("as_of=2026-12-01"); // validity is evaluated at the case's signal date
  });

  it("the report is not requested or shown before manager approval", async () => {
    const { calls } = renderCase("U-MGR-01", AWAITING, undefined, "report");
    // an old link to the report falls back to the summary; the Final report tab only exists once the backend reports it
    expect(await screen.findByRole("region", { name: "Case summary" })).toBeInTheDocument();
    expect(screen.queryByRole("tab", { name: /Final report/ })).not.toBeInTheDocument();
    expect(calls.some((c) => c.path.endsWith("/report"))).toBe(false);
  });

  it("the scenario matrix shows backend checks, feasibility and spend in dollars", async () => {
    renderCase("U-MGR-01", AWAITING, undefined, "scenarios");
    const table = await screen.findByRole("table");
    expect(within(table).getAllByText("Eligible for approval").length).toBe(2);
    expect(within(table).getAllByText("Not eligible").length).toBe(1);
    // the failed check is explained from the backend's own values
    expect(within(table).getByText("Delivery 1 arrives 18 Dec 2026, 3 days after the required delivery date (15 Dec 2026).")).toBeInTheDocument();
    // document support is its own row, separate from the four company checks
    expect(within(table).getByRole("rowheader", { name: /Backed by supporting documents/ })).toBeInTheDocument();
    expect(within(table).getByText("Comparison rank 1")).toBeInTheDocument();
    expect(within(table).getAllByText(/\$185,000/).length).toBeGreaterThan(0);
    expect(within(table).getAllByText("Not Evidenced: model assumption").length).toBe(3);
  });
});
