import type { ReactNode } from "react";
import { cx } from "@/lib/cx";
import s from "./ui.module.css";

export function Panel({ title, description, actions, children, flush = false, className, as: Tag = "section" }: {
  title?: ReactNode;
  description?: ReactNode;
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
            {title && <h2 className={s.panelTitle}>{title}</h2>}
            {description && <p className={s.panelDescription}>{description}</p>}
          </div>
          {actions}
        </header>
      )}
      <div className={flush ? s.panelBodyFlush : s.panelBody}>{children}</div>
    </Tag>
  );
}
