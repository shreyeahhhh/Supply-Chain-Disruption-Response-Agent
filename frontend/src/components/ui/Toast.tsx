import { createContext, useCallback, useContext, useMemo, useRef, useState, type ReactNode } from "react";
import { X } from "lucide-react";
import { cx } from "@/lib/cx";
import s from "./ui.module.css";

type ToastTone = "info" | "success" | "warning" | "danger";
interface ToastItem {
  id: number;
  tone: ToastTone;
  title: string;
  text?: string;
}
interface ToastApi {
  notify: (toast: Omit<ToastItem, "id">) => void;
}

const ToastContext = createContext<ToastApi | null>(null);
const DURATION_MS = 5000;

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const next = useRef(1);
  const dismiss = useCallback((id: number) => setItems((all) => all.filter((t) => t.id !== id)), []);
  const notify = useCallback((toast: Omit<ToastItem, "id">) => {
    const id = next.current++;
    setItems((all) => [...all.slice(-3), { ...toast, id }]);
    window.setTimeout(() => dismiss(id), DURATION_MS);
  }, [dismiss]);
  const api = useMemo(() => ({ notify }), [notify]);
  return (
    <ToastContext.Provider value={api}>
      {children}
      <div className={s.toastRegion} aria-live="polite" aria-relevant="additions">
        {items.map((t) => (
          <div key={t.id} className={cx(s.toast, s[`toast-${t.tone}`])} role={t.tone === "danger" ? "alert" : "status"}>
            <div className={s.toastBody}>
              <div className={s.toastTitle}>{t.title}</div>
              {t.text && <div className={s.toastText}>{t.text}</div>}
            </div>
            <button type="button" className={cx(s.button, s.ghost, s.sm, s.iconOnly)} aria-label="Dismiss notification"
                    onClick={() => dismiss(t.id)}>
              <X size={14} aria-hidden="true" />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast(): ToastApi {
  const ctx = useContext(ToastContext);
  if (!ctx) throw new Error("useToast must be used inside <ToastProvider>");
  return ctx;
}
