import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App, makeQueryClient } from "@/app/App";
import type { KnowledgeSource } from "@/api/types";
import { json, mockBackend, SOURCES } from "@/test/mockBackend";
import { filterSources } from "./KnowledgePage";

function renderAs(userId: string, handler?: Parameters<typeof mockBackend>[0]) {
  sessionStorage.setItem("nexus.identity", userId);
  const backend = mockBackend(handler);
  window.history.pushState({}, "", "/knowledge");
  render(<App queryClient={makeQueryClient()} />);
  return backend;
}

afterEach(() => vi.unstubAllGlobals());

describe("Knowledge & Documents", () => {
  it("lists the backend's documents with version, approval, index and validity, and counts usable evidence", async () => {
    renderAs("U-CMP-01"); // read access for every role
    const table = await screen.findByRole("table");
    expect(within(table).getByText("Master Supply Agreement")).toBeInTheDocument();
    expect(within(table).getByText("v2")).toBeInTheDocument();
    expect(within(table).getByText("Usable evidence")).toBeInTheDocument();
    expect(within(table).getByText("Stale: review overdue")).toBeInTheDocument();
    expect(within(table).getAllByText("Indexed")).toHaveLength(2);
    const stats = screen.getByRole("group", { name: "Knowledge summary" });
    expect(within(stats).getByText("Usable as evidence").previousSibling).toHaveTextContent("1");
    expect(within(stats).getByText("Approved but not usable").previousSibling).toHaveTextContent("1");
    expect(screen.getByText("Needs attention")).toBeInTheDocument();
    expect(screen.getByText("IB-test")).toBeInTheDocument();
  });

  it("is read-only: no upload, approve or delete controls", async () => {
    renderAs("U-ADM-01");
    await screen.findByRole("table");
    expect(screen.getByText("Read-only view")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /upload|approve|delete|retire/i })).not.toBeInTheDocument();
  });

  it("asks the backend for validity on the chosen date instead of computing it", async () => {
    const { calls } = renderAs("U-MGR-01");
    await screen.findByRole("table");
    fireEvent.change(screen.getByLabelText("Validity as of"), { target: { value: "2027-04-05" } });
    await waitFor(() => expect(calls.some((c) => c.path === "/knowledge/sources?as_of=2027-04-05")).toBe(true));
  });

  it("filters by validity and search", async () => {
    renderAs("U-MGR-01");
    const user = userEvent.setup();
    await screen.findByRole("table");
    await user.selectOptions(screen.getByRole("combobox", { name: "Evidence validity" }), "not_usable");
    await waitFor(() => expect(within(screen.getByRole("table")).queryByText("Master Supply Agreement")).not.toBeInTheDocument());
    expect(within(screen.getByRole("table")).getByText("Supply Disruption Response Procedure")).toBeInTheDocument();
  });

  it("shows the backend error instead of an empty list", { timeout: 15000 }, async () => {
    renderAs("U-MGR-01", (c) => c.path.startsWith("/knowledge/sources") ? json(503, { error_code: "unavailable", message: "database locked" }) : undefined);
    expect(await screen.findByText("Documents could not be loaded", {}, { timeout: 8000 })).toBeInTheDocument(); // 5xx is retried twice first
  });
});

describe("filterSources", () => {
  const docs = SOURCES.sources as KnowledgeSource[];
  it("combines type, validity and text filters", () => {
    expect(filterSources(docs, { search: "", type: "sop", validity: "all" }).map((d) => d.doc_id)).toEqual(["SOP-DISR-001"]);
    expect(filterSources(docs, { search: "", type: "all", validity: "usable" }).map((d) => d.doc_id)).toEqual(["CTR-AURORA-2026"]);
    expect(filterSources(docs, { search: "aurora", type: "all", validity: "all" }).map((d) => d.doc_id)).toEqual(["CTR-AURORA-2026"]);
  });
});
