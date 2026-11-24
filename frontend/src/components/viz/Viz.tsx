/**
 * Small, dependency-free visual primitives (SVG and CSS). They draw only the numbers they are given; callers pass
 * counts and dates taken from backend responses. Every chart has a text alternative (aria-label or visible values).
 */
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { cx } from "@/lib/cx";
import s from "./viz.module.css";

export type VizTone = "success" | "warning" | "danger" | "info" | "accent" | "neutral" | "navy";

export interface Segment { label: string; value: number; tone: VizTone; to?: string }

// ---- stat tile -----------------------------------------------------------------------------------------------------
export function StatTile({ icon, label, value, tone = "neutral", to, sub, emphasis }: {
  icon?: ReactNode; label: string; value: ReactNode; tone?: VizTone; to?: string; sub?: ReactNode; emphasis?: boolean;
}) {
  const body = (
    <>
      <span className={cx(s.tileIcon, s[`tint-${tone}`])} aria-hidden="true">{icon}</span>
      <span className={s.tileText}>
        <span className={s.tileValue}>{value}</span>
        <span className={s.tileLabel}>{label}</span>
        {sub && <span className={s.tileSub}>{sub}</span>}
      </span>
    </>
  );
  const cls = cx(s.tile, emphasis && s.tileEmphasis, emphasis && s[`edge-${tone}`]);
  return to ? <Link to={to} className={cx(cls, s.tileLink)}>{body}</Link> : <div className={cls}>{body}</div>;
}

export function TileRow({ children, label }: { children: ReactNode; label: string }) {
  return <div className={s.tileRow} role="group" aria-label={label}>{children}</div>;
}

// ---- donut ----------------------------------------------------------------------------------------------------------
export function Donut({ segments, size = 132, thickness = 16, center, centerLabel, label }: {
  segments: Segment[]; size?: number; thickness?: number; center?: ReactNode; centerLabel?: string; label: string;
}) {
  const total = segments.reduce((a, x) => a + x.value, 0);
  const r = (size - thickness) / 2;
  const c = 2 * Math.PI * r;
  let offset = 0;
  const text = segments.filter((x) => x.value > 0).map((x) => `${x.label}: ${x.value}`).join(", ");
  return (
    <div className={s.donut} style={{ width: size, height: size }}>
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} role="img" aria-label={`${label}. ${text || "none"}`}>
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" className={s.track} strokeWidth={thickness} />
        {total > 0 && segments.filter((x) => x.value > 0).map((x) => {
          const len = (x.value / total) * c;
          const gap = segments.filter((y) => y.value > 0).length > 1 ? 2 : 0;
          const el = (
            <circle key={x.label} cx={size / 2} cy={size / 2} r={r} fill="none" className={s[`stroke-${x.tone}`]} strokeWidth={thickness}
                    strokeDasharray={`${Math.max(len - gap, 0)} ${c}`} strokeDashoffset={-offset} transform={`rotate(-90 ${size / 2} ${size / 2})`} />
          );
          offset += len;
          return el;
        })}
      </svg>
      <span className={s.donutCenter} aria-hidden="true">
        <span className={s.donutValue}>{center ?? total}</span>
        {centerLabel && <span className={s.donutLabel}>{centerLabel}</span>}
      </span>
    </div>
  );
}

export function Legend({ segments, hideZero = true }: { segments: Segment[]; hideZero?: boolean }) {
  return (
    <ul className={s.legend}>
      {segments.filter((x) => !hideZero || x.value > 0).map((x) => {
        const inner = <><span className={cx(s.swatch, s[`bg-${x.tone}`])} aria-hidden="true" /><span className={s.legendLabel}>{x.label}</span><span className={s.legendValue}>{x.value}</span></>;
        return <li key={x.label}>{x.to ? <Link to={x.to} className={s.legendRow}>{inner}</Link> : <span className={s.legendRow}>{inner}</span>}</li>;
      })}
    </ul>
  );
}

// ---- stacked bar ----------------------------------------------------------------------------------------------------
export function StackBar({ segments, label, height = 10 }: { segments: Segment[]; label: string; height?: number }) {
  const total = segments.reduce((a, x) => a + x.value, 0);
  const text = segments.filter((x) => x.value > 0).map((x) => `${x.label}: ${x.value}`).join(", ");
  return (
    <div className={s.stack} style={{ height }} role="img" aria-label={`${label}. ${text || "none"}`}>
      {total > 0 && segments.filter((x) => x.value > 0).map((x) => (
        <span key={x.label} className={s[`bg-${x.tone}`]} style={{ flexGrow: x.value }} title={`${x.label}: ${x.value}`} />
      ))}
    </div>
  );
}

// ---- ring meter -----------------------------------------------------------------------------------------------------
export function Ring({ value, total, tone = "accent", size = 72, label, children }: {
  value: number; total: number; tone?: VizTone; size?: number; label: string; children?: ReactNode;
}) {
  const t = 7, r = (size - t) / 2, c = 2 * Math.PI * r;
  const pct = total > 0 ? value / total : 0;
  return (
    <div className={s.donut} style={{ width: size, height: size }}>
      <svg width={size} height={size} role="img" aria-label={`${label}: ${value} of ${total}`}>
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" className={s.track} strokeWidth={t} />
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" className={s[`stroke-${tone}`]} strokeWidth={t} strokeLinecap="round"
                strokeDasharray={`${pct * c} ${c}`} transform={`rotate(-90 ${size / 2} ${size / 2})`} />
      </svg>
      <span className={s.donutCenter} aria-hidden="true">{children ?? <span className={s.ringValue}>{value}/{total}</span>}</span>
    </div>
  );
}

// ---- step track -----------------------------------------------------------------------------------------------------
export type StepState = "done" | "active" | "waiting" | "failed" | "todo" | "skipped";
export interface Step { label: string; state: StepState }

export function StepTrack({ steps, label, compact }: { steps: Step[]; label: string; compact?: boolean }) {
  const current = steps.find((x) => x.state === "active" || x.state === "waiting" || x.state === "failed");
  return (
    <ol className={cx(s.steps, compact && s.stepsCompact)} aria-label={`${label}${current ? `: ${current.label}` : ""}`}>
      {steps.map((x) => (
        <li key={x.label} className={cx(s.step, s[`step-${x.state}`])} aria-current={x === current ? "step" : undefined}>
          <span className={s.stepDot} aria-hidden="true" />
          <span className={s.stepLabel}>{x.label}</span>
        </li>
      ))}
    </ol>
  );
}

// ---- vertical day bars ----------------------------------------------------------------------------------------------
export function DayBars({ data, label, height = 96 }: { data: Array<{ key: string; label: string; value: number; tone?: VizTone }>; label: string; height?: number }) {
  const max = Math.max(1, ...data.map((d) => d.value));
  return (
    <div className={s.dayBars} role="img" aria-label={`${label}. ${data.filter((d) => d.value).map((d) => `${d.label}: ${d.value}`).join(", ") || "no events"}`}>
      <div className={s.dayBarsPlot} style={{ height }}>
        {data.map((d) => (
          <span key={d.key} className={s.dayCol} title={`${d.label}: ${d.value}`}>
            {d.value > 0 && <span className={s.dayValue}>{d.value}</span>}
            <span className={cx(s.dayBar, s[`bg-${d.tone ?? "accent"}`], d.value === 0 && s.dayBarZero)} style={{ height: `${(d.value / max) * 100}%` }} />
          </span>
        ))}
      </div>
      <div className={s.dayAxis} aria-hidden="true">{data.map((d, i) => <span key={d.key}>{i === 0 || i === data.length - 1 || i === Math.floor(data.length / 2) ? d.label : ""}</span>)}</div>
    </div>
  );
}

// ---- deadline lanes -------------------------------------------------------------------------------------------------
export interface Lane { id: string; label: ReactNode; days: number; date: string; tone: VizTone; to?: string; note?: ReactNode }

/** One bar per item from today to its date, on a shared scale; overdue items are marked on the left. */
export function DeadlineLanes({ lanes, label, horizon }: { lanes: Lane[]; label: string; horizon?: number }) {
  const max = Math.max(horizon ?? 0, 7, ...lanes.map((l) => l.days));
  return (
    <div className={s.lanes} role="list" aria-label={label}>
      {lanes.map((l) => {
        const row = (
          <>
            <span className={s.laneLabel}>{l.label}</span>
            <span className={s.laneTrack}>
              <span className={cx(s.laneBar, s[`bg-${l.tone}`])} style={{ width: `${Math.max(2, (Math.max(l.days, 0) / max) * 100)}%` }} />
            </span>
            <span className={cx(s.laneDays, l.days <= 7 && s.laneSoon, l.days < 0 && s.laneLate)}>{l.days < 0 ? `${-l.days}d late` : l.days === 0 ? "today" : `${l.days}d`}</span>
            {l.note && <span className={s.laneNote}>{l.note}</span>}
          </>
        );
        return <div key={l.id} role="listitem">{l.to ? <Link to={l.to} className={s.lane} aria-label={`${typeof l.label === "string" ? l.label : ""} due ${l.date}`}>{row}</Link> : <div className={s.lane}>{row}</div>}</div>;
      })}
      <div className={s.laneScale} aria-hidden="true"><span /><span className={s.scaleAxis}><span>Today</span><span>{Math.round(max / 2)} days</span><span>{max} days</span></span><span /></div>
    </div>
  );
}

// ---- section wrapper (light: typography and whitespace instead of a boxed card) -------------------------------------
export function Section({ title, action, children, className, label }: { title?: ReactNode; action?: ReactNode; children: ReactNode; className?: string; label?: string }) {
  return (
    <section className={cx(s.section, className)} aria-label={label ?? (typeof title === "string" ? title : undefined)}>
      {(title || action) && <header className={s.sectionHead}>{title && <h2 className={s.sectionTitle}>{title}</h2>}{action}</header>}
      {children}
    </section>
  );
}
