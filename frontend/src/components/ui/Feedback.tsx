import type { CSSProperties, ReactNode } from "react";
import { AlertTriangle, Info, OctagonAlert, RefreshCw, CheckCircle2 } from "lucide-react";
import { ApiError } from "@/api/client";
import { cx } from "@/lib/cx";
import { InfoTip } from "./InfoTip";
import s from "./ui.module.css";

export function Spinner({ label }: { label?: string }) {
  return (
    <span role={label ? "status" : undefined} aria-label={label}>
      <span className={s.spinner} aria-hidden="true" />
    </span>
  );
}

export function Skeleton({ width = "100%", height = 14, style }: {
  width?: number | string;
  height?: number | string;
  style?: CSSProperties;
}) {
  return <span className={s.skeleton} style={{ width, height, ...style }} aria-hidden="true" />;
}

export function EmptyState({ icon, title, children, action }: {
  icon?: ReactNode;
  title: string;
  children?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div className={s.state}>
      {icon && <div className={s.stateIcon} aria-hidden="true">{icon}</div>}
      <p className={s.stateTitle}>{title}</p>
      {children && <div className={s.stateText}>{children}</div>}
      {action && <div className={s.stateAction}>{action}</div>}
    </div>
  );
}

/** Shows a backend or network error exactly as reported (code and message), never a stack trace. */
export function ErrorState({ error, title = "Something went wrong", onRetry }: {
  error: unknown;
  title?: string;
  onRetry?: () => void;
}) {
  const apiError = error instanceof ApiError ? error : null;
  return (
    <div className={s.state} role="alert">
      <div className={cx(s.stateIcon, s.stateIconDanger)} aria-hidden="true"><OctagonAlert size={20} /></div>
      <p className={s.stateTitle}>{title}</p>
      <p className={s.stateText}>{apiError ? apiError.message : "An unexpected error occurred."}</p>
      {apiError && <p className={s.stateMeta}>{apiError.status ? `HTTP ${apiError.status} · ` : ""}{apiError.code}</p>}
      {onRetry && (
        <div className={s.stateAction}>
          <button type="button" className={cx(s.button, s.secondary, s.sm)} onClick={onRetry}>
            <RefreshCw size={14} aria-hidden="true" /> Try again
          </button>
        </div>
      )}
    </div>
  );
}

export function Callout({ tone = "info", title, info, children }: {
  tone?: "info" | "warning" | "danger" | "success";
  title?: ReactNode;
  /** Explanation behind an "i" button next to the title. */
  info?: ReactNode;
  children?: ReactNode;
}) {
  const Icon = tone === "info" ? Info : tone === "warning" ? AlertTriangle : tone === "success" ? CheckCircle2 : OctagonAlert;
  return (
    <div className={cx(s.callout, s[`callout-${tone}`])} role={tone === "danger" ? "alert" : tone === "success" ? "status" : "note"}>
      <Icon size={16} className={s.calloutIcon} aria-hidden="true" />
      <div>
        {title && <div className={s.calloutTitle}>{title}{info && <InfoTip label={typeof title === "string" ? title : "this message"}>{info}</InfoTip>}</div>}
        {children && <div>{children}</div>}
      </div>
    </div>
  );
}
