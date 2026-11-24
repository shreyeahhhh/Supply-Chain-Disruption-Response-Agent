/**
 * Minimal fake of the backend HTTP contract for component tests. Responses follow the real T10 shapes (plus the
 * documented A1/A2/A4 additions); tests against the real FastAPI backend are done in the browser.
 */
import { vi } from "vitest";

export const IDENTITIES = [
  { user_id: "U-MGR-01", display_name: "Demo Supply-Chain Manager A (synthetic)", role: "supply_chain_manager" },
  { user_id: "U-EXP-01", display_name: "Demo Domain Expert (synthetic)", role: "domain_expert" },
  { user_id: "U-BIZ-01", display_name: "Demo Business User (synthetic)", role: "business_user" },
  { user_id: "U-ADM-01", display_name: "Demo Administrator (synthetic)", role: "administrator" },
  { user_id: "U-CMP-01", display_name: "Demo Compliance Reviewer (synthetic)", role: "compliance_reviewer" },
];
export const NOTICE = "Demonstration identification only. This is not authentication: anyone with access to this "
  + "environment can select any identity.";

const NOW = new Date().toISOString();

export function run(overrides: Record<string, unknown> = {}) {
  return {
    run_id: "11111111-1111-4111-8111-111111111111", case_id: "DEMO-001", status: "awaiting_approval",
    current_node: "manager_approval", submitted_by: "U-BIZ-01", created_at: NOW, updated_at: NOW,
    severity: "high", disruption_type: "supplier_plant_shutdown", affected_supplier_id: "SUP-AURORA",
    affected_supplier_name: "Aurora Precision Valves (synthetic)", affected_item_id: "ITEM-VALVE-200",
    affected_item_description: "Industrial control valve (synthetic)", signal_date: "2026-12-01",
    required_by_date: "2026-12-15", required_demand_units: 1000, ...overrides,
  };
}

/** Full RunDetail shape (T10 GET /runs/{id}); empty sections unless overridden. */
export function runDetail(overrides: Record<string, unknown> = {}) {
  return {
    ...run(), counters: { budget_seq: 1, attempt_in_budget: 1, max_scenario_attempts: 3, manual_review_retries_used: 0,
      max_manual_review_retries: 1 },
    case: null, data_flags: [], evidence: {}, scenarios: [], feasible_scenario_ids: [], comparison: null,
    pending_action: null, selected_scenario_id: null, manual_review: null, error: null, report_available: false,
    config: {}, supplier_context: null, ...overrides,
  };
}

export const SOURCES = {
  as_of: "2026-12-01",
  active_index_build: { index_build_id: "IB-test", embedding_model: "sentence-transformers/all-MiniLM-L6-v2" },
  sources: [
    { doc_id: "CTR-AURORA-2026", version: 2, name: "Master Supply Agreement", doc_type: "contract", approval_status: "approved",
      approved_by: "U-EXP-01", effective_date: "2026-01-01", review_due_date: "2027-06-30", expiry_date: null, validity: "usable", indexed: true },
    { doc_id: "SOP-DISR-001", version: 1, name: "Supply Disruption Response Procedure", doc_type: "sop", approval_status: "approved",
      approved_by: "U-EXP-01", effective_date: "2026-02-01", review_due_date: "2027-03-31", expiry_date: null, validity: "stale_review_expired", indexed: true },
  ],
};

export interface Call {
  method: string;
  path: string;
  headers: Record<string, string>;
  body: unknown;
}

type Result = { status: number; body?: unknown; headers?: Record<string, string> };
/** A handler may return a promise to hold a request open (e.g. to test loading states). */
type Handler = (call: Call) => Result | undefined | Promise<Result | undefined>;

export function json(status: number, body: unknown, headers: Record<string, string> = {}) {
  return { status, body, headers };
}

/** Installs a fetch stub. Unhandled paths fall back to sensible defaults (empty data), then 404. */
export function mockBackend(handler: Handler = () => undefined, opts: { directoryEnabled?: boolean; runs?: unknown[] } = {}) {
  const calls: Call[] = [];
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(String(input), "http://localhost");
    const headers = Object.fromEntries(Object.entries((init?.headers ?? {}) as Record<string, string>));
    let body: unknown = init?.body;
    if (typeof body === "string") { try { body = JSON.parse(body); } catch { /* keep text */ } }
    const call: Call = { method: init?.method ?? "GET", path: url.pathname.replace(/^\/api/, "") + url.search, headers, body };
    calls.push(call);
    const result = (await handler(call)) ?? defaults(call, opts.directoryEnabled ?? true, opts.runs ?? []);
    return new Response(result.body === undefined ? "" : JSON.stringify(result.body), {
      status: result.status, headers: { "Content-Type": "application/json", ...(result.headers ?? {}) },
    });
  });
  vi.stubGlobal("fetch", fetchMock);
  return { calls, fetchMock };
}

function defaults(call: Call, directoryEnabled: boolean, runs: unknown[]) {
  const path = call.path.split("?")[0]!;
  if (path === "/identities") {
    return directoryEnabled ? json(200, { notice: NOTICE, identities: IDENTITIES })
      : json(404, { error_code: "not_found", message: "the demo identity directory is disabled" });
  }
  if (path === "/me") {
    const id = call.headers["X-User-Id"];
    const user = IDENTITIES.find((u) => u.user_id === id);
    return user ? json(200, { ...user, active: true }) : json(401, { error_code: "unauthenticated", message: "unknown user" });
  }
  if (path === "/runs") {
    const status = new URLSearchParams(call.path.split("?")[1] ?? "").get("status");
    return json(200, status ? runs.filter((r) => (r as { status: string }).status === status) : runs);
  }
  const history = path.match(/^\/runs\/([^/]+)\/history$/);
  if (history) {
    const r = runs.find((x) => (x as { run_id: string }).run_id === history[1]) ?? run();
    return json(200, { run: r, node_events: [], errors: [], generation_budgets: [], generation_attempts: [], decisions: [],
      review_cases: [], consultations: [] });
  }
  const detail = path.match(/^\/runs\/([^/]+)$/);
  if (detail) {
    const r = runs.find((x) => (x as { run_id: string }).run_id === detail[1]);
    return r ? json(200, runDetail(r as Record<string, unknown>))
      : json(404, { error_code: "not_found", message: "unknown run" });
  }
  if (path === "/knowledge/sources") return json(200, SOURCES);
  if (path === "/ready") {
    return json(200, { ready: true, components: {
      database: { status: "ok", journal_mode: "wal", schema_version: 2 }, checkpointer: { status: "ok" },
      groq_api_key: { status: "ok", model: "openai/gpt-oss-120b" },
      embedding_model: { status: "configured", model: "sentence-transformers/all-MiniLM-L6-v2" },
      vector_index: { status: "ok", index_build_id: "IB-test" } },
      config: { groq_model: "openai/gpt-oss-120b", groq_api_key_configured: true, chunk_size: 700, top_k: 3 } });
  }
  return json(404, { error_code: "not_found", message: "not found" });
}
