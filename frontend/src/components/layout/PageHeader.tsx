import type { ReactNode } from "react";
import { InfoTip } from "@/components/ui/InfoTip";
import s from "./layout.module.css";

export function PageHeader({ eyebrow, title, description, info, actions }: {
  eyebrow?: string;
  title: string;
  description?: ReactNode;
  /** Explanation behind an "i" button next to the title. */
  info?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <div className={s.pageHeader}>
      <div>
        {eyebrow && <div className={s.eyebrow}>{eyebrow}</div>}
        <h1 className={s.pageTitle}>{title}{info && <InfoTip label={title} size="md">{info}</InfoTip>}</h1>
        {description && <p className={s.pageDescription}>{description}</p>}
      </div>
      {actions && <div className={s.pageActions}>{actions}</div>}
    </div>
  );
}
