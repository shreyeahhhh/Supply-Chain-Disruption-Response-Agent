import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App, makeQueryClient } from "@/app/App";
import type { NoticeReading } from "@/api/types";
import { json, mockBackend, run, type Call } from "@/test/mockBackend";

const TEXT = "Aurora Precision Valves (synthetic)\n\n1 December 2026\n\nSubject: Force majeure notice - plant shutdown\n\n"
  + "We are unable to ship any units of the V200 industrial control valve until further notice. "
  + "We expect the shutdown to last at least six weeks.";
const at = (q: string) => ({ start: TEXT.indexOf(q), end: TEXT.indexOf(q) + q.length });
const read = (value: string | number, q: string) => ({ value, quote: q, ...at(q), status: "read" as const, reason: null });
const none = { value: null, quote: null, start: null, end: null, status: "not_found" as const, reason: "not stated in the notice" };

const READING: NoticeReading = {
  source: { kind: "pdf", name: "aurora_force_majeure.pdf", characters: TEXT.length },
  text: TEXT,
  fields: {
    supplier: read("SUP-AURORA", "Aurora Precision Valves (synthetic)"),
    item: read("ITEM-VALVE-200", "V200 industrial control valve"),
    disruption_type: read("Plant shutdown", "Force majeure notice - plant shutdown"),
    remaining_capacity: read(0, "unable to ship any units"),
    notice_date: read("2026-12-01", "1 December 2026"),
  },
  severity_suggestion: read("high", "at least six weeks"),
  summary: { value: "A fire halted Aurora's plant; no V200 valves can ship.", status: "read", reason: null },
  prefill: { affected_supplier_id: "SUP-AURORA", affected_item_id: "ITEM-VALVE-200", disruption_type: "Plant shutdown",
    affected_supplier_remaining_capacity: 0, signal_date: "2026-12-01", description: "A fire halted Aurora's plant; no V200 valves can ship.",
    required_demand_units: 1000 },
  read_count: 5, field_count: 5, instruction_like_text: [],
  names: { supplier: "Aurora Precision Valves", item: "Industrial control valve model V200" }, model: "openai/gpt-oss-120b",
};

const REFERENCE = {
  suppliers: [{ supplier_id: "SUP-AURORA", name: "Aurora Precision Valves (synthetic)", allowlist_status: "approved", lead_time_days: 6,
    capacity_units: 2000, unit_price_cents: 3500, risk_rating: 3, contract_ref: "CTR-AURORA-2026" }],
  inventory_items: [{ item_id: "ITEM-VALVE-200", description: "Industrial control valve model V200 (synthetic)", stock_on_hand: 250, reorder_level: 50, demand_units: 1000 }],
  logistics_options: [],
};

function renderPage(handler: (c: Call) => ReturnType<typeof json> | undefined) {
  sessionStorage.setItem("nexus.identity", "U-BIZ-01");
  const backend = mockBackend((c) => handler(c) ?? (c.path === "/reference" ? json(200, REFERENCE) : undefined), { runs: [] });
  window.history.pushState({}, "", "/cases/new");
  render(<App queryClient={makeQueryClient()} />);
  return backend;
}

async function dropFile() {
  const card = await screen.findByRole("region", { name: "Start from a supplier notice" });
  const input = card.querySelector('input[type="file"]') as HTMLInputElement;
  fireEvent.change(input, { target: { files: [new File(["%PDF"], "aurora_force_majeure.pdf", { type: "application/pdf" })] } });
}

afterEach(() => vi.unstubAllGlobals());

describe("Notice Reader", () => {
  it("shows the notice with highlighted sources, leaves the buyer's decisions empty and does not pre-select severity", async () => {
    const backend = renderPage((c) => (c.path === "/notices/read" ? json(200, READING) : undefined));
    await dropFile();
    const review = await screen.findByRole("region", { name: "Notice review" });
    expect(within(review).getByText("5 of 5 read from the notice")).toBeInTheDocument();
    expect(within(review).getByText("Aurora Precision Valves")).toBeInTheDocument();
    expect(within(review).getByText("0 units")).toBeInTheDocument();
    const paper = within(review).getByRole("article", { name: "Supplier notice" });
    expect(within(paper).getByText("unable to ship any units").tagName).toBe("MARK");
    // buyer decisions: empty inputs; quantity labelled as coming from the inventory record
    expect(within(review).getByLabelText("Required delivery date")).toHaveValue("");
    expect(within(review).getByLabelText("Approved spend limit")).toHaveValue("");
    expect(within(review).getByLabelText("Case reference")).toHaveValue("");
    expect(within(review).getByLabelText("Quantity needed")).toHaveValue("1000");
    expect(within(review).getByText("inventory record")).toBeInTheDocument();
    // severity is a suggestion only
    expect(within(review).getByText("Suggests high")).toBeInTheDocument();
    expect(within(review).getAllByRole("radio").every((r) => r.getAttribute("aria-checked") === "false")).toBe(true);
    // the explanation of "your decisions" is behind the i
    fireEvent.click(within(review).getByRole("button", { name: "More information: Your decisions" }));
    expect(screen.getByRole("note", { name: "Your decisions" })).toHaveTextContent(/never takes them from a supplier's letter/);
    const post = backend.calls.find((c) => c.path === "/notices/read")!;
    expect(post.method).toBe("POST");
  });

  it("continues into the normal form with everything filled in and submits the exact signal", async () => {
    let submitted: unknown = null;
    renderPage((c) => {
      if (c.path === "/notices/read") return json(200, READING);
      if (c.path === "/cases" && c.method === "POST") { submitted = c.body; return json(201, { run_id: "b0000000-0000-4000-8000-000000000009", status: "awaiting_approval", case_id: "CASE-N-001", current_node: "manager_approval", pending_action: null }); }
      if (c.path.startsWith("/runs/b0000000-0000-4000-8000-000000000009")) return json(200, run({ run_id: "b0000000-0000-4000-8000-000000000009", case_id: "CASE-N-001" }));
      return undefined;
    });
    const user = userEvent.setup();
    await dropFile();
    const review = await screen.findByRole("region", { name: "Notice review" });
    await user.click(within(review).getByRole("radio", { name: "High" }));
    fireEvent.change(within(review).getByLabelText("Required delivery date"), { target: { value: "2026-12-15" } });
    await user.type(within(review).getByLabelText("Approved spend limit"), "50000");
    await user.type(within(review).getByLabelText("Case reference"), "CASE-N-001");
    await user.click(within(review).getByRole("button", { name: "Continue" }));
    // straight to the existing review step
    expect(await screen.findByText("Step 4 of 4")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Notice review" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Submit disruption report/ }));
    await waitFor(() => expect(submitted).not.toBeNull());
    expect(submitted).toBeInstanceOf(FormData);
    const file = (submitted as FormData).get("file") as File;
    const signal = JSON.parse(await file.text());
    expect(signal).toMatchObject({ case_id: "CASE-N-001", affected_supplier_id: "SUP-AURORA", affected_item_id: "ITEM-VALVE-200",
      affected_supplier_remaining_capacity: 0, severity: "high", signal_date: "2026-12-01", required_by_date: "2026-12-15",
      required_demand_units: 1000, approved_spend_limit: "50000.00", disruption_type: "Plant shutdown" });
  });

  it("goes to the first step that still needs something when a decision is missing", async () => {
    renderPage((c) => (c.path === "/notices/read" ? json(200, READING) : undefined));
    const user = userEvent.setup();
    await dropFile();
    const review = await screen.findByRole("region", { name: "Notice review" });
    await user.click(within(review).getByRole("button", { name: "Continue" })); // severity, date, limit, reference all missing
    expect(await screen.findByText("Step 1 of 4")).toBeInTheDocument(); // severity is on step 1
  });

  it("warns about instruction-like text and marks values it could not find", async () => {
    const warned = { ...READING, read_count: 4, fields: { ...READING.fields, notice_date: none },
      instruction_like_text: [at("We expect the shutdown")] };
    renderPage((c) => (c.path === "/notices/read" ? json(200, warned) : undefined));
    await dropFile();
    expect(await screen.findByText(/reads like an instruction to an AI/)).toBeInTheDocument();
    expect(screen.getByText("4 of 5 read from the notice")).toBeInTheDocument();
    expect(screen.getByText("Not in the notice")).toBeInTheDocument();
  });

  it("shows a busy model as a warning and keeps the form available", async () => {
    renderPage((c) => (c.path === "/notices/read" ? json(503, { error_code: "llm_rate_limited", message: "The language model is busy. Try again in a minute, or fill in the form." }) : undefined));
    await dropFile();
    expect(await screen.findByText(/The language model is busy/)).toBeInTheDocument();
    expect(screen.getByText("Step 1 of 4")).toBeInTheDocument();
  });
});
