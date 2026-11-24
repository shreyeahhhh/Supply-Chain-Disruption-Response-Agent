import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App, makeQueryClient } from "@/app/App";
import type { KnowledgeSource } from "@/api/types";
import { json, mockBackend, SOURCES } from "@/test/mockBackend";
import { filterDocuments, groupDocuments } from "./KnowledgePage";

function renderAs(userId: string, handler?: Parameters<typeof mockBackend>[0]) {
  sessionStorage.setItem("nexus.identity", userId);
  const backend = mockBackend(handler);
  window.history.pushState({}, "", "/knowledge");
  render(<App queryClient={makeQueryClient()} />);
  return backend;
}

afterEach(() => vi.unstubAllGlobals());

describe("Knowledge & Documents library", () => {
  it("shelves documents by type with version, review date and the backend's validity, and summarises the library", async () => {
    renderAs("U-CMP-01"); // read access for every role
    const contracts = await screen.findByRole("region", { name: "Contracts" }, { timeout: 5000 });
    expect(within(contracts).getByText("Master Supply Agreement")).toBeInTheDocument();
    expect(within(contracts).getByText(/CTR-AURORA-2026 · version 2 · review due/)).toBeInTheDocument();
    expect(within(contracts).getByText("Usable evidence")).toBeInTheDocument();
    const procedures = screen.getByRole("region", { name: "Procedures" });
    expect(within(procedures).getByText("Stale: review overdue")).toBeInTheDocument();
    const status = screen.getByRole("region", { name: "Library status" });
    expect(status).toHaveTextContent("2 documents");
    expect(status).toHaveTextContent("1 usable as evidence on");
    expect(status).toHaveTextContent("Document index up to date");
    expect(screen.getByText("Needs attention only (1)")).toBeInTheDocument();
  });

  it("shows the selected document's validity, approval, dates and version history, with a link to ask about it", async () => {
    renderAs("U-MGR-01");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: /Supply Disruption Response Procedure/ }));
    const pane = screen.getByRole("complementary", { name: "Document details" });
    expect(within(pane).getByRole("heading", { name: "Supply Disruption Response Procedure" })).toBeInTheDocument();
    expect(within(pane).getByText(/Response plans cannot cite this document/)).toBeInTheDocument();
    expect(within(pane).getByText(/^Approved by /)).toBeInTheDocument();
    expect(within(pane).getByText("Yes, in the current document index")).toBeInTheDocument();
    expect(within(pane).getByText(/Current version · Approved/)).toBeInTheDocument();
    expect(within(pane).getByText("Only one version is registered.")).toBeInTheDocument();
    expect(within(pane).getByRole("link", { name: /Ask a question about this document/ }).getAttribute("href")).toMatch(/^\/ask\?q=What%20does%20the%20Supply%20Disruption/);
  });

  it("is read-only: no upload, approve or delete controls", async () => {
    renderAs("U-ADM-01");
    await screen.findByRole("region", { name: "Contracts" }, { timeout: 5000 });
    expect(screen.getByText("Read-only library")).toHaveAttribute("title", expect.stringMatching(/approved and indexed through the governed ingestion process/));
    expect(screen.queryByRole("button", { name: /upload|approve|delete|retire/i })).not.toBeInTheDocument();
  });

  it("asks the backend for validity on the chosen date instead of computing it", async () => {
    const { calls } = renderAs("U-MGR-01");
    await screen.findByRole("region", { name: "Contracts" }, { timeout: 5000 });
    fireEvent.change(screen.getByLabelText("Check validity on"), { target: { value: "2027-04-05" } });
    await waitFor(() => expect(calls.some((c) => c.path === "/knowledge/sources?as_of=2027-04-05")).toBe(true));
    expect(screen.getByRole("button", { name: "Today" })).toBeInTheDocument();
  });

  it("filters by document type, attention and search", async () => {
    renderAs("U-MGR-01");
    const user = userEvent.setup();
    await screen.findByRole("region", { name: "Contracts" }, { timeout: 5000 });
    await user.click(screen.getByLabelText(/Needs attention only/));
    await waitFor(() => expect(screen.queryByRole("region", { name: "Contracts" })).not.toBeInTheDocument());
    expect(screen.getByRole("region", { name: "Procedures" })).toBeInTheDocument();
    await user.click(screen.getByLabelText(/Needs attention only/));
    await user.click(within(screen.getByRole("group", { name: "Document type" })).getByRole("button", { name: "Contracts" }));
    expect(screen.queryByRole("region", { name: "Procedures" })).not.toBeInTheDocument();
    await user.type(screen.getByRole("searchbox", { name: "Search documents" }), "nothing-like-this");
    expect(await screen.findByText("No document matches")).toBeInTheDocument();
  });

  it("shows the backend error instead of an empty library", { timeout: 15000 }, async () => {
    renderAs("U-MGR-01", (c) => c.path.startsWith("/knowledge/sources") ? json(503, { error_code: "unavailable", message: "database locked" }) : undefined);
    expect(await screen.findByText("Documents could not be loaded", {}, { timeout: 8000 })).toBeInTheDocument(); // 5xx is retried twice first
  });
});

describe("groupDocuments / filterDocuments", () => {
  const sources = SOURCES.sources as KnowledgeSource[];
  it("groups versions by document; the current version is the newest approved one", () => {
    const older = { ...sources[0]!, version: 1, validity: "superseded" };
    const draft = { ...sources[0]!, version: 3, approval_status: "pending", validity: "unapproved" };
    const docs = groupDocuments([...sources, older, draft] as KnowledgeSource[]);
    const ctr = docs.find((d) => d.doc_id === "CTR-AURORA-2026")!;
    expect(ctr.versions.map((v) => v.version)).toEqual([3, 2, 1]);
    expect(ctr.current.version).toBe(2);
    expect(docs).toHaveLength(2);
  });
  it("combines type, attention and text filters", () => {
    const docs = groupDocuments(sources);
    expect(filterDocuments(docs, { search: "", type: "sop", attention: false }).map((d) => d.doc_id)).toEqual(["SOP-DISR-001"]);
    expect(filterDocuments(docs, { search: "", type: "all", attention: true }).map((d) => d.doc_id)).toEqual(["SOP-DISR-001"]);
    expect(filterDocuments(docs, { search: "aurora", type: "all", attention: false }).map((d) => d.doc_id)).toEqual(["CTR-AURORA-2026"]);
  });
});
