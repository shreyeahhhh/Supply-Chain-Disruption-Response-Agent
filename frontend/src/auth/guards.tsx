import { useEffect, useRef, type ReactNode } from "react";
import { Navigate } from "react-router-dom";
import { useToast } from "@/components/ui";
import { useIdentity } from "./IdentityProvider";
import { can, ROLE_LABELS, type Capability } from "./permissions";

/** Requires a selected account; otherwise shows the account screen. After selection every user lands on Overview. */
export function RequireIdentity({ children }: { children: ReactNode }) {
  const { status } = useIdentity();
  if (status === "checking") return null;
  if (status !== "signed_in") return <Navigate to="/identify" replace />;
  return <>{children}</>;
}

/**
 * Pages a role cannot use are never linked from the sidebar. If one is opened directly (typed URL, old bookmark),
 * the user is taken to Overview with a short notice instead of a permission-denied page. This only mirrors the
 * backend: every API call is still authorised by the backend.
 */
export function RequireCapability({ capability, pageLabel, children }: {
  capability: Capability;
  pageLabel: string;
  children: ReactNode;
}) {
  const { user } = useIdentity();
  const allowed = can(user?.role, capability);
  if (!allowed) return <RedirectWithNotice pageLabel={pageLabel} roleLabel={user ? ROLE_LABELS[user.role] : "this"} />;
  return <>{children}</>;
}

function RedirectWithNotice({ pageLabel, roleLabel }: { pageLabel: string; roleLabel: string }) {
  const { notify } = useToast();
  const sent = useRef(false);
  useEffect(() => {
    if (sent.current) return;
    sent.current = true;
    notify({ tone: "info", title: `${pageLabel} is not available`,
      text: `The ${roleLabel} role does not include this area. You have been taken to Overview.` });
  }, [notify, pageLabel, roleLabel]);
  return <Navigate to="/" replace />;
}
