/**
 * A confirmation dialog that requires a reason (at least 10 characters). Used for every governance change
 * (knowledge decisions, user changes, settings). The backend validates the reason again and records it.
 */
import { useEffect, useState, type ReactNode } from "react";
import type { ButtonVariant } from "./Button";
import { ConfirmDialog } from "./Dialog";
import { TextAreaField } from "./Field";

const MIN = 10;

export function ReasonDialog({ open, title, confirmLabel, confirmVariant = "primary", busy, error, onConfirm, onCancel, children }: {
  open: boolean;
  title: string;
  confirmLabel: string;
  confirmVariant?: ButtonVariant;
  busy?: boolean;
  error?: string | null;
  onConfirm: (reason: string) => void;
  onCancel: () => void;
  children?: ReactNode;
}) {
  const [reason, setReason] = useState("");
  useEffect(() => { if (open) setReason(""); }, [open]);
  const short = reason.trim().length < MIN;
  return (
    <ConfirmDialog open={open} title={title} confirmLabel={confirmLabel} confirmVariant={confirmVariant} busy={busy}
                   confirmDisabled={short} onCancel={onCancel} onConfirm={() => { if (!short) onConfirm(reason.trim()); }}>
      {children}
      <TextAreaField label="Reason" required value={reason} rows={3} onChange={(e) => setReason(e.target.value)}
                     hint="At least 10 characters · recorded with the change" error={error ?? null} />
    </ConfirmDialog>
  );
}
