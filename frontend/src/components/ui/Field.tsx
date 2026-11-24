import { useId, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes, type TextareaHTMLAttributes } from "react";
import { cx } from "@/lib/cx";
import s from "./ui.module.css";

interface FieldShellProps {
  label: string;
  hint?: ReactNode;
  error?: string | null;
  required?: boolean;
}

function Shell({ id, label, hint, error, required, children }: FieldShellProps & { id: string; children: ReactNode }) {
  return (
    <div className={s.field}>
      <label className={s.label} htmlFor={id}>
        {label}
        {required && <span className={s.required} aria-hidden="true">*</span>}
      </label>
      {children}
      {error ? (
        <span className={s.error} id={`${id}-error`} role="alert">{error}</span>
      ) : hint ? (
        <span className={s.hint} id={`${id}-hint`}>{hint}</span>
      ) : null}
    </div>
  );
}

export function TextField({ label, hint, error, required, className, ...rest }:
  FieldShellProps & InputHTMLAttributes<HTMLInputElement>) {
  const id = useId();
  return (
    <Shell id={id} label={label} hint={hint} error={error} required={required}>
      <input
        id={id}
        className={cx(s.control, error && s.controlInvalid, className)}
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? `${id}-error` : hint ? `${id}-hint` : undefined}
        required={required}
        {...rest}
      />
    </Shell>
  );
}

export function SelectField({ label, hint, error, required, className, children, ...rest }:
  FieldShellProps & SelectHTMLAttributes<HTMLSelectElement>) {
  const id = useId();
  return (
    <Shell id={id} label={label} hint={hint} error={error} required={required}>
      <select
        id={id}
        className={cx(s.control, error && s.controlInvalid, className)}
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? `${id}-error` : hint ? `${id}-hint` : undefined}
        required={required}
        {...rest}
      >
        {children}
      </select>
    </Shell>
  );
}

export function TextAreaField({ label, hint, error, required, className, ...rest }:
  FieldShellProps & TextareaHTMLAttributes<HTMLTextAreaElement>) {
  const id = useId();
  return (
    <Shell id={id} label={label} hint={hint} error={error} required={required}>
      <textarea
        id={id}
        className={cx(s.control, error && s.controlInvalid, className)}
        aria-invalid={error ? true : undefined}
        aria-describedby={error ? `${id}-error` : hint ? `${id}-hint` : undefined}
        required={required}
        {...rest}
      />
    </Shell>
  );
}
