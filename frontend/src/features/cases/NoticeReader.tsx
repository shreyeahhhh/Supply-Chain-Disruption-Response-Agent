/**
 * Notice Reader (docs/design/notice_reader.md): start a disruption report from a supplier's notice.
 *
 * The backend reads the notice and returns only values it could verify against the notice's own words (each with
 * its quote and position). This screen shows the notice with those words highlighted next to the values, keeps the
 * buyer's decisions (required date, spend limit, reference) empty for the user, and shows severity only as a
 * suggestion. "Continue" pre-fills the normal report form; nothing is submitted from here.
 */
import { useMemo, useRef, useState, type DragEvent, type ReactNode } from "react";
import { useMutation } from "@tanstack/react-query";
import { CheckCircle2, ClipboardPaste, FileText, Minus, ScanText, ShieldAlert, Upload } from "lucide-react";
import { ApiError } from "@/api/client";
import { noticesApi } from "@/api/endpoints";
import type { NoticeReading } from "@/api/types";
import { Button, Callout, InfoTip } from "@/components/ui";
import { cx } from "@/lib/cx";
import { formatDate } from "@/lib/format";
import type { FormState } from "./NewDisruptionPage";
import s from "./noticeReader.module.css";

type Key = "supplier" | "item" | "disruption_type" | "remaining_capacity" | "notice_date" | "severity";
const SEVERITIES = ["low", "medium", "high", "critical"] as const;

/** The idle card: drop a PDF or text file, or paste the notice. */
export function NoticeCard({ onRead }: { onRead: (r: NoticeReading) => void }) {
  const [pasting, setPasting] = useState(false);
  const [text, setText] = useState("");
  const [over, setOver] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const m = useMutation({ mutationFn: noticesApi.read, onSuccess: onRead });
  const err = m.error instanceof ApiError ? m.error : m.error ? new ApiError(0, "network_error", "The NEXUS service could not be reached.") : null;
  const pick = (f: File | undefined) => { if (f) m.mutate({ file: f }); };
  const drop = (e: DragEvent) => { e.preventDefault(); setOver(false); pick(e.dataTransfer.files?.[0]); };

  if (m.isPending) {
    return (
      <section className={s.card} aria-live="polite" aria-label="Reading the notice">
        <span className={cx(s.cardIcon, s.pulse)} aria-hidden="true"><ScanText size={20} /></span>
        <div className={s.cardText}><strong>Reading the notice…</strong><span>Matching every value to the notice's own words.</span></div>
      </section>
    );
  }
  return (
    <section className={cx(s.card, over && s.cardOver)} aria-label="Start from a supplier notice"
             onDragOver={(e) => { e.preventDefault(); setOver(true); }} onDragLeave={() => setOver(false)} onDrop={drop}>
      <span className={s.cardIcon} aria-hidden="true"><FileText size={20} /></span>
      <div className={s.cardText}>
        <strong>Start from a supplier notice
          <InfoTip label="Start from a supplier notice">NEXUS fills in only what the notice actually says and shows the words behind every value. Your required date, spend limit and reference are left for you. Nothing is submitted until you review the report.</InfoTip>
        </strong>
        <span>Drop a PDF or text file here, or paste the text.</span>
      </div>
      <div className={s.cardActions}>
        <input ref={input} type="file" accept=".pdf,.txt,application/pdf,text/plain" hidden onChange={(e) => pick(e.target.files?.[0])} />
        <Button size="sm" variant="secondary" icon={<Upload size={14} />} onClick={() => input.current?.click()}>Choose file</Button>
        <Button size="sm" variant="ghost" icon={<ClipboardPaste size={14} />} onClick={() => setPasting((p) => !p)} aria-expanded={pasting}>Paste text</Button>
      </div>
      {pasting && (
        <div className={s.paste}>
          <label className="sr-only" htmlFor="notice-text">Notice text</label>
          <textarea id="notice-text" rows={6} value={text} onChange={(e) => setText(e.target.value)} placeholder="Paste the supplier's email or letter" />
          <Button size="sm" variant="primary" icon={<ScanText size={14} />} onClick={() => text.trim() && m.mutate({ text })}>Read notice</Button>
        </div>
      )}
      {err && <div className={s.cardError}><Callout tone={err.status === 503 ? "warning" : "danger"} title="The notice was not read">{err.message}</Callout></div>}
    </section>
  );
}

/** The review: the notice with highlighted sources beside the values, and the buyer's decisions. */
export function NoticeReview({ reading, onApply, onCancel, suggestReference }: {
  reading: NoticeReading;
  onApply: (patch: Partial<FormState>) => void;
  onCancel: () => void;
  suggestReference: () => string;
}) {
  const [active, setActive] = useState<Key | null>(null);
  const [severity, setSeverity] = useState("");
  const [qty, setQty] = useState(reading.prefill.required_demand_units != null ? String(reading.prefill.required_demand_units) : "");
  const [required, setRequired] = useState("");
  const [limit, setLimit] = useState("");
  const [reference, setReference] = useState("");
  const f = reading.fields;
  const sugg = reading.severity_suggestion.status === "read" ? String(reading.severity_suggestion.value) : null;

  const spans = useMemo(() => {
    const list: Array<{ key: Key | "warn"; start: number; end: number }> = [];
    (Object.keys(f) as Array<keyof typeof f>).forEach((k) => { const x = f[k]; if (x.start != null && x.end != null) list.push({ key: k, start: x.start, end: x.end }); });
    const sv = reading.severity_suggestion;
    if (sv.start != null && sv.end != null) list.push({ key: "severity", start: sv.start, end: sv.end });
    reading.instruction_like_text.forEach((w) => list.push({ key: "warn", start: w.start, end: w.end }));
    return list.sort((a, b) => a.start - b.start);
  }, [reading, f]);

  const paper: ReactNode[] = [];
  let at = 0;
  spans.forEach((sp, i) => {
    if (sp.start < at) return; // overlapping spans: keep the first
    if (sp.start > at) paper.push(reading.text.slice(at, sp.start));
    paper.push(sp.key === "warn"
      ? <mark key={i} className={s.warnMark} title="Reads like an instruction to an AI; ignored">{reading.text.slice(sp.start, sp.end)}</mark>
      : <mark key={i} className={cx(s.mark, active === sp.key && s.markOn)} onMouseEnter={() => setActive(sp.key as Key)}
              onMouseLeave={() => setActive(null)} onClick={() => setActive(sp.key as Key)}>{reading.text.slice(sp.start, sp.end)}</mark>);
    at = sp.end;
  });
  if (at < reading.text.length) paper.push(reading.text.slice(at));

  const display = (k: keyof typeof f): string | null => {
    const v = f[k].value;
    if (v == null) return null;
    if (k === "supplier") return reading.names.supplier ?? String(v);
    if (k === "item") return reading.names.item ?? String(v);
    if (k === "remaining_capacity") return `${Number(v).toLocaleString()} units`;
    if (k === "notice_date") return formatDate(String(v));
    return String(v);
  };
  const rows: Array<{ k: keyof typeof f; label: string }> = [
    { k: "supplier", label: "Supplier" }, { k: "item", label: "Item" }, { k: "disruption_type", label: "Disruption" },
    { k: "remaining_capacity", label: "Can still deliver" }, { k: "notice_date", label: "Notice date" },
  ];
  const apply = () => {
    const p = reading.prefill;
    const patch: Partial<FormState> = { severity, required_by_date: required, approved_spend_limit: limit.trim(), case_id: reference.trim(),
      required_demand_units: qty.trim() };
    if (p.affected_supplier_id) patch.affected_supplier_id = p.affected_supplier_id;
    if (p.affected_item_id) patch.affected_item_id = p.affected_item_id;
    if (p.disruption_type) patch.disruption_type = p.disruption_type;
    if (p.affected_supplier_remaining_capacity != null) patch.affected_supplier_remaining_capacity = String(p.affected_supplier_remaining_capacity);
    if (p.signal_date) patch.signal_date = p.signal_date;
    if (p.description) patch.description = p.description;
    onApply(patch);
  };

  return (
    <section className={s.review} aria-label="Notice review">
      <header className={s.reviewHead}>
        <FileText size={18} aria-hidden="true" className={s.muted} />
        <span className={s.fileName}>{reading.source.name ?? "Pasted notice"}</span>
        <span className={cx(s.countPill, reading.read_count === reading.field_count ? s.countOk : s.countPart)}>
          {reading.read_count} of {reading.field_count} read from the notice
        </span>
        <button type="button" className={s.linkBtn} onClick={onCancel}>Start over</button>
      </header>

      {reading.instruction_like_text.length > 0 && (
        <div className={s.warnRow}><ShieldAlert size={15} aria-hidden="true" /> Part of this notice reads like an instruction to an AI. It was ignored.
          <InfoTip label="Ignored instruction">Values quoted from that text were rejected, and figures that appear only there are not used. It is marked in the notice.</InfoTip></div>
      )}

      <div className={s.columns}>
        <article className={s.paper} aria-label="Supplier notice">
          <div className={s.paperLabel}>Supplier notice</div>
          <div className={s.paperText}>{paper}</div>
        </article>

        <div className={s.side}>
          <div className={s.group}>
            <div className={s.groupHead}>From the notice
              <InfoTip label="From the notice">A tick means NEXUS found the value's own words in the notice, word for word. Hover a value to see them. Anything it could not match is left for you.</InfoTip>
            </div>
            {rows.map(({ k, label }) => {
              const v = display(k);
              return (
                <div key={k} className={cx(s.row, active === k && s.rowOn)} onMouseEnter={() => setActive(k)} onMouseLeave={() => setActive(null)}>
                  <span className={s.label}>{label}</span>
                  <span className={cx(s.value, !v && s.empty)}>{v ?? "Not in the notice"}</span>
                  {v ? <CheckCircle2 size={16} className={s.ok} aria-label="Read from the notice" /> : <Minus size={16} className={s.muted} aria-label="Not in the notice" />}
                </div>
              );
            })}
            <div className={cx(s.row, s.rowTall, active === "severity" && s.rowOn)} onMouseEnter={() => sugg && setActive("severity")} onMouseLeave={() => setActive(null)}>
              <span className={s.label}>Severity</span>
              <span className={s.sevBox} role="radiogroup" aria-label="Severity">
                {sugg && <span className={s.suggest}>Suggests {sugg}</span>}
                {SEVERITIES.map((v) => (
                  <button key={v} type="button" role="radio" aria-checked={severity === v} className={cx(s.sev, severity === v && s.sevOn)}
                          onClick={() => setSeverity(v)}>{v[0]!.toUpperCase() + v.slice(1)}</button>
                ))}
              </span>
              <InfoTip label="Severity">Severity decides which responses are allowed (air freight only for high or critical), so you choose it. The suggestion is the language model's reading of the notice.</InfoTip>
            </div>
            {reading.summary.value && (
              <p className={s.summary}>{reading.summary.value}
                <InfoTip label="Summary">Written by the language model as the report's description. Every figure in it appears in the notice.</InfoTip></p>
            )}
          </div>

          <div className={s.group}>
            <div className={s.groupHead}>Your decisions
              <InfoTip label="Your decisions">Your company sets these. NEXUS never takes them from a supplier's letter.</InfoTip>
            </div>
            <label className={s.row}>
              <span className={s.label}>Quantity</span>
              <span className={s.inputWrap}><input inputMode="numeric" value={qty} onChange={(e) => setQty(e.target.value)} aria-label="Quantity needed" />
                {reading.prefill.required_demand_units != null && <span className={s.hint}>inventory record</span>}</span>
            </label>
            <label className={s.row}>
              <span className={s.label}>Required date</span>
              <input type="date" value={required} min={reading.prefill.signal_date ?? undefined} onChange={(e) => setRequired(e.target.value)} aria-label="Required delivery date" />
            </label>
            <label className={s.row}>
              <span className={s.label}>Spend limit</span>
              <input inputMode="decimal" placeholder="US dollars" value={limit} onChange={(e) => setLimit(e.target.value)} aria-label="Approved spend limit" />
            </label>
            <div className={s.row}>
              <span className={s.label}>Reference</span>
              <span className={s.inputWrap}>
                <input value={reference} onChange={(e) => setReference(e.target.value)} aria-label="Case reference" placeholder="CASE-2026-014" />
                <button type="button" className={s.linkBtn} onClick={() => setReference(suggestReference())}>Suggest</button>
              </span>
            </div>
          </div>

          <div className={s.foot}>
            <Button variant="primary" onClick={apply}>Continue</Button>
          </div>
        </div>
      </div>
    </section>
  );
}
