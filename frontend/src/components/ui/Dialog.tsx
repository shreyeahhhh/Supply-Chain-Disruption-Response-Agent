import { useEffect, useId, useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";
import s from "./ui.module.css";
import { Button, type ButtonVariant } from "./Button";

/** Modal dialog: Escape closes, focus moves into the dialog and returns afterwards, Tab stays inside. */
export function Dialog({ open, title, onClose, children, footer }: {
  open: boolean;
  title: string;
  onClose: () => void;
  children: ReactNode;
  footer?: ReactNode;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const titleId = useId();
  useEffect(() => {
    if (!open) return;
    const previous = document.activeElement as HTMLElement | null;
    const node = ref.current;
    const focusables = () => Array.from(node?.querySelectorAll<HTMLElement>(
      'button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])') ?? []).filter((el) => !el.hasAttribute("disabled"));
    (focusables()[0] ?? node)?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
      if (e.key === "Tab") {
        const list = focusables();
        if (list.length === 0) return;
        const first = list[0]!;
        const last = list[list.length - 1]!;
        if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
        else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
      }
    };
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("keydown", onKey); previous?.focus(); };
  }, [open, onClose]);
  if (!open) return null;
  return createPortal(
    <div className={s.backdrop} onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div ref={ref} className={s.dialog} role="dialog" aria-modal="true" aria-labelledby={titleId} tabIndex={-1}>
        <div className={s.dialogHeader}><h2 id={titleId} className={s.dialogTitle}>{title}</h2></div>
        <div className={s.dialogBody}>{children}</div>
        {footer && <div className={s.dialogFooter}>{footer}</div>}
      </div>
    </div>,
    document.body,
  );
}

/** Confirmation for consequential actions. The action itself is performed (and validated) by the backend. */
export function ConfirmDialog({ open, title, children, confirmLabel, confirmVariant = "primary", busy = false,
  onConfirm, onCancel, busyLabel, confirmDisabled = false }: {
  open: boolean;
  title: string;
  children: ReactNode;
  confirmLabel: string;
  confirmVariant?: ButtonVariant;
  busy?: boolean;
  onConfirm: () => void;
  onCancel: () => void;
  busyLabel?: string;
  /** Keep the confirm button disabled until the dialog's input is valid (e.g. a required reason). */
  confirmDisabled?: boolean;
}) {
  // Guard against a double click sending the action twice before ``busy`` re-renders: one confirm per opening.
  const sent = useRef(false);
  useEffect(() => { if (open) sent.current = false; }, [open]);
  const confirm = () => { if (sent.current || busy) return; sent.current = true; onConfirm(); };
  useEffect(() => { if (!busy && open) sent.current = false; }, [busy, open]); // allow a retry after a backend error
  return (
    <Dialog open={open} title={title} onClose={busy ? () => undefined : onCancel} footer={
      <>
        <Button variant="secondary" onClick={onCancel} disabled={busy}>Cancel</Button>
        <Button variant={confirmVariant} onClick={confirm} loading={busy} loadingText={busyLabel} disabled={confirmDisabled}>{confirmLabel}</Button>
      </>
    }>
      {children}
    </Dialog>
  );
}
