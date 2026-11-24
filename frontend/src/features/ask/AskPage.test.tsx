import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { App, makeQueryClient } from "@/app/App";
import { json, mockBackend, type Call } from "@/test/mockBackend";

const CHUNK = "IB-test:SOP-DISR-001:v1:s5:c0";
const EVIDENCED = {
  question: "When is expedited air freight allowed?", status: "Evidenced",
  answer: "Expedited air freight is allowed for high or critical disruptions.",
  statements: [{ text: "Expedited air freight via LOG-AIR-01 is allowed for disruptions classified as high or critical.", citations: [CHUNK] }],
  citations: [{ chunk_id: CHUNK, doc_id: "SOP-DISR-001", doc_name: "Supply Disruption Response Procedure", version: 1, doc_type: "sop",
    page: 5, section_id: "s5", score: 0.653, approval_status: "approved", evidence_status: "usable" }],
  excluded_sources: [], reason: null, as_of: "2026-11-24", index_build_id: "IB-test", model: "openai/gpt-oss-120b", llm_called: true,
  usage: { prompt_tokens: 900, completion_tokens: 80, latency_ms: 1700 },
};
const NOT_EVIDENCED = {
  question: "What is the warranty period?", status: "Not Evidenced", answer: null, statements: [], citations: [], excluded_sources: [],
  reason: "the retrieved approved passages do not address the question", as_of: "2026-11-24", index_build_id: "IB-test",
  model: "openai/gpt-oss-120b", llm_called: true, usage: {},
};
const INSUFFICIENT = {
  ...NOT_EVIDENCED, question: "What does the procedure say about air freight?", status: "Insufficient Evidence", llm_called: false, model: null,
  reason: "relevant documents were found but none is currently valid approved evidence",
  excluded_sources: [{ doc_id: "SOP-DISR-001", doc_name: "Supply Disruption Response Procedure", version: 1, status: "stale_review_expired" }],
};

function renderAsk(handler: (c: Call) => ReturnType<typeof json> | undefined) {
  sessionStorage.setItem("nexus.identity", "U-BIZ-01");
  const backend = mockBackend(handler);
  window.history.pushState({}, "", "/ask");
  render(<App queryClient={makeQueryClient()} />);
  return backend;
}

beforeEach(() => sessionStorage.removeItem("nexus.ask.history"));
afterEach(() => vi.unstubAllGlobals());

describe("Ask Documents", () => {
  it("sends the question to POST /knowledge/ask and shows the evidenced answer with its sources", async () => {
    const { calls } = renderAsk((c) => c.path === "/knowledge/ask" ? json(200, EVIDENCED) : undefined);
    const user = userEvent.setup();
    const ask = await screen.findByRole("button", { name: "Ask documents" });
    expect(ask).toBeDisabled(); // at least 3 characters
    await user.type(screen.getByLabelText("Your question"), "When is expedited air freight allowed?");
    await user.click(ask);
    expect(await screen.findByText(/via LOG-AIR-01 is allowed/)).toBeInTheDocument();
    expect(calls.find((c) => c.path === "/knowledge/ask")!.body).toEqual({ question: "When is expedited air freight allowed?" });
    expect(screen.getAllByText("Evidenced").length).toBeGreaterThan(0);
    const sources = screen.getByText("Sources").closest("section")!;
    expect(within(sources).getByText("Supply Disruption Response Procedure")).toBeInTheDocument();
    expect(within(sources).getByText(/version 1 · Standard operating procedure · section 5 · page 5/)).toBeInTheDocument();
    expect(screen.getByText(/openai\/gpt-oss-120b/)).toBeInTheDocument();
  });

  it("a source opens the cited passage, evaluated on the answer's date", async () => {
    const { calls } = renderAsk((c) => {
      if (c.path === "/knowledge/ask") return json(200, EVIDENCED);
      if (decodeURIComponent(c.path).startsWith(`/knowledge/chunks/${CHUNK}`)) {
        return json(200, { chunk_id: CHUNK, doc_id: "SOP-DISR-001", version: 1, doc_name: "Supply Disruption Response Procedure", doc_type: "sop",
          approval_status: "approved", approved_by: "U-EXP-01", effective_date: "2026-02-01", review_due_date: "2027-03-31", expiry_date: null,
          page: 5, section_id: "s5", section_heading: "5. Expedited air freight", text: "For disruptions classified high or critical, expedited air freight is approved.",
          char_start: 0, char_end: 80, tags: [], index_build_id: "IB-test", in_active_index: true, validity: "usable", as_of: "2026-11-24" });
      }
      return undefined;
    });
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: /When is expedited air freight allowed during a supply disruption/ }));
    await user.click(await screen.findByRole("button", { name: /Supply Disruption Response Procedure.*score 0.653/ }));
    const drawer = await screen.findByRole("dialog");
    expect(await within(drawer).findByText(/expedited air freight is approved/)).toBeInTheDocument();
    expect(within(drawer).getByText(/Standard operating procedure/)).toBeInTheDocument();
    expect(calls.find((c) => c.path.includes("/knowledge/chunks/"))!.path).toContain("as_of=2026-11-24");
  });

  it("shows Not Evidenced honestly, with the backend's reason and no sources", async () => {
    renderAsk((c) => c.path === "/knowledge/ask" ? json(200, NOT_EVIDENCED) : undefined);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: /warranty period/ }));
    expect(await screen.findByText(/do not address the question/)).toBeInTheDocument();
    expect(screen.getAllByText("Not evidenced").length).toBeGreaterThan(0);
    expect(screen.queryByText("Sources")).not.toBeInTheDocument();
  });

  it("shows Insufficient Evidence with the excluded documents and their validity", async () => {
    renderAsk((c) => c.path === "/knowledge/ask" ? json(200, INSUFFICIENT) : undefined);
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Your question"), INSUFFICIENT.question);
    await user.click(screen.getByRole("button", { name: "Ask documents" }));
    expect(await screen.findByText("Relevant but not usable")).toBeInTheDocument();
    expect(screen.getByText("Stale: review overdue")).toBeInTheDocument();
    expect(screen.getByText(/no language model call was needed/)).toBeInTheDocument();
  });

  it("explains a rate limit with the backend's retry time", async () => {
    renderAsk((c) => c.path === "/knowledge/ask"
      ? json(429, { error_code: "llm_rate_limited", message: "the language model is temporarily unavailable" }, { "Retry-After": "12" }) : undefined);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: /approved supplier list/ }));
    expect(await screen.findByText("The language model is busy")).toBeInTheDocument();
    expect(screen.getByText(/about 12 seconds/)).toBeInTheDocument();
  });

  it("keeps this session's questions and can show a previous answer again", async () => {
    let n = 0;
    renderAsk((c) => c.path === "/knowledge/ask" ? json(200, n++ === 0 ? EVIDENCED : NOT_EVIDENCED) : undefined);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: /When is expedited air freight allowed during/ }));
    await screen.findByText(/via LOG-AIR-01 is allowed/);
    await user.click(screen.getByRole("button", { name: /warranty period for the V200/ }));
    await screen.findByText(/do not address the question/);
    const recent = screen.getByText("Recent questions").closest("section")!;
    await user.click(within(recent).getByRole("button", { name: /When is expedited air freight allowed\?/ }));
    await waitFor(() => expect(screen.getByText(/via LOG-AIR-01 is allowed/)).toBeInTheDocument());
  });
});
