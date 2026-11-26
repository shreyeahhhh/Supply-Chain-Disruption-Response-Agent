/**
 * The "i" button: explanations stay one click away instead of filling the page.
 *
 * Click (or Enter / Space) opens a small popover; Escape, a second click or a click outside closes it. The popover is
 * positioned in the viewport (fixed), so it is never clipped by a scrolling panel, and it flips above the button or
 * shifts left when there is no room. Works with touch as well as a mouse.
 */
import { useEffect, useId, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { Info } from "lucide-react";
import { cx } from "@/lib/cx";
import s from "./infoTip.module.css";

const WIDTH = 300;
const GAP = 8;

export function InfoTip({ label, children, size = "sm", className }: {
  /** What the explanation is about, e.g. "spend limit"; read as "More information: spend limit". */
  label: string;
  children: ReactNode;
  size?: "sm" | "md";
  className?: string;
}) {
  const [open, setOpen] = useState(false);
  const [pos, setPos] = useState<{ top: number; left: number; above: boolean } | null>(null);
  const button = useRef<HTMLButtonElement>(null);
  const pop = useRef<HTMLDivElement>(null);
  const id = useId();

  useLayoutEffect(() => {
    if (!open || !button.current) return;
    const place = () => {
      const r = button.current!.getBoundingClientRect();
      const vw = window.innerWidth, vh = window.innerHeight;
      const width = Math.min(WIDTH, vw - 16);
      const left = Math.max(8, Math.min(r.left + r.width / 2 - width / 2, vw - width - 8));
      const height = pop.current?.offsetHeight ?? 120;
      const above = r.bottom + GAP + height > vh && r.top - GAP - height > 0;
      setPos({ top: above ? r.top - GAP - height : r.bottom + GAP, left, above });
    };
    place();
    window.addEventListener("resize", place);
    window.addEventListener("scroll", place, true);
    return () => { window.removeEventListener("resize", place); window.removeEventListener("scroll", place, true); };
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") { setOpen(false); button.current?.focus(); } };
    const onDown = (e: PointerEvent) => {
      const t = e.target as Node;
      if (!button.current?.contains(t) && !pop.current?.contains(t)) setOpen(false);
    };
    document.addEventListener("keydown", onKey);
    document.addEventListener("pointerdown", onDown);
    return () => { document.removeEventListener("keydown", onKey); document.removeEventListener("pointerdown", onDown); };
  }, [open]);

  return (
    <>
      <button ref={button} type="button" className={cx(s.trigger, size === "md" && s.triggerMd, open && s.triggerOn, className)}
              aria-label={`More information: ${label}`} aria-expanded={open} aria-controls={open ? id : undefined}
              onClick={(e) => { e.preventDefault(); e.stopPropagation(); setOpen((o) => !o); }}>
        <Info size={size === "md" ? 15 : 13} aria-hidden="true" />
      </button>
      {open && createPortal(
        <div ref={pop} id={id} role="note" aria-label={label} className={cx(s.pop, pos?.above && s.popAbove)}
             style={{ top: pos?.top ?? -9999, left: pos?.left ?? -9999, width: Math.min(WIDTH, window.innerWidth - 16) }}>
          {children}
        </div>, document.body)}
    </>
  );
}
