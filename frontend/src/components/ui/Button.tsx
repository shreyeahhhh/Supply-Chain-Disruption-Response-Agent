import { forwardRef, type ButtonHTMLAttributes, type ReactNode } from "react";
import { cx } from "@/lib/cx";
import s from "./ui.module.css";
import { Spinner } from "./Feedback";

/**
 * Button hierarchy (applied on every page):
 * - ``primary``: the one main next action in a view.
 * - ``secondary``: supporting actions.
 * - ``ghost``: subtle actions (navigation, filters, disclosure toggles).
 * - ``dangerOutline``: a destructive action in a normal view; its confirmation uses ``danger``.
 * - ``danger``: only inside a confirmation of a destructive action.
 * - ``accent``: kept for compatibility; prefer ``primary``.
 */
export type ButtonVariant = "primary" | "accent" | "secondary" | "ghost" | "danger" | "dangerOutline";

export interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: "sm" | "md";
  icon?: ReactNode;
  loading?: boolean;
  /** Label shown while ``loading`` (e.g. "Approving…"), so the user sees what is happening. */
  loadingText?: string;
  /** Icon-only button: ``children`` is ignored and ``aria-label`` is required. */
  iconOnly?: boolean;
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(function Button(
  { variant = "secondary", size = "md", icon, loading = false, loadingText, iconOnly = false, className, children, disabled,
    type = "button", ...rest },
  ref,
) {
  return (
    <button
      ref={ref}
      type={type}
      className={cx(s.button, s[variant], size === "sm" && s.sm, iconOnly && s.iconOnly, className)}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      {...rest}
    >
      {loading ? <Spinner /> : icon}
      {!iconOnly && (loading && loadingText ? loadingText : children)}
    </button>
  );
});

/**
 * A row of actions with an optional visible hint. When the main action is disabled, ``hint`` says why
 * (e.g. "Select a plan and write a reason of at least 10 characters"); it is announced to screen readers.
 */
export function ActionBar({ children, hint, align = "end" }: { children: ReactNode; hint?: ReactNode; align?: "start" | "end" }) {
  return (
    <div className={cx(s.actionBar, align === "start" && s.actionBarStart)}>
      {hint && <p className={s.actionHint} role="status">{hint}</p>}
      <div className={s.actionButtons}>{children}</div>
    </div>
  );
}
