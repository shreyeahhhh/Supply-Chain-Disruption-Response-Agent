/**
 * Account selection (one screen for every role).
 *
 * Accounts come from GET /identities; a typed user id is verified with GET /me before it is used. Selecting an
 * account identifies the user to the backend; it is NOT authentication, and the screen says so. The data in this
 * environment is synthetic, which is disclosed on the brand panel. After Continue every user lands on Overview.
 */
import { useState, type FormEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { Navigate, useNavigate } from "react-router-dom";
import {
  ArrowRight, BookOpenCheck, Briefcase, Check, ClipboardCheck, KeyRound, ServerCog, ShieldAlert, ShieldCheck,
  type LucideIcon,
} from "lucide-react";
import { ApiError } from "@/api/client";
import { identityApi } from "@/api/endpoints";
import type { Identity, Role } from "@/api/types";
import { useIdentity } from "@/auth/IdentityProvider";
import { ROLE_LABELS, ROLE_ORDER, ROLE_SUMMARIES } from "@/auth/permissions";
import { Wordmark } from "@/components/layout/Logo";
import { Button, Callout, ErrorState, Skeleton, TextField } from "@/components/ui";
import { cx } from "@/lib/cx";
import { personName } from "@/lib/format";
import s from "./identify.module.css";

const ROLE_ICONS: Record<Role, LucideIcon> = {
  supply_chain_manager: ClipboardCheck,
  business_user: Briefcase,
  domain_expert: BookOpenCheck,
  compliance_reviewer: ShieldCheck,
  administrator: ServerCog,
};

const FLOW = ["Signal", "Evidence", "Scenarios", "Validation", "Decision"];

export function IdentifyPage() {
  const { status, signIn, notice: signOutNotice } = useIdentity();
  const navigate = useNavigate();
  const [selected, setSelected] = useState<string | null>(null);
  const [manual, setManual] = useState(false);
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const directory = useQuery({
    queryKey: ["identities"],
    queryFn: ({ signal }) => identityApi.identities(signal),
    retry: (count, err) => !(err instanceof ApiError && err.status === 404) && count < 1,
  });
  const disabled = directory.error instanceof ApiError && directory.error.status === 404;
  const manualMode = manual || disabled;

  if (status === "signed_in") return <Navigate to="/" replace />;

  const accounts = ROLE_ORDER.flatMap((role) => (directory.data?.identities ?? []).filter((i) => i.role === role));
  const chosen = accounts.find((a) => a.user_id === selected) ?? null;
  const candidate = manualMode ? typed.trim() : selected;

  const onSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!candidate) return;
    setBusy(true);
    setError(null);
    try {
      await signIn(candidate);
      navigate("/", { replace: true }); // every role starts on Overview
    } catch (err) {
      setError(err instanceof ApiError
        ? (err.status === 401 ? "This account is not recognised or is inactive." : err.message)
        : "The account could not be verified.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className={s.page}>
      <aside className={s.brandPanel}>
        <div className={s.brandTop}>
          <Wordmark inverse />
          <span className={s.mobileNote}>Synthetic environment</span>
        </div>
        <div className={s.brandBody}>
          <p className={s.brandEyebrow}>Disruption Response &amp; Decision Platform</p>
          <h1 className={s.brandTitle}>Connecting supply-chain signals, evidence and decisions.</h1>
          <ol className={s.flow} aria-label="How a disruption is handled">
            {FLOW.map((step, i) => (
              <li key={step}><span className={s.flowIndex}>{i + 1}</span>{step}</li>
            ))}
          </ol>
          <p className={s.brandText}>Every response plan is grounded in approved documents, checked deterministically and
            approved by a supply-chain manager.</p>
        </div>
        <p className={s.brandFoot}>Synthetic environment · all cases, suppliers and documents are synthetic</p>
      </aside>

      <form className={s.formPanel} onSubmit={onSubmit} aria-labelledby="identify-title">
        <div className={s.formScroll}>
          <div className={s.formInner}>
            <header className={s.formHeader}>
              <h2 id="identify-title" className={s.title}>Choose an account</h2>
              <p className={s.subtitle}>Your role determines what you can see and do.</p>
            </header>

            <div className={s.notice} role="note">
              <ShieldAlert size={15} aria-hidden="true" />
              <span><strong>Identification only, not authentication.</strong> Anyone with access to this environment can
                choose any account.</span>
            </div>

            {signOutNotice && <Callout tone="info">{signOutNotice}</Callout>}

            {!manualMode && directory.isLoading && (
              <div className={s.grid} aria-busy="true" aria-label="Loading accounts">
                {[0, 1, 2, 3, 4].map((i) => <Skeleton key={i} height={60} />)}
              </div>
            )}

            {!manualMode && directory.isError && (
              <ErrorState error={directory.error} title="Accounts could not be loaded" onRetry={() => void directory.refetch()} />
            )}

            {!manualMode && accounts.length > 0 && (
              <fieldset className={s.grid}>
                <legend className="nx-visually-hidden">Accounts</legend>
                {accounts.map((a: Identity) => {
                  const Icon = ROLE_ICONS[a.role];
                  const isSelected = selected === a.user_id;
                  return (
                    <label key={a.user_id} className={cx(s.card, isSelected && s.cardSelected)}>
                      <input type="radio" name="account" value={a.user_id} checked={isSelected}
                             onChange={() => { setSelected(a.user_id); setError(null); }} />
                      <span className={s.cardIcon} aria-hidden="true"><Icon size={18} /></span>
                      <span className={s.cardText}>
                        <span className={s.cardRole}>{ROLE_LABELS[a.role]}</span>
                        <span className={s.cardName}>{personName(a.display_name)} · <span className="nx-mono">{a.user_id}</span></span>
                      </span>
                      <span className={s.cardCheck} aria-hidden="true">{isSelected && <Check size={14} />}</span>
                    </label>
                  );
                })}
              </fieldset>
            )}

            {manualMode && (
              <div className={s.manual}>
                {disabled && <Callout tone="info">The account directory is turned off on this backend. Enter a user ID.</Callout>}
                <TextField label="User ID" placeholder="e.g. U-MGR-01" value={typed} autoComplete="off" spellCheck={false}
                           autoFocus hint="Checked with the backend before it is used."
                           onChange={(e) => { setTyped(e.target.value); setError(null); }} />
              </div>
            )}

            {error && <Callout tone="danger">{error}</Callout>}
          </div>
        </div>

        <footer className={s.actionBar}>
          <div className={s.actionInner}>
            <div className={s.actionSummary} aria-live="polite">
              {manualMode ? (
                !disabled && (
                  <button type="button" className={s.linkButton} onClick={() => { setManual(false); setTyped(""); setError(null); }}>
                    Back to account list
                  </button>
                )
              ) : chosen ? (
                <>
                  <span className={s.actionRole}>{ROLE_LABELS[chosen.role]}</span>
                  <span className={s.actionText}>{ROLE_SUMMARIES[chosen.role]}</span>
                </>
              ) : (
                <button type="button" className={s.linkButton} onClick={() => { setManual(true); setError(null); }}>
                  <KeyRound size={14} aria-hidden="true" /> Enter a user ID instead
                </button>
              )}
            </div>
            <Button type="submit" variant="primary" loading={busy} disabled={!candidate} className={s.continue}
                    icon={busy ? undefined : <ArrowRight size={16} />}>
              {!manualMode && chosen ? `Continue as ${personName(chosen.display_name)}` : "Continue"}
            </Button>
          </div>
        </footer>
      </form>
    </div>
  );
}
