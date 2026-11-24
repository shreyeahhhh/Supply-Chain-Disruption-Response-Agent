import { useEffect, useRef, type KeyboardEvent, type ReactNode } from "react";
import { cx } from "@/lib/cx";
import s from "./overlay.module.css";

export interface TabDef {
  key: string;
  label: string;
  badge?: ReactNode;
}

/** Accessible tab list (arrow keys move between tabs). The caller renders the active panel. */
export function Tabs({ tabs, active, onChange, label }: {
  tabs: TabDef[];
  active: string;
  onChange: (key: string) => void;
  label: string;
}) {
  const refs = useRef<Array<HTMLButtonElement | null>>([]);
  const list = useRef<HTMLDivElement | null>(null);
  // On narrow screens the tab bar scrolls sideways: keep the active tab visible (scrolls the bar only, not the page).
  useEffect(() => {
    const bar = list.current;
    const el = refs.current[tabs.findIndex((t) => t.key === active)];
    if (!bar || !el) return;
    const margin = 16; // keep a little of the neighbouring tab visible so the bar reads as scrollable
    const left = el.offsetLeft - bar.offsetLeft;
    if (left - margin < bar.scrollLeft) bar.scrollLeft = Math.max(0, left - margin);
    else if (left + el.offsetWidth + margin > bar.scrollLeft + bar.clientWidth) bar.scrollLeft = left + el.offsetWidth + margin - bar.clientWidth;
  }, [active, tabs]);
  const onKey = (e: KeyboardEvent, index: number) => {
    const delta = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (!delta) return;
    e.preventDefault();
    const next = (index + delta + tabs.length) % tabs.length;
    refs.current[next]?.focus();
    onChange(tabs[next]!.key);
  };
  return (
    <div ref={list} className={s.tabs} role="tablist" aria-label={label}>
      {tabs.map((t, i) => (
        <button key={t.key} ref={(el) => { refs.current[i] = el; }} type="button" role="tab" id={`tab-${t.key}`}
                aria-selected={active === t.key} aria-controls={`panel-${t.key}`} tabIndex={active === t.key ? 0 : -1}
                className={cx(s.tab, active === t.key && s.tabActive)} onClick={() => onChange(t.key)}
                onKeyDown={(e) => onKey(e, i)}>
          {t.label}{t.badge !== undefined && <span className={s.tabBadge}>{t.badge}</span>}
        </button>
      ))}
    </div>
  );
}
