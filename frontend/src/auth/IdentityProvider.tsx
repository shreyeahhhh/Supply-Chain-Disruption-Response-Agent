/**
 * Demo identity (decision A9): the user selects a seeded identity; the backend validates it on every request.
 * This is identification for demonstration, NOT authentication. The selection is kept in sessionStorage
 * (this browser tab only) and re-verified with GET /me when the app loads.
 */
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { ApiError, configureClient } from "@/api/client";
import { identityApi } from "@/api/endpoints";
import type { Me } from "@/api/types";

const STORAGE_KEY = "nexus.identity";
export const RESTORE_RETRIES = 3;
export const RESTORE_BACKOFF_MS = 500;

type Status = "checking" | "signed_out" | "signed_in";

interface IdentityContextValue {
  status: Status;
  user: Me | null;
  /** Reason the last identity was dropped (e.g. the backend no longer accepts it). */
  notice: string | null;
  signIn: (userId: string) => Promise<Me>;
  signOut: (notice?: string) => void;
}

const IdentityContext = createContext<IdentityContextValue | null>(null);

export function IdentityProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [user, setUser] = useState<Me | null>(null);
  const [status, setStatus] = useState<Status>(() => (sessionStorage.getItem(STORAGE_KEY) ? "checking" : "signed_out"));
  const [notice, setNotice] = useState<string | null>(null);
  const userRef = useRef<Me | null>(null);

  const signOut = useCallback((reason?: string) => {
    sessionStorage.removeItem(STORAGE_KEY);
    userRef.current = null;
    setUser(null);
    setStatus("signed_out");
    setNotice(reason ?? null);
    queryClient.clear();
  }, [queryClient]);

  useEffect(() => {
    configureClient({
      identity: () => userRef.current?.user_id ?? null,
      onUnauthenticated: (error: ApiError) => signOut(`The backend rejected the selected identity: ${error.message}`),
    });
  }, [signOut]);

  const signIn = useCallback(async (userId: string) => {
    const me = await identityApi.me(userId.trim()); // throws ApiError (401) for unknown or inactive ids
    sessionStorage.setItem(STORAGE_KEY, me.user_id);
    userRef.current = me;
    setUser(me);
    setNotice(null);
    setStatus("signed_in");
    queryClient.clear();
    return me;
  }, [queryClient]);

  useEffect(() => {
    const stored = sessionStorage.getItem(STORAGE_KEY);
    if (!stored) return;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    // Only the backend's 401 means the identity is no longer valid. A transient failure (a request aborted by
    // a page navigation or reload, the backend restarting, a 5xx) must not erase the stored selection.
    const verify = (attempt: number) => {
      identityApi.me(stored)
        .then((me) => {
          if (cancelled) return;
          userRef.current = me;
          setUser(me);
          setStatus("signed_in");
        })
        .catch((error: unknown) => {
          if (cancelled) return;
          if (error instanceof ApiError && error.status === 401) {
            signOut("Your previous identity is no longer valid. Please select an identity again.");
          } else if (attempt < RESTORE_RETRIES) {
            timer = setTimeout(() => verify(attempt + 1), RESTORE_BACKOFF_MS * 2 ** attempt);
          } else {
            setStatus("signed_out"); // the stored selection is kept, so a reload retries it
            setNotice("The NEXUS backend could not be reached to confirm your identity. Check that it is running, then select an identity.");
          }
        });
    };
    verify(0);
    return () => { cancelled = true; if (timer) clearTimeout(timer); };
  }, [signOut]);

  const value = useMemo(() => ({ status, user, notice, signIn, signOut }), [status, user, notice, signIn, signOut]);
  return <IdentityContext.Provider value={value}>{children}</IdentityContext.Provider>;
}

export function useIdentity(): IdentityContextValue {
  const ctx = useContext(IdentityContext);
  if (!ctx) throw new Error("useIdentity must be used inside <IdentityProvider>");
  return ctx;
}
