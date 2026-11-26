import type { ReactNode } from "react";
import { cx } from "@/lib/cx";
import { InfoTip } from "./InfoTip";
import s from "./ui.module.css";

export function Panel({ title, description, info, infoLabel, actions, children, flush = false, className, as: Tag = "section" }: {
  title?: ReactNode;
  /** Short visible metadata (counts, dates). Put explanations in ``info``. */
  description?: ReactNode;
  /** Explanation behind an "i" button next to the title. */
  info?: ReactNode;
  /** Name read for the "i" button when the title is not plain text. */
  infoLabel?: string;
  actions?: ReactNode;
  children: ReactNode;
  flush?: boolean;
  className?: string;
  as?: "section" | "div" | "article";
}) {
  return (
    <Tag className={cx(s.panel, className)}>
      {(title || actions) && (
        <header className={s.panelHeader}>
          <div>
            {title && <h2 className={s.panelTitle}>{title}{info && <InfoTip label={infoLabel ?? (typeof title === "string" ? title : "this section")}>{info}</InfoTip>}</h2>}
            {description && <p className={s.panelDescription}>{description}</p>}
          </div>
          {actions}
        </header>
      )}
      <div className={flush ? s.panelBodyFlush : s.panelBody}>{children}</div>
    </Tag>
  );
}
