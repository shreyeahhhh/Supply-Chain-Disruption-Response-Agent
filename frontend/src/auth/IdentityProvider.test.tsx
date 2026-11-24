import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { App, makeQueryClient } from "@/app/App";
import { IDENTITIES, json, mockBackend } from "@/test/mockBackend";

function start(meHandler: (n: number) => ReturnType<typeof json> | "network") {
  sessionStorage.setItem("nexus.identity", "U-MGR-01");
  let n = 0;
  const backend = mockBackend((c) => {
    if (c.path !== "/me") return undefined;
    const r = meHandler(n++);
    if (r === "network") throw new TypeError("Failed to fetch");
    return r;
  });
  window.history.pushState({}, "", "/");
  render(<App queryClient={makeQueryClient()} />);
  return backend;
}

afterEach(() => { vi.unstubAllGlobals(); sessionStorage.clear(); });

describe("identity restore", () => {
  it("keeps the selection through a transient failure (e.g. a request aborted by navigation) and retries", async () => {
    start((n) => (n === 0 ? "network" : json(200, { ...IDENTITIES[0], active: true })));
    expect((await screen.findAllByText("Supply-Chain Manager A", {}, { timeout: 4000 })).length).toBeGreaterThan(0);
    expect(sessionStorage.getItem("nexus.identity")).toBe("U-MGR-01");
  });

  it("drops the selection only when the backend rejects it (401)", async () => {
    start(() => json(401, { error_code: "unauthenticated", message: "unknown user" }));
    expect(await screen.findByText(/no longer valid/)).toBeInTheDocument();
    expect(sessionStorage.getItem("nexus.identity")).toBeNull();
  });

  it("after repeated failures it asks to select again but does not erase the stored selection", { timeout: 15000 }, async () => {
    start(() => json(503, { error_code: "unavailable", message: "starting" }));
    await waitFor(() => expect(screen.getByText(/could not be reached to confirm your identity/)).toBeInTheDocument(), { timeout: 10000 });
    expect(sessionStorage.getItem("nexus.identity")).toBe("U-MGR-01");
  });
});
