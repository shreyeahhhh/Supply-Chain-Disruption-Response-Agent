import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, configureClient, request } from "./client";
import { json, mockBackend } from "@/test/mockBackend";

afterEach(() => {
  vi.unstubAllGlobals();
  configureClient({ identity: () => null, onUnauthenticated: () => undefined });
});

describe("api client", () => {
  it("sends the configured identity as X-User-Id and calls the proxied path", async () => {
    const { calls } = mockBackend(() => json(200, [{ run_id: "r" }]));
    configureClient({ identity: () => "U-MGR-01", onUnauthenticated: () => undefined });
    await request("/runs", { query: { status: "awaiting_approval", limit: 5, case_id: undefined } });
    expect(calls[0]!.headers["X-User-Id"]).toBe("U-MGR-01");
    expect(calls[0]!.path).toBe("/runs?status=awaiting_approval&limit=5");
  });

  it("normalises the backend error body into ApiError", async () => {
    mockBackend(() => json(422, { error_code: "invalid_input", message: "the signal file must be a .json file",
      details: [{ code: "INVALID_FILE_TYPE" }], run_id: "abc" }));
    const err = (await request("/cases", { method: "POST", form: new FormData() }).catch((e) => e)) as ApiError;
    expect(err).toBeInstanceOf(ApiError);
    expect(err).toMatchObject({ status: 422, code: "invalid_input", message: "the signal file must be a .json file",
      runId: "abc" });
    expect(err.details[0]).toEqual({ code: "INVALID_FILE_TYPE" });
  });

  it("reports an unreachable backend as network_error", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("Failed to fetch"); }));
    const err = await request("/runs").catch((e) => e);
    expect(err).toMatchObject({ status: 0, code: "network_error" });
  });

  it("signals 401 globally unless the call is quiet", async () => {
    const onUnauthenticated = vi.fn();
    configureClient({ identity: () => "U-OLD", onUnauthenticated });
    mockBackend(() => json(401, { error_code: "unauthenticated", message: "unknown user" }));
    await request("/runs").catch(() => undefined);
    expect(onUnauthenticated).toHaveBeenCalledTimes(1);
    await request("/me", { identity: "U-X", quiet401: true }).catch(() => undefined);
    expect(onUnauthenticated).toHaveBeenCalledTimes(1);
  });

  it("parses Retry-After for rate limits", async () => {
    mockBackend(() => json(429, { error_code: "llm_rate_limited", message: "busy" }, { "Retry-After": "8" }));
    const err = await request("/knowledge/ask", { json: { question: "q" } }).catch((e) => e);
    expect(err).toMatchObject({ status: 429, code: "llm_rate_limited", retryAfterS: 8 });
  });

  it("never sends an identity when explicitly told not to", async () => {
    const { calls } = mockBackend();
    configureClient({ identity: () => "U-MGR-01", onUnauthenticated: () => undefined });
    await request("/identities", { identity: null });
    expect(calls[0]!.headers["X-User-Id"]).toBeUndefined();
  });
});
