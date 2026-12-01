/**
 * Entry page, one screen: a full-bleed port photograph under a navy shade; the NEXUS brand lockup, the value line, an
 * animated example agent run and four facts on the left; the account panel on the right. Accounts come from GET /identities; a typed user id is verified with GET /me before
 * it is used. Selecting an account identifies the user to the backend; it is NOT authentication, and the page says so.
 * The data in this environment is synthetic, which is disclosed once. After Continue every user lands on Overview.
 */
import { useEffect, useState, type FormEvent } from "react";
import { useQuery } from "@tanstack/react-query";
import { Navigate, useNavigate } from "react-router-dom";
import {
  ArrowRight, BookOpenCheck, Briefcase, Check, ClipboardCheck, FileSearch, GitBranch, KeyRound, Radio, ServerCog,
  ShieldAlert, ShieldCheck, Truck, UserCheck, type LucideIcon,
} from "lucide-react";
import { ApiError } from "@/api/client";
import { identityApi } from "@/api/endpoints";
import type { Identity, Role } from "@/api/types";
import { useIdentity } from "@/auth/IdentityProvider";
import { ROLE_LABELS, ROLE_ORDER, ROLE_SUMMARIES } from "@/auth/permissions";
import { LogoMark } from "@/components/layout/Logo";
import { Button, Callout, ErrorState, Skeleton, TextField } from "@/components/ui";
import { cx } from "@/lib/cx";
import { ENVIRONMENT, IS_WALKTHROUGH } from "@/lib/environment";
import { personName } from "@/lib/format";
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
  domain_expert: "Approve documents; advise on reviews",
  compliance_reviewer: "Decisions, evidence and audit trail, read-only",
  administrator: "Users, settings and platform health",
};

/** An example run of the agent, shown as it would progress (the walkthrough's synthetic Aurora case). */
const RUN: Array<{ icon: LucideIcon; title: string; detail: string }> = [
  { icon: Radio, title: "Disruption received", detail: "Aurora Valves · plant shutdown" },
  { icon: Truck, title: "Supplier context", detail: "Capacity, stock, freight" },
  { icon: FileSearch, title: "Evidence retrieved", detail: "Contract, SOP, supplier policy" },
  { icon: GitBranch, title: "Plans drafted", detail: "Alternatives from the model" },
  { icon: ShieldCheck, title: "Rules checked", detail: "Stock · date · spend · supplier" },
  { icon: UserCheck, title: "Awaiting manager", detail: "Ranked, ready to decide" },
];

const FACTS: Array<{ value: string; label: string }> = [
  { value: "8", label: "agent steps, restart-safe" },
  { value: "4", label: "rule checks on every plan" },
  { value: "100%", label: "of claims checked against approved documents" },
  { value: "0", label: "plans approved without a manager" },
];

function useRunStep(length: number) {
  const reduce = typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  const [step, setStep] = useState(reduce ? length : 0);
  useEffect(() => {
    if (reduce) return;
    // advance one step at a time, hold on the finished run, then start again
    const id = window.setInterval(() => setStep((n) => (n >= length + 2 ? 0 : n + 1)), 1100);
    return () => window.clearInterval(id);
  }, [length, reduce]);
  return Math.min(step, length);
}

function AgentRun() {
  const step = useRunStep(RUN.length);
  const done = step >= RUN.length;
  return (
    <div className={s.run} aria-hidden="true">
      <div className={s.runHead}>
        <span className={cx(s.runPulse, done && s.runPulseDone)} />
        <span className={s.runTitle}>{done ? "Response ready for decision" : "Agent working"}</span>
        <span className={s.runTag}>Example · synthetic case</span>
      </div>
      <ol className={s.runSteps}>
        {RUN.map((r, i) => {
          const Icon = r.icon;
          const state = i < step ? "done" : i === step ? "active" : "todo";
          return (
            <li key={r.title} className={cx(s.runStep, s[state])}>
              <span className={s.runIcon}>{state === "done" ? <Check size={13} /> : <Icon size={13} />}</span>
              <span className={s.runText}><span className={s.runStepTitle}>{r.title}</span><span className={s.runDetail}>{r.detail}</span></span>
            </li>
          );
        })}
      </ol>
      <div className={s.runBar}><span style={{ width: `${(step / RUN.length) * 100}%` }} /></div>
    </div>
  );
}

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
    <div className={s.landing}>
      <div className={s.photo} aria-hidden="true" />
      <div className={s.shade} aria-hidden="true" />

      <div className={s.grain} aria-hidden="true" />

      <header className={s.topbar}>
        <span className={s.topMark}><LogoMark size={26} /><span className={s.topName}>NEXUS</span></span>
        <span className={s.env} title={ENVIRONMENT.title}>{IS_WALKTHROUGH ? ENVIRONMENT.label : "Synthetic environment"}</span>
      </header>

      <main className={s.main}>
        <section className={s.intro} aria-labelledby="hero-title">
          <p className={s.eyebrow}><span className={s.eyebrowDot} />Agentic AI for supply-chain disruption</p>
          <div className={s.brand}>
            <p className={s.brandName}>NEXUS</p>
            <p className={s.brandTag}><span className={s.brandRule} />Supply Chain Intelligence</p>
          </div>
          <h1 id="hero-title" className={s.title}>Disruption in. <span className={s.titleAccent}>Approved response out.</span></h1>
          <p className={s.sub}>An AI agent that gathers the evidence, drafts response plans and checks every one against your rules. Your managers decide.</p>

          <AgentRun />

          <dl className={s.facts}>
            {FACTS.map((f) => (
              <div key={f.label} className={s.fact}><dt className={s.factValue}>{f.value}</dt><dd className={s.factLabel}>{f.label}</dd></div>
            ))}
          </dl>
        </section>

        <form className={s.panel} onSubmit={onSubmit} aria-labelledby="identify-title">
          <h2 id="identify-title" className={s.panelTitle}>Choose an account</h2>
          <p className={s.panelSub}>Each role opens its own workspace. You can switch at any time.</p>

          {signOutNotice && <Callout tone="info">{signOutNotice}</Callout>}

          {!manualMode && directory.isLoading && (
            <div className={s.list} aria-busy="true" aria-label="Loading accounts">
              {[0, 1, 2, 3, 4].map((i) => <Skeleton key={i} height={58} />)}
            </div>
          )}
          {!manualMode && directory.isError && (
            <ErrorState error={directory.error} title="Accounts could not be loaded" onRetry={() => void directory.refetch()} />
          )}
          {!manualMode && accounts.length > 0 && (
            <fieldset className={s.list}>
              <legend className="nx-visually-hidden">Accounts</legend>
              {accounts.map((a: Identity) => {
                const Icon = ROLE_ICONS[a.role];
                const isSelected = selected === a.user_id;
                return (
                  <label key={a.user_id} className={cx(s.account, isSelected && s.accountSelected)}>
                    <input type="radio" name="account" value={a.user_id} checked={isSelected}
                           onChange={() => { setSelected(a.user_id); setError(null); }} />
                    <span className={s.accountIcon} aria-hidden="true"><Icon size={17} /></span>
                    <span className={s.accountText}>
                      <span className={s.accountRole}>{ROLE_LABELS[a.role]}</span>
                      <span className={s.accountFocus}>{ROLE_FOCUS[a.role]}</span>
                      <span className={s.accountName}>{personName(a.display_name)} · <span className="nx-mono">{a.user_id}</span></span>
                    </span>
                    <span className={s.accountCheck} aria-hidden="true">{isSelected && <Check size={12} />}</span>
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

          <p className={s.summary} aria-live="polite">{!manualMode && chosen ? ROLE_SUMMARIES[chosen.role] : ""}</p>

          <Button type="submit" variant="primary" loading={busy} disabled={!candidate} className={s.continue}
                  icon={busy ? undefined : <ArrowRight size={16} />}>
            {!manualMode && chosen ? `Continue as ${personName(chosen.display_name)}` : "Continue"}
          </Button>

          {manualMode ? (
            !disabled && (
              <button type="button" className={s.linkButton} onClick={() => { setManual(false); setTyped(""); setError(null); }}>
                Back to account list
              </button>
            )
          ) : (
            <button type="button" className={s.linkButton} onClick={() => { setManual(true); setError(null); }}>
              <KeyRound size={14} aria-hidden="true" /> Enter a user ID instead
            </button>
          )}

          <div className={s.notice} role="note">
            <ShieldAlert size={14} aria-hidden="true" />
            <span><strong>Identification only, not authentication.</strong> Anyone with access to this environment can choose any account.</span>
          </div>
        </form>
      </main>

      <footer className={s.foot}>
        <span>Synthetic environment · all cases, suppliers and documents are synthetic</span>
        <span>Photo: CHUTTERSNAP / Unsplash</span>
      </footer>
    </div>
  );
}
