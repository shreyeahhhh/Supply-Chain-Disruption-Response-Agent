import { describe, expect, it } from "vitest";
import type { RunHistory, RunSummary } from "@/api/types";
import { run, SOURCES } from "@/test/mockBackend";
import { activityFromHistory, DEFAULT_FILTERS, filterRuns, knowledgeHealth, mergeActivity, queueOrder } from "./derive";

const r = (o: Record<string, unknown>) => run(o) as unknown as RunSummary;

describe("filterRuns", () => {
  const runs = [r({ run_id: "1", status: "completed", submitted_by: "A" }), r({ run_id: "2", status: "manual_review", severity: "critical", submitted_by: "B" }),
    r({ run_id: "3", status: "awaiting_approval", affected_supplier_id: "SUP-X", affected_supplier_name: "Xylo Parts", submitted_by: "A" })];
  it("applies status, open, severity, supplier, mine and search filters", () => {
    expect(filterRuns(runs, { ...DEFAULT_FILTERS, status: "open" }, "A").map((x) => x.run_id)).toEqual(["2", "3"]);
    expect(filterRuns(runs, { ...DEFAULT_FILTERS, severity: "critical" }, "A").map((x) => x.run_id)).toEqual(["2"]);
    expect(filterRuns(runs, { ...DEFAULT_FILTERS, supplier: "SUP-X" }, "A").map((x) => x.run_id)).toEqual(["3"]);
    expect(filterRuns(runs, { ...DEFAULT_FILTERS, mineOnly: true }, "A").map((x) => x.run_id)).toEqual(["1", "3"]);
    expect(filterRuns(runs, { ...DEFAULT_FILTERS, search: "xylo" }, "A").map((x) => x.run_id)).toEqual(["3"]);
  });
  it("applies the submission period", () => {
    const old = r({ run_id: "old", created_at: "2020-01-01T00:00:00Z" });
    expect(filterRuns([old], { ...DEFAULT_FILTERS, period: "7d" }, null)).toEqual([]);
    expect(filterRuns([old], { ...DEFAULT_FILTERS, period: "all" }, null)).toHaveLength(1);
  });
});

it("queueOrder puts decisions first, then severity", () => {
  const rows = [r({ run_id: "c", status: "completed" }), r({ run_id: "h", status: "manual_review", severity: "high" }),
    r({ run_id: "k", status: "manual_review", severity: "critical" }), r({ run_id: "a", status: "awaiting_approval" })];
  expect(rows.sort(queueOrder).map((x) => x.run_id)).toEqual(["a", "k", "h", "c"]);
});

it("knowledgeHealth counts usable and flags approved documents that are not usable", () => {
  const h = knowledgeHealth(SOURCES.sources as never);
  expect(h).toMatchObject({ total: 2, approved: 2, usable: 1, indexed: 2 });
  expect(h.notUsable.map((d) => d.doc_id)).toEqual(["SOP-DISR-001"]);
});

describe("activity from run histories", () => {
  const history = {
    run: run({ run_id: "R1", case_id: "DEMO-001", created_at: "2026-12-01T09:00:00Z", updated_at: "2026-12-01T09:05:00Z" }),
    node_events: [
      { step: 5, node: "constraint_validation", status: "succeeded", route: "ok", finished_at: "2026-12-01T09:02:00Z", detail: { feasible: 2, scenarios: 3 } },
      { step: 7, node: "manager_approval", status: "succeeded", route: "approve", finished_at: "2026-12-01T09:04:00Z" },
      { step: 1, node: "signal_intake", status: "succeeded", route: "ok", finished_at: "2026-12-01T09:00:01Z" },
    ],
    decisions: [{ decision_seq: 1, decision: "approve", actor_id: "U-MGR-01", rationale: "Lowest risk.", decided_at: "2026-12-01T09:04:00Z" }],
    errors: [], consultations: [], generation_budgets: [], generation_attempts: [], review_cases: [],
  } as unknown as RunHistory;

  it("lists real events only, with actors and validation detail", () => {
    const items = activityFromHistory(history);
    expect(items.map((i) => i.title)).toEqual(["Disruption submitted", "Plans checked against company rules", "Plan approved"]);
    expect(items[1]!.detail).toBe("2 of 3 plans eligible for approval");
    expect(items[2]).toMatchObject({ actorId: "U-MGR-01", detail: "Lowest risk." });
  });

  it("merges newest first and returns nothing for no histories", () => {
    expect(mergeActivity([history])[0]!.title).toBe("Plan approved");
    expect(mergeActivity([])).toEqual([]);
  });

  it("reports intake rejections once", () => {
    const rejected = { ...history, node_events: [{ step: 1, node: "signal_intake", status: "failed", finished_at: "2026-12-01T09:00:01Z" }],
      decisions: [], errors: [{ step: 1, node: "signal_intake", error_code: "SCHEMA_INVALID", created_at: "2026-12-01T09:00:01Z" }] } as unknown as RunHistory;
    expect(activityFromHistory(rejected).filter((i) => i.kind === "error").map((i) => i.title)).toEqual(["Disruption report rejected"]);
  });
});
