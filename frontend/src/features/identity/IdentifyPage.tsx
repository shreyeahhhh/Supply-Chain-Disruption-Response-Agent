/**
 * Entry page: the NEXUS product introduction (hero, response-flow diagram, how a case moves) followed by account
 * selection. Accounts come from GET /identities; a typed user id is verified with GET /me before it is used.
 * Selecting an account identifies the user to the backend; it is NOT authentication, and the page says so. The data
 * in this environment is synthetic, which is disclosed once. After Continue every user lands on Overview.
 */
import { useRef, useState, type FormEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { Navigate, useNavigate } from "react-router-dom";
import {
  ArrowDown, ArrowRight, BookOpenCheck, Briefcase, Check, ClipboardCheck, FilePlus2, FileSearch, FileText, GitBranch, History,
  KeyRound, ServerCog, ShieldAlert, ShieldCheck, Truck, UserCheck, type LucideIcon,
} from "lucide-react";
import { ApiError } from "@/api/client";
import { identityApi } from "@/api/endpoints";
import type { Identity, Role } from "@/api/types";
import { useIdentity } from "@/auth/IdentityProvider";
import { ROLE_LABELS, ROLE_ORDER, ROLE_SUMMARIES } from "@/auth/permissions";
import { Wordmark } from "@/components/layout/Logo";
import { Button, Callout, ErrorState, Skeleton, TextField } from "@/components/ui";
import { cx } from "@/lib/cx";
import { ENVIRONMENT, IS_WALKTHROUGH } from "@/lib/environment";
import { personName } from "@/lib/format";
import { ProcessDiagram } from "./ProcessDiagram";
import s from "./landing.module.css";

const ROLE_ICONS: Record<Role, LucideIcon> = {
  supply_chain_manager: ClipboardCheck,
  business_user: Briefcase,
  domain_expert: BookOpenCheck,
  compliance_reviewer: ShieldCheck,
  administrator: ServerCog,
};

/** What each role's workspace is for, in one line. */
export const ROLE_FOCUS: Record<Role, string> = {
  supply_chain_manager: "Decide on response plans, most urgent first",
  business_user: "Report a disruption and follow its progress",
  domain_expert: "Consultations, approved documents and their validity",
  compliance_reviewer: "Decisions, evidence and the audit trail, read-only",
  administrator: "Service readiness, document index and workflow health",
};

const STEPS: Array<{ icon: LucideIcon; title: string; text: string }> = [
  { icon: FilePlus2, title: "Report", text: "Supplier, item, quantity and required date." },
  { icon: Truck, title: "Context", text: "Supplier capacity, stock and logistics options." },
  { icon: FileSearch, title: "Evidence", text: "Approved documents, cited by passage." },
  { icon: GitBranch, title: "Scenarios", text: "Alternative response plans are drafted." },
  { icon: ShieldCheck, title: "Validation", text: "Stock, date, spend and supplier checks." },
  { icon: UserCheck, title: "Decision", text: "A manager approves, rejects or asks for more." },
  { icon: History, title: "Report & audit", text: "Final report and a complete decision record." },
];

export function IdentifyPage() {
  const { status, signIn, notice: signOutNotice } = useIdentity();
  const navigate = useNavigate();
  const [selected, setSelected] = useState<string | null>(null);
  const [manual, setManual] = useState(false);
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const rolesRef = useRef<HTMLHeadingElement>(null);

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
  const toRoles = () => {
    const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    rolesRef.current?.scrollIntoView?.({ behavior: reduce ? "auto" : "smooth", block: "start" });
    rolesRef.current?.focus({ preventScroll: true });
  };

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
    <div className={s.landing}>
      <section className={s.hero} aria-labelledby="hero-title">
        <div className={s.topbar}>
          <Wordmark inverse />
          <span className={s.env} title={ENVIRONMENT.title}>{IS_WALKTHROUGH ? ENVIRONMENT.label : "Synthetic environment"}</span>
        </div>
        <div className={s.heroGrid}>
          <div className={s.heroText}>
            <p className={s.eyebrow}>Supply-chain disruption response</p>
            <h1 id="hero-title" className={s.heroTitle}>From disruption signal to an approved, evidenced response.</h1>
            <p className={s.heroSub}>NEXUS gathers supplier context and approved documents, drafts response plans and checks each one
              against company rules. Your managers make the decision.</p>
            <div className={s.heroActions}>
              <button type="button" className={s.ctaPrimary} onClick={toRoles}>Choose a role <ArrowDown size={16} aria-hidden="true" /></button>
              <a href="#how" className={s.ctaGhost}>How it works</a>
            </div>
          </div>
          <div className={s.heroVisual}><ProcessDiagram /></div>
        </div>
      </section>

      <section id="how" className={s.how} aria-labelledby="how-title">
        <h2 id="how-title" className={s.sectionTitle}>How a case moves through NEXUS</h2>
        <ol className={s.steps}>
          {STEPS.map((st, i) => {
            const Icon = st.icon;
            return (
              <li key={st.title} className={s.step}>
                <span className={s.stepIcon} aria-hidden="true"><Icon size={18} /></span>
                <span className={s.stepNo}>{String(i + 1).padStart(2, "0")}</span>
                <span className={s.stepTitle}>{st.title}</span>
                <span className={s.stepText}>{st.text}</span>
              </li>
            );
          })}
        </ol>
        <p className={s.howNote}><FileText size={14} aria-hidden="true" /> When evidence or feasibility falls short, the case goes to further review instead of a decision.</p>
      </section>

      <form id="roles" className={s.roles} onSubmit={onSubmit} aria-labelledby="identify-title">
        <div className={s.rolesInner}>
          <header className={s.rolesHead}>
            <h2 id="identify-title" ref={rolesRef} tabIndex={-1} className={s.rolesTitle}>Choose an account</h2>
            <p className={s.rolesSub}>Each role opens its own workspace. You can switch roles at any time.</p>
          </header>

          <div className={s.notice} role="note">
            <ShieldAlert size={15} aria-hidden="true" />
            <span><strong>Identification only, not authentication.</strong> Anyone with access to this environment can
              choose any account.</span>
          </div>

          {signOutNotice && <Callout tone="info">{signOutNotice}</Callout>}

          {!manualMode && directory.isLoading && (
            <div className={s.grid} aria-busy="true" aria-label="Loading accounts">
              {[0, 1, 2, 3, 4].map((i) => <Skeleton key={i} height={96} />)}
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
                    <span className={s.cardTop}>
                      <span className={s.cardIcon} aria-hidden="true"><Icon size={18} /></span>
                      <span className={s.cardCheck} aria-hidden="true">{isSelected && <Check size={13} />}</span>
                    </span>
                    <span className={s.cardRole}>{ROLE_LABELS[a.role]}</span>
                    <span className={s.cardFocus}>{ROLE_FOCUS[a.role]}</span>
                    <span className={s.cardName}>{personName(a.display_name)} · <span className="nx-mono">{a.user_id}</span></span>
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

        <footer className={cx(s.actionBar, (chosen || manualMode) && s.actionSticky)}>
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

      <footer className={s.foot}>
        <span>Synthetic environment · all cases, suppliers and documents are synthetic</span>
        <span>Account selection identifies you to the backend; every request is permission-checked.</span>
      </footer>
    </div>
  );
}
