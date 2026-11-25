import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App, makeQueryClient } from "./App";
import { json, mockBackend, run } from "@/test/mockBackend";

function renderAt(path: string) {
  window.history.pushState({}, "", path);
  return render(<App queryClient={makeQueryClient()} />);
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("account selection", () => {
  it("offers five roles without the word Demo, with a compact non-authentication notice", async () => {
    mockBackend();
    renderAt("/");
    expect(await screen.findByRole("heading", { name: "Choose an account" })).toBeInTheDocument();
    expect(screen.getByText("Identification only, not authentication.")).toBeInTheDocument();
    await screen.findByText("Supply-Chain Manager A ·", { exact: false });
    expect(screen.getAllByRole("radio")).toHaveLength(5);
    expect(document.body.textContent).not.toMatch(/\bDemo\b/);
    expect(screen.getByText(/all cases, suppliers and documents are synthetic/)).toBeInTheDocument();
  });

  it("shows the selected role in the action bar and always lands on Overview", async () => {
    const { calls } = mockBackend();
    renderAt("/approvals"); // a previously visited / restricted page must not become the landing page
    const user = userEvent.setup();
    await user.click(await screen.findByText("Administrator"));
    expect(screen.getByText(/system readiness and non-secret configuration/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Continue as Administrator" }));
    await screen.findByRole("navigation");
    expect(window.location.pathname).toBe("/");
    expect(calls.find((c) => c.path === "/me")?.headers["X-User-Id"]).toBe("U-ADM-01");
  });

  it("rejects an unknown typed-in user id", async () => {
    mockBackend();
    renderAt("/");
    const user = userEvent.setup();
    await user.click(await screen.findByText("Enter a user ID instead"));
    await user.type(screen.getByLabelText("User ID"), "U-NOBODY");
    await user.click(screen.getByRole("button", { name: /continue/i }));
    expect(await screen.findByText("This account is not recognised or is inactive.")).toBeInTheDocument();
    expect(sessionStorage.getItem("nexus.identity")).toBeNull();
  });

  it("falls back to typed entry when the directory is disabled", async () => {
    mockBackend(undefined, { directoryEnabled: false });
    renderAt("/");
    expect(await screen.findByText(/account directory is turned off/)).toBeInTheDocument();
    expect(screen.getByLabelText("User ID")).toBeVisible();
  });
});

describe("role-aware routing", () => {
  it.each([
    ["U-ADM-01", ["System Health"], ["Decisions", "New Disruption"]],
    ["U-MGR-01", ["Decisions", "New Disruption"], ["System Health"]],
    ["U-BIZ-01", ["New Disruption"], ["Decisions", "System Health"]],
    ["U-EXP-01", [], ["Decisions", "System Health", "New Disruption"]],
    ["U-CMP-01", [], ["Decisions", "System Health", "New Disruption"]],
  ])("%s sees only permitted sidebar links", async (id, present, absent) => {
    sessionStorage.setItem("nexus.identity", id);
    mockBackend();
    renderAt("/");
    const nav = await screen.findByRole("navigation");
    for (const label of present) expect(within(nav).getByRole("link", { name: new RegExp(label) })).toBeInTheDocument();
    for (const label of absent) expect(within(nav).queryByRole("link", { name: new RegExp(label) })).not.toBeInTheDocument();
  });

  it("redirects direct navigation to a restricted page to Overview with a notice", async () => {
    sessionStorage.setItem("nexus.identity", "U-ADM-01");
    mockBackend();
    renderAt("/approvals");
    expect(await screen.findByText("Decisions is not available")).toBeInTheDocument();
    expect(window.location.pathname).toBe("/");
    expect(screen.queryByText(/permission/i)).not.toBeInTheDocument();
  });

  it("drops a stored account the backend no longer accepts", async () => {
    sessionStorage.setItem("nexus.identity", "U-MGR-02");
    mockBackend();
    renderAt("/");
    expect(await screen.findByText(/no longer valid/)).toBeInTheDocument();
    expect(sessionStorage.getItem("nexus.identity")).toBeNull();
  });

  it("header shows the synthetic-data badge and Switch account, never Demo", async () => {
    sessionStorage.setItem("nexus.identity", "U-MGR-01");
    mockBackend();
    renderAt("/");
    const user = userEvent.setup();
    expect(await screen.findByText("Synthetic data")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Supply-Chain Manager A/ }));
    expect(screen.getByRole("menuitem", { name: /All accounts/ })).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/\bDemo\b/);
  });

  it("switches role in one click, verifying the new account with the backend", async () => {
    sessionStorage.setItem("nexus.identity", "U-MGR-01");
    const { calls } = mockBackend();
    renderAt("/cases");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: /Supply-Chain Manager A/ }));
    await user.click(await screen.findByRole("menuitem", { name: /Compliance Reviewer/ }));
    await waitFor(() => expect(sessionStorage.getItem("nexus.identity")).toBe("U-CMP-01"));
    expect(calls.some((c) => c.path === "/me" && c.headers["X-User-Id"] === "U-CMP-01")).toBe(true);
    expect(window.location.pathname).toBe("/");
  });
});

describe("system health", () => {
  it("summarises readiness and keeps technical details collapsed", async () => {
    sessionStorage.setItem("nexus.identity", "U-ADM-01");
    mockBackend();
    renderAt("/system");
    expect(await screen.findByRole("heading", { name: "System Health" })).toBeInTheDocument();
    expect(await screen.findByText("All required services are ready")).toBeInTheDocument();
    for (const name of ["Database", "Workflow checkpoints", "LLM provider", "Embedding model", "Vector index"]) {
      expect(screen.getAllByText(name).length).toBeGreaterThan(0);
    }
    const details = screen.getByText("Technical details").closest("details")!;
    expect(details.open).toBe(false);
  });

  it("is not reachable for non-administrators", async () => {
    sessionStorage.setItem("nexus.identity", "U-MGR-01");
    mockBackend();
    renderAt("/system");
    expect(await screen.findByText("System Health is not available")).toBeInTheDocument();
    await waitFor(() => expect(window.location.pathname).toBe("/"));
  });
});

describe("header pending indicator", () => {
  it("counts runs awaiting approval or in manual review for managers", async () => {
    sessionStorage.setItem("nexus.identity", "U-MGR-01");
    mockBackend((call) => {
      if (call.path.startsWith("/runs?status=awaiting_approval")) return json(200, [run(), run({ run_id: "b" })]);
      if (call.path.startsWith("/runs?status=manual_review")) return json(200, [run({ run_id: "c", status: "manual_review" })]);
      return undefined;
    });
    renderAt("/");
    expect(await screen.findByLabelText("3 cases need your attention")).toBeInTheDocument();
  });
});
