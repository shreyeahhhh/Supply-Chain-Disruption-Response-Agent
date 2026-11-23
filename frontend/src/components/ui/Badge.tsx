import type { ReactNode } from "react";
import { cx } from "@/lib/cx";
import s from "./ui.module.css";

export type Tone = "success" | "warning" | "danger" | "info" | "accent" | "neutral" | "outline";

export function Badge({ tone = "neutral", dot = false, children, title }: {
  tone?: Tone;
  dot?: boolean;
  children: ReactNode;
  title?: string;
}) {
  return (
    <span className={cx(s.badge, s[`tone-${tone}`])} title={title}>
      {dot && <span className={s.dot} aria-hidden="true" />}
      {children}
    </span>
  );
}
