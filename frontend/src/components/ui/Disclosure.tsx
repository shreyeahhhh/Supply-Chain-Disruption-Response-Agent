import type { ReactNode } from "react";
import { ChevronRight } from "lucide-react";
import s from "./ui.module.css";

/**
 * Collapsed section for information most users do not need (engineering identifiers, token usage, retrieval
 * scores, index builds...). Nothing is removed: it is one click away for every role. Native <details>, so it
 * works with the keyboard and screen readers without extra code.
 */
export function Disclosure({ summary = "Technical details", hint, children, defaultOpen = false }: {
  summary?: string;
  hint?: string;
  children: ReactNode;
  defaultOpen?: boolean;
}) {
  return (
    <details className={s.disclosure} open={defaultOpen || undefined}>
      <summary className={s.disclosureSummary}>
        <ChevronRight size={14} className={s.disclosureIcon} aria-hidden="true" />
        <span>{summary}</span>
        {hint && <span className={s.disclosureHint}>{hint}</span>}
      </summary>
      <div className={s.disclosureBody}>{children}</div>
    </details>
  );
}

/** The standard "Technical details" disclosure. */
export function TechnicalDetails({ children, hint }: { children: ReactNode; hint?: string }) {
  return <Disclosure summary="Technical details" hint={hint ?? "for support and audit"}>{children}</Disclosure>;
}
