import { useEffect, useId, useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";
import s from "./overlay.module.css";

/** Right-side panel (e.g. the evidence viewer). Escape closes; focus moves in and returns afterwards. */
export function Drawer({ open, title, subtitle, onClose, children, width = 520 }: {
  open: boolean;
  title: string;
  subtitle?: ReactNode;
  onClose: () => void;
  children: ReactNode;
  width?: number;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const titleId = useId();
  useEffect(() => {
    if (!open) return;
    const previous = document.activeElement as HTMLElement | null;
    ref.current?.focus();
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("keydown", onKey); previous?.focus(); };
  }, [open, onClose]);
  if (!open) return null;
  return createPortal(
    <div className={s.drawerLayer}>
      <div className={s.drawerScrim} onClick={onClose} aria-hidden="true" />
      <aside ref={ref} className={s.drawer} style={{ width: `min(${width}px, 100vw)` }} role="dialog" aria-modal="true"
             aria-labelledby={titleId} tabIndex={-1}>
        <header className={s.drawerHeader}>
          <div className={s.drawerTitles}>
            <h2 id={titleId} className={s.drawerTitle}>{title}</h2>
            {subtitle && <div className={s.drawerSubtitle}>{subtitle}</div>}
          </div>
          <button type="button" className={s.drawerClose} onClick={onClose} aria-label="Close panel"><X size={18} /></button>
        </header>
        <div className={s.drawerBody}>{children}</div>
      </aside>
    </div>,
    document.body,
  );
}
