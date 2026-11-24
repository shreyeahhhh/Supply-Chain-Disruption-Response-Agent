import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { App, makeQueryClient } from "@/app/App";
import { json, mockBackend, runDetail } from "@/test/mockBackend";
import fixture from "@/test/fixtures/report_case_verify.json";
import { supportingEvidence } from "./ReportTab";

// A real report produced by the backend for a synthetic verification case (separate storage, never the demo data).
const REPORT = fixture as { run_id: string; created_at: string; report: Record<string, unknown> };
const RUN_ID = REPORT.run_id;

function renderReport(userId: string) {
  sessionStorage.setItem("nexus.identity", userId);
  const detail = runDetail({ run_id: RUN_ID, case_id: "CASE-VERIFY-001", status: "completed", current_node: null, report_available: true,
    selected_scenario_id: REPORT.report.selected_scenario && (REPORT.report.selected_scenario as { scenario_id: string }).scenario_id });
  const backend = mockBackend((c) => {
    if (c.path === `/runs/${RUN_ID}`) return json(200, detail);
    if (c.path === `/runs/${RUN_ID}/report`) return json(200, REPORT);
    return undefined;
  }, { runs: [detail] });
  window.history.pushState({}, "", `/cases/${RUN_ID}?tab=report`);
  render(<App queryClient={makeQueryClient()} />);
  return backend;
}

afterEach(() => vi.unstubAllGlobals());

describe("Final report", () => {
  it("renders every section from the stored report", async () => {
    renderReport("U-CMP-01"); // compliance reviewers read reports
    const report = await screen.findByRole("article", { name: "Final report" });
    for (const title of ["1. Case details", "2. Approved response plan", "3. Supporting documents", "4. Checks against company rules",
      "5. Manager decision", "6. Other plans that passed every check", "Technical details"]) {
      expect(within(report).getByText(title)).toBeInTheDocument();
    }
    expect(within(report).getByText("$41,500")).toBeInTheDocument();
    expect(within(report).getByText("1.625")).toBeInTheDocument(); // stored risk score, not re-rounded
    expect(within(report).getByText(/Verification approval: lowest cost and lowest risk/)).toBeInTheDocument();
    expect(within(report).getByText("Supply-Chain Manager A (U-MGR-01)")).toBeInTheDocument();
    expect(within(report).getByText("openai/gpt-oss-120b (groq)")).toBeInTheDocument();
    expect(within(report).getByText("$50,000")).toBeInTheDocument(); // approved spend limit from case cents
    expect(within(report).getByRole("button", { name: /Print or save as PDF/ })).toBeInTheDocument();
  });

  it("lists each cited passage once, with what it supports", () => {
    const evidence = supportingEvidence(REPORT.report.selected_scenario as Record<string, unknown>);
    expect(evidence.map((e) => e.chunk_id.split(":").slice(1).join(":"))).toEqual([
      "SOP-DISR-001:v1:s3:c0", "CTR-AURORA-2026:v2:s3:c0", "SOP-DISR-001:v1:s5:c0", "SOP-DISR-001:v1:s4:c0"]);
    expect(evidence[1]!.usedFor).toEqual(["action 1", "action 2"]);
    expect(evidence[0]!.usedFor).toEqual(["on-hand stock use"]);
  });
});
