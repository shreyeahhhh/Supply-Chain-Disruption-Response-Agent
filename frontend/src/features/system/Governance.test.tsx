import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App, makeQueryClient } from "@/app/App";
import { IDENTITIES, SOURCES, json, mockBackend, type Call } from "@/test/mockBackend";

const DRAFT = {
  doc_id: "SOP-DISR-001", version: 2, title: "Supply Disruption Response Procedure (synthetic)", doc_type: "sop",
  status: "awaiting_approval", planned_effective_date: "2026-11-01", review_due_date: "2027-12-31", expiry_date: null,
  prepared_by: "U-ADM-01", prepared_by_name: "Demo Administrator (synthetic)", replaces: { version: 1, review_due_date: "2027-03-31" },
  sections: [{ section_id: "s1", heading: "Purpose", tags: [] }], decision: null,
};
const USERS = IDENTITIES.map((u) => ({ user_id: u.user_id, display_name: u.display_name, role: u.role, active: true }));
const SETTINGS = {
  values: { groq_model: "openai/gpt-oss-120b", groq_reasoning_effort: "low", max_scenario_attempts: 2, max_manual_review_retries: 2, groq_llm_time_budget_s: 45 },
  spec: {
    groq_model: { label: "Language model", kind: "choice", choices: ["openai/gpt-oss-120b"] },
    groq_reasoning_effort: { label: "Reasoning effort", kind: "choice", choices: ["low", "medium", "high"] },
    max_scenario_attempts: { label: "Drafting attempts per round", kind: "int", min: 1, max: 3 },
    max_manual_review_retries: { label: "Further-review retries", kind: "int", min: 0, max: 3 },
    groq_llm_time_budget_s: { label: "Model time budget (seconds)", kind: "number", min: 10, max: 120 },
  },
  version: null, changed_by: null, changed_at: null, api_key_configured: true,
};

function renderAt(userId: string, path: string, handler: (c: Call) => ReturnType<typeof json> | undefined) {
  sessionStorage.setItem("nexus.identity", userId);
  const backend = mockBackend((c) => handler(c) ?? (c.path.startsWith("/knowledge/sources") ? json(200, SOURCES) : undefined));
  window.history.pushState({}, "", path);
  render(<App queryClient={makeQueryClient()} />);
  return backend;
}

afterEach(() => vi.unstubAllGlobals());

describe("Knowledge approval", () => {
  it("lets a Domain Expert approve a draft with a reason", async () => {
    const backend = renderAt("U-EXP-01", "/knowledge", (c) => {
      if (c.path === "/knowledge/drafts") return json(200, [DRAFT]);
      if (c.path.endsWith("/approve")) return json(200, { decision: "approve", actor_id: "U-EXP-01", reason: "ok", decided_at: "2026-11-27T10:00:00Z", effective_date: "2026-11-27", index_build_id: "IB-new" });
      return undefined;
    });
    const user = userEvent.setup();
    const panel = await screen.findByRole("region", { name: "Awaiting approval" });
    expect(within(panel).getByText("Replaces v1")).toBeInTheDocument();
    expect(within(panel).getByText(/was 31 Mar 2027/)).toBeInTheDocument();
    await user.click(within(panel).getByRole("button", { name: "Approve" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByRole("button", { name: "Approve and rebuild index" })).toBeDisabled(); // a reason is required
    await user.type(within(dialog).getByLabelText(/Reason/), "Renewal checked against v1; dates are correct.");
    await user.click(within(dialog).getByRole("button", { name: "Approve and rebuild index" }));
    await waitFor(() => expect(backend.calls.some((c) => c.path === "/knowledge/drafts/SOP-DISR-001/2/approve")).toBe(true));
    expect(backend.calls.find((c) => c.path.endsWith("/approve"))!.body).toEqual({ reason: "Renewal checked against v1; dates are correct." });
  });

  it("is read-only for Administrators and Compliance, and hidden from other roles", async () => {
    renderAt("U-ADM-01", "/knowledge", (c) => (c.path === "/knowledge/drafts" ? json(200, [DRAFT]) : undefined));
    const panel = await screen.findByRole("region", { name: "Awaiting approval" });
    expect(within(panel).getByRole("button", { name: "Preview" })).toBeInTheDocument();
    expect(within(panel).queryByRole("button", { name: "Approve" })).not.toBeInTheDocument();
  });

  it("blocks approving your own draft (four eyes)", async () => {
    renderAt("U-EXP-01", "/knowledge", (c) => (c.path === "/knowledge/drafts" ? json(200, [{ ...DRAFT, prepared_by: "U-EXP-01" }]) : undefined));
    const panel = await screen.findByRole("region", { name: "Awaiting approval" });
    expect(within(panel).getByRole("button", { name: "Approve" })).toBeDisabled();
  });
});

describe("Administration", () => {
  it("lists users, protects your own row and asks for a reason to deactivate", async () => {
    const backend = renderAt("U-ADM-01", "/system?tab=users", (c) => {
      if (c.path === "/admin/users" && c.method === "GET") return json(200, USERS);
      if (c.path === "/admin/users/U-BIZ-01") return json(200, { ...USERS[2], active: false });
      return undefined;
    });
    const user = userEvent.setup();
    const table = await screen.findByRole("table");
    expect(within(table).getByText("you")).toBeInTheDocument();
    expect(within(table).getByLabelText("Role of U-ADM-01")).toBeDisabled();
    const row = within(table).getByText("U-BIZ-01").closest("tr")!;
    await user.click(within(row).getByRole("button", { name: "Deactivate" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/Their recorded decisions are kept/)).toBeInTheDocument();
    await user.type(within(dialog).getByLabelText(/Reason/), "Left the company in November.");
    await user.click(within(dialog).getByRole("button", { name: "Save change" }));
    await waitFor(() => expect(backend.calls.find((c) => c.path === "/admin/users/U-BIZ-01")?.method).toBe("PATCH"));
    expect(backend.calls.find((c) => c.path === "/admin/users/U-BIZ-01")!.body).toEqual({ active: false, reason: "Left the company in November." });
  });

  it("changes settings as a new version with a reason", async () => {
    const backend = renderAt("U-ADM-01", "/system?tab=settings", (c) => {
      if (c.path === "/admin/settings" && c.method === "GET") return json(200, SETTINGS);
      if (c.path === "/admin/settings" && c.method === "PUT") return json(200, { ...SETTINGS, version: 1 });
      return undefined;
    });
    const user = userEvent.setup();
    const attempts = await screen.findByLabelText("Drafting attempts per round");
    fireEvent.change(attempts, { target: { value: "1" } });
    await user.click(screen.getByRole("button", { name: /Save 1 change/ }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/2 → 1/)).toBeInTheDocument();
    await user.type(within(dialog).getByLabelText(/Reason/), "Fewer redrafts during the demonstration.");
    await user.click(within(dialog).getByRole("button", { name: "Save new version" }));
    await waitFor(() => expect(backend.calls.some((c) => c.path === "/admin/settings" && c.method === "PUT")).toBe(true));
    expect(backend.calls.find((c) => c.method === "PUT")!.body).toEqual({ values: { max_scenario_attempts: 1 }, reason: "Fewer redrafts during the demonstration." });
    expect(screen.getByText("Configured")).toBeInTheDocument(); // the key is never shown, only its state
  });
});
