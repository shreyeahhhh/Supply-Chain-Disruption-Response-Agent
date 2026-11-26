/**
 * Report a disruption: a guided, four-step submission (what happened, what you need, budget and reference,
 * review). It builds exactly the backend's DisruptionSignal (schema 1.0, extra fields forbidden) and uploads it as a
 * .json file to POST /cases, the T10 contract. Client checks only help the user; Signal Intake validates
 * everything again and its answer is shown as-is.
 *
 * While the backend processes the report (the request returns when the workflow pauses), the page polls
 * GET /runs?case_id= and the run's history and shows the steps the backend has actually recorded. Nothing is
 * simulated: before the run is visible the page only says the report is being sent.
 */
import { useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { ArrowLeft, ArrowRight, Check, CircleDot, Clock, FileSearch, FileUp, ListChecks, Pencil, Send, UserCheck, X } from "lucide-react";
import { ApiError } from "@/api/client";
import { referenceApi, runsApi } from "@/api/endpoints";
import type { NodeName, NoticeReading, RunHistory, RunSummary } from "@/api/types";
import { PageHeader } from "@/components/layout/PageHeader";
import { Button, Callout, ErrorState, InfoTip, SelectField, Skeleton, TextAreaField, TextField, useToast } from "@/components/ui";
import { cx } from "@/lib/cx";
import { formatCents, formatDate } from "@/lib/format";
import { STAGE_META, STATUS_META, TERMS } from "@/lib/vocabulary";
import { BRD_STAGES, deriveStages } from "@/features/workspace/timeline";
import { NoticeCard, NoticeReview } from "./NoticeReader";
import s from "./newDisruption.module.css";

export interface FormState {
  case_id: string;
  disruption_type: string;
  affected_supplier_id: string;
  affected_item_id: string;
  affected_supplier_remaining_capacity: string;
  severity: string;
  signal_date: string;
  required_by_date: string;
  required_demand_units: string;
  approved_spend_limit: string;
  description: string;
}
type Field = keyof FormState;

const today = () => new Date().toISOString().slice(0, 10);
const ID_RE = /^[A-Za-z0-9_.-]{1,64}$/;
const INT_RE = /^\d+$/;
const MONEY_RE = /^\d{1,12}(\.\d{1,2})?$/;

/** Field checks that mirror the backend schema, with instructions on how to fix each problem. */
export function validate(f: FormState): Partial<Record<Field, string>> {
  const e: Partial<Record<Field, string>> = {};
  if (!ID_RE.test(f.case_id)) e.case_id = "Use 1–64 letters, digits, '.', '_' or '-' (no spaces), for example CASE-2026-014.";
  if (f.disruption_type.trim().length < 3 || f.disruption_type.trim().length > 80) e.disruption_type = "Describe the type in 3–80 characters, for example “Supplier plant shutdown”.";
  if (!f.affected_supplier_id) e.affected_supplier_id = "Choose the supplier affected by the disruption.";
  if (!f.affected_item_id) e.affected_item_id = "Choose the item that is affected.";
  if (!INT_RE.test(f.affected_supplier_remaining_capacity)) e.affected_supplier_remaining_capacity = "Enter a whole number of units, or 0 if the supplier can deliver nothing.";
  if (!f.severity) e.severity = "Choose how severe the disruption is.";
  if (!f.signal_date) e.signal_date = "Enter the date you learned about the disruption.";
  if (!f.required_by_date) e.required_by_date = "Enter the date the units must arrive.";
  else if (f.signal_date && f.required_by_date < f.signal_date) e.required_by_date = "The required delivery date cannot be before the date you learned about the disruption.";
  if (!INT_RE.test(f.required_demand_units) || Number(f.required_demand_units) <= 0) e.required_demand_units = "Enter the number of units needed, as a whole number above 0.";
  if (!MONEY_RE.test(f.approved_spend_limit) || Number(f.approved_spend_limit) <= 0) e.approved_spend_limit = "Enter an amount in US dollars above 0, with at most 2 decimals, for example 50000.";
  if (f.description.length > 1000) e.description = "Shorten the description to 1,000 characters or fewer.";
  return e;
}

/** The exact JSON body of the signal file (backend models/signal.py, extra fields forbidden). */
export function buildSignal(f: FormState): Record<string, unknown> {
  const signal: Record<string, unknown> = {
    schema_version: "1.0",
    case_id: f.case_id.trim(),
    disruption_type: f.disruption_type.trim(),
    affected_supplier_id: f.affected_supplier_id,
    affected_item_id: f.affected_item_id,
    affected_supplier_remaining_capacity: Number(f.affected_supplier_remaining_capacity),
    severity: f.severity,
    signal_date: f.signal_date,
    required_by_date: f.required_by_date,
    required_demand_units: Number(f.required_demand_units),
    approved_spend_limit: Number(f.approved_spend_limit).toFixed(2), // decimal string: never a float
  };
  if (f.description.trim()) signal.description = f.description.trim();
  return signal;
}

const STEPS: Array<{ title: string; short: string; tab?: string; intro: string; fields: Field[] }> = [
  { title: "What happened?", short: "What happened", fields: ["disruption_type", "affected_supplier_id", "affected_supplier_remaining_capacity", "affected_item_id", "severity", "description"],
    intro: "Supplier, item and severity." },
  { title: "What do you need?", short: "What you need", fields: ["required_demand_units", "required_by_date", "signal_date"],
    intro: "Quantity and deadline. Every plan is checked against them." },
  { title: "Budget and reference", short: "Budget and reference", tab: "Budget", fields: ["approved_spend_limit", "case_id"],
    intro: "Your spend limit and a case reference." },
  { title: "Review and submit", short: "Review", fields: [],
    intro: "Check your entries before you submit." },
];

const SEVERITIES: Array<{ value: string; label: string; text: string }> = [
  { value: "low", label: "Low", text: "Minor; normal handling is enough" },
  { value: "medium", label: "Medium", text: "Noticeable; needs a planned response" },
  { value: "high", label: "High", text: "Serious risk to the delivery" },
  { value: "critical", label: "Critical", text: "Delivery will fail without urgent action" },
];

const TYPE_EXAMPLES = ["Supplier plant shutdown", "Port closure", "Quality hold", "Transport strike", "Capacity shortfall"];

const EMPTY: FormState = {
  case_id: "", disruption_type: "", affected_supplier_id: "", affected_item_id: "", affected_supplier_remaining_capacity: "0",
  severity: "", signal_date: today(), required_by_date: "", required_demand_units: "", approved_spend_limit: "", description: "",
};

const plain = (name: string) => name.replace(/\s*\(synthetic\)/i, "");

/** Navigation state from "Prepare revised report" (Recovery options): the original case with the changed value. */
interface RevisionState { prefill?: Partial<FormState>; revision?: { caseId: string | null; runId: string; change: string } }

export function NewDisruptionPage() {
  const ref = useQuery({ queryKey: ["reference"], queryFn: ({ signal }) => referenceApi.get(signal), staleTime: 300_000 });
  const incoming = (useLocation().state ?? null) as RevisionState | null;
  const revision = incoming?.revision ?? null;
  const [form, setForm] = useState<FormState>(() => ({ ...EMPTY, ...(incoming?.prefill ?? {}) }));
  const [step, setStep] = useState(0);
  const [reached, setReached] = useState(0);
  const [shown, setShown] = useState<Set<Field>>(new Set());
  const [fileMode, setFileMode] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [startedAt, setStartedAt] = useState<number | null>(null);
  const navigate = useNavigate();
  const { notify } = useToast();
  const client = useQueryClient();
  const errors = useMemo(() => validate(form), [form]);
  const headingRef = useRef<HTMLHeadingElement>(null);
  const set = (k: Field) => (e: { target: { value: string } }) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const err = (k: Field) => (shown.has(k) ? errors[k] ?? null : null);
  const touch = (k: Field) => () => setShown((p) => new Set(p).add(k));
  const supplier = ref.data?.suppliers.find((x) => x.supplier_id === form.affected_supplier_id);
  const item = ref.data?.inventory_items.find((x) => x.item_id === form.affected_item_id);

  const submit = useMutation({
    mutationFn: (upload: File) => runsApi.submit(upload),
    onMutate: () => setStartedAt(Date.now()),
    onSettled: () => setStartedAt(null),
    onSuccess: (res) => {
      void client.invalidateQueries({ queryKey: ["runs"] });
      notify({ tone: "success", title: `${res.case_id ?? "Report"} submitted`, text: `Case status: ${STATUS_META[res.status].label}.` });
      navigate(`/cases/${res.run_id}?submitted=1`);
    },
  });

  useEffect(() => { headingRef.current?.focus(); }, [step]);

  const stepErrors = (i: number) => STEPS[i]!.fields.filter((f) => errors[f]);
  const goTo = (i: number) => { setStep(i); setReached((r) => Math.max(r, i)); };
  const next = () => {
    const bad = stepErrors(step);
    if (bad.length) { setShown((p) => new Set([...p, ...bad])); return; }
    goTo(step + 1);
  };
  const sendForm = () => {
    const allBad = STEPS.flatMap((_, i) => stepErrors(i));
    if (allBad.length) {
      setShown(new Set(allBad));
      setStep(STEPS.findIndex((_, i) => stepErrors(i).length > 0));
      return;
    }
    if (submit.isPending) return;
    const body = JSON.stringify(buildSignal(form), null, 2);
    submit.mutate(new File([body], `${form.case_id.trim()}.json`, { type: "application/json" }));
  };
  const onSubmit = (e: FormEvent) => { e.preventDefault(); if (step < 3) next(); else sendForm(); };
  const makeReference = () => {
    const d = new Date();
    const p = (n: number) => String(n).padStart(2, "0");
    return `CASE-${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}-${p(d.getHours())}${p(d.getMinutes())}`;
  };
  // Notice Reader: the reading under review (null when the guided form is shown).
  const [reading, setReading] = useState<NoticeReading | null>(null);
  const applyNotice = (patch: Partial<FormState>) => {
    const merged = { ...form, ...patch };
    setForm(merged);
    setReading(null);
    const errs = validate(merged);
    const first = STEPS.findIndex((st) => st.fields.some((fl) => errs[fl]));
    setReached(STEPS.length - 1);
    setShown(new Set(STEPS.flatMap((st) => st.fields.filter((fl) => errs[fl]))));
    setStep(first < 0 ? STEPS.length - 1 : first);
  };
  const suggestReference = () => {
    const ref = makeReference();
    setForm((f) => ({ ...f, case_id: ref }));
  };

  const apiError = submit.error instanceof ApiError ? submit.error : submit.error ? new ApiError(0, "network_error", String(submit.error)) : null;

  if (submit.isPending && startedAt) {
    return <SubmissionProgress caseId={fileMode ? null : form.case_id.trim()} startedAt={startedAt} />;
  }

  return (
    <div className={s.page}>
      <PageHeader eyebrow="Operations" title="Report a disruption"
                  info="Describe the disruption in four short steps. NEXUS then gathers supplier data, finds supporting documents, drafts response plans and checks them; a Supply-Chain Manager decides."
                  actions={!fileMode ? (
                    <span className={s.jsonAction}>
                      <button type="button" className={s.textLink} onClick={() => setFileMode(true)}><FileUp size={14} aria-hidden="true" /> Upload JSON signal</button>
                      <InfoTip label="Upload JSON signal">For a file already in the NEXUS signal format (JSON, schema 1.0), for example from another system or a test case. It skips the form and goes straight to the intake checks. For a supplier's letter or email, use Start from a supplier notice instead.</InfoTip>
                    </span>
                  ) : undefined} />
      {!fileMode && <AfterSubmit />}
      {!fileMode && !revision && !reading && step === 0 && <NoticeCard onRead={setReading} />}
      {revision && !fileMode && (
        <Callout tone="info" title={`Revised report for ${revision.caseId ?? "the case"}`}
                 info={<>
                   <p>Prepared from the case's recovery options. Every other field is copied from the original report. Check each step, then submit; NEXUS runs the full workflow again from the start.</p>
                   <p>The same case reference is accepted once the original case is closed or escalated. Otherwise, change the reference.</p>
                 </>}>
          <p>{revision.change} · <Link to={`/cases/${revision.runId}?tab=decision`}>Original case</Link></p>
        </Callout>
      )}

      {apiError && (
        <div className={s.error} role="alert">
          {apiError.code === "duplicate_case_reference" ? (
            <Callout tone="warning" title="This case reference is already in use">
              <p>{apiError.message}</p>
              <p>No new case was created. Your entries are kept: change the case reference and submit again.
                {apiError.runId && <> <Link to={`/cases/${apiError.runId}`}>Open the existing case</Link>.</>}</p>
            </Callout>
          ) : (
          <Callout tone="danger" title={apiError.code === "invalid_input" ? "NEXUS could not accept this report" : "The report was not submitted"}>
            <p>{apiError.message}{apiError.details[0]?.code ? ` (${String(apiError.details[0].code)})` : ""}</p>
            <p>{apiError.code === "invalid_input" ? (fileMode ? "Correct the file and upload it again, or use the guided form." : "Your entries are kept: correct them below and submit again.")
              : apiError.status === 0 ? "The NEXUS service could not be reached. Your entries are kept; try again when it is available."
                : "Your entries are kept. Try again in a moment."}
              {apiError.runId && <> <Link to={`/cases/${apiError.runId}`}>See the recorded attempt</Link>.</>}</p>
          </Callout>
          )}
        </div>
      )}

      {reading ? (
        <NoticeReview reading={reading} onApply={applyNotice} onCancel={() => setReading(null)} suggestReference={makeReference} />
      ) : fileMode ? (
        <FileUpload file={file} setFile={setFile} busy={submit.isPending} onBack={() => setFileMode(false)}
                    onSubmit={() => file && !submit.isPending && submit.mutate(file)} />
      ) : (
        <div className={s.layout}>
          <form className={s.sheet} onSubmit={onSubmit} noValidate aria-labelledby="step-heading">
            <Stepper step={step} reached={reached} onGo={(i) => i <= reached && setStep(i)} invalid={(i) => i < step && stepErrors(i).length > 0} />
            <div className={s.stepHead}>
              <span className={s.stepNo}>Step {step + 1} of {STEPS.length}</span>
              <h2 id="step-heading" ref={headingRef} tabIndex={-1} className={s.stepTitle}>{STEPS[step]!.title}</h2>
              <p className={s.stepIntro}>{STEPS[step]!.intro}</p>
            </div>

            {ref.isLoading ? <div className={s.loading}><Skeleton height={40} /><Skeleton height={40} /><Skeleton height={40} /></div>
              : ref.isError ? <ErrorState error={ref.error} title="Supplier and item lists could not be loaded" onRetry={() => void ref.refetch()} /> : (
                <div key={step} className={s.stepBody}>
                  {step === 0 && (
                    <>
                      <FieldGroup>
                        <TextField label="Type of disruption" required value={form.disruption_type} onChange={set("disruption_type")} onBlur={touch("disruption_type")}
                                   error={err("disruption_type")} placeholder="e.g. Supplier plant shutdown" maxLength={80}
                                   hint="A few words, or pick an example." />
                        <div className={s.examples} aria-label="Examples">
                          {TYPE_EXAMPLES.map((t) => (
                            <button key={t} type="button" className={cx(s.example, form.disruption_type === t && s.exampleOn)}
                                    onClick={() => setForm((f) => ({ ...f, disruption_type: t }))}>{t}</button>
                          ))}
                        </div>
                      </FieldGroup>
                      <div className={s.row}>
                        <SelectField label="Affected supplier" required value={form.affected_supplier_id} onChange={set("affected_supplier_id")} onBlur={touch("affected_supplier_id")}
                                     error={err("affected_supplier_id")}>
                          <option value="">Choose a supplier</option>
                          {ref.data!.suppliers.map((sp) => <option key={sp.supplier_id} value={sp.supplier_id}>{plain(sp.name)} ({sp.supplier_id})</option>)}
                        </SelectField>
                        <TextField label="Units this supplier can still deliver" required type="number" min={0} step={1} inputMode="numeric"
                                   value={form.affected_supplier_remaining_capacity} onChange={set("affected_supplier_remaining_capacity")} onBlur={touch("affected_supplier_remaining_capacity")}
                                   error={err("affected_supplier_remaining_capacity")}
                                   hint={supplier ? `Enter 0 if none. Normally it can supply ${supplier.capacity_units.toLocaleString()} units.` : "Enter 0 if it can deliver nothing."} />
                      </div>
                      <SelectField label="Affected item" required value={form.affected_item_id} onChange={set("affected_item_id")} onBlur={touch("affected_item_id")}
                                   error={err("affected_item_id")}
                                   hint={item ? `${item.stock_on_hand.toLocaleString()} units in stock; ${item.reorder_level.toLocaleString()} are kept as a protected minimum.` : undefined}>
                        <option value="">Choose an item</option>
                        {ref.data!.inventory_items.map((it) => <option key={it.item_id} value={it.item_id}>{plain(it.description)} ({it.item_id})</option>)}
                      </SelectField>
                      <fieldset className={s.choiceSet} aria-describedby="severity-hint">
                        <legend className={s.legend}>How severe is it? <span className={s.req} aria-hidden="true">*</span><span className="sr-only"> (required)</span>
                          <InfoTip label="Severity">Severity affects which responses are allowed. For example, the procedure allows air freight only for high or critical disruptions.</InfoTip></legend>
                        <p id="severity-hint" className="sr-only">Affects which responses are allowed (e.g. air freight only for high or critical).</p>
                        <div className={s.choices}>
                          {SEVERITIES.map((sv) => (
                            <label key={sv.value} className={cx(s.choice, form.severity === sv.value && s.choiceOn)}>
                              <input type="radio" name="severity" value={sv.value} checked={form.severity === sv.value}
                                     onChange={() => { setForm((f) => ({ ...f, severity: sv.value })); touch("severity")(); }} />
                              <span className={s.choiceLabel}>{sv.label}</span>
                              <span className={s.choiceText}>{sv.text}</span>
                            </label>
                          ))}
                        </div>
                        {err("severity") && <p className={s.fieldError} role="alert">{err("severity")}</p>}
                      </fieldset>
                      <TextAreaField label="Description (optional)" value={form.description} onChange={set("description")} onBlur={touch("description")} rows={3}
                                     error={err("description")} maxLength={1000} placeholder="e.g. Fire at the Aurora plant; restart expected in three weeks."
                                     hint={`${form.description.length}/1,000 characters`} />
                    </>
                  )}

                  {step === 1 && (
                    <>
                      <TextField label="Quantity needed (units)" required type="number" min={1} step={1} inputMode="numeric"
                                 value={form.required_demand_units} onChange={set("required_demand_units")} onBlur={touch("required_demand_units")}
                                 error={err("required_demand_units")} placeholder="e.g. 1000"
                                 hint="Total units that must arrive, including any taken from stock." />
                      <div className={s.row}>
                        <TextField label={TERMS.requiredDate} required type="date" min={form.signal_date || undefined}
                                   value={form.required_by_date} onChange={set("required_by_date")} onBlur={touch("required_by_date")}
                                   error={err("required_by_date")} hint="Last useful arrival day." />
                        <TextField label="Date you learned about it" required type="date"
                                   value={form.signal_date} onChange={set("signal_date")} onBlur={touch("signal_date")}
                                   error={err("signal_date")} hint="Usually today; documents are checked as valid on this date." />
                      </div>
                      {form.signal_date && form.required_by_date && form.required_by_date >= form.signal_date && (
                        <p className={s.note}><Clock size={14} aria-hidden="true" /> {daysBetween(form.signal_date, form.required_by_date)} days to the required delivery date.</p>
                      )}
                    </>
                  )}

                  {step === 2 && (
                    <>
                      <div className={s.money}>
                        <TextField label="Approved spend limit (US dollars)" required inputMode="decimal" value={form.approved_spend_limit}
                                   onChange={set("approved_spend_limit")} onBlur={touch("approved_spend_limit")} error={err("approved_spend_limit")} placeholder="e.g. 50000"
                                   hint={MONEY_RE.test(form.approved_spend_limit) && Number(form.approved_spend_limit) > 0
                                     ? `${formatCents(Math.round(Number(form.approved_spend_limit) * 100))}: the most a response plan may cost, purchase and freight together.`
                                     : "The most a plan may cost, purchase and freight together."} />
                      </div>
                      <div className={s.withAction}>
                        <TextField label="Case reference" required value={form.case_id} onChange={set("case_id")} onBlur={touch("case_id")} error={err("case_id")}
                                   placeholder="e.g. CASE-2026-014" maxLength={64}
                                   hint="Letters, digits, '.', '_' or '-'." />
                        <Button variant="ghost" size="sm" onClick={suggestReference}>Suggest a reference</Button>
                      </div>
                    </>
                  )}

                  {step === 3 && <Review form={form} supplierName={supplier ? `${plain(supplier.name)} (${supplier.supplier_id})` : form.affected_supplier_id}
                                         itemName={item ? `${plain(item.description)} (${item.item_id})` : form.affected_item_id} onEdit={(i) => setStep(i)} />}
                </div>
              )}

            <div className={s.actions}>
              {step > 0 ? <Button variant="ghost" icon={<ArrowLeft size={15} />} onClick={() => setStep(step - 1)}>Back</Button> : <span />}
              {step < 3
                ? <Button type="submit" variant="primary" disabled={ref.isLoading || ref.isError}>Continue to {STEPS[step + 1]!.short.toLowerCase()} <ArrowRight size={15} aria-hidden="true" /></Button>
                : <Button type="submit" variant="primary" icon={<Send size={15} />} loading={submit.isPending} loadingText="Submitting…">Submit disruption report</Button>}
            </div>
          </form>

        </div>
      )}
    </div>
  );
}

function daysBetween(a: string, b: string): number {
  return Math.round((Date.parse(`${b}T00:00:00Z`) - Date.parse(`${a}T00:00:00Z`)) / 86_400_000);
}

/** What happens after submitting, as a compact visual flow instead of a paragraph. */
function AfterSubmit() {
  const flow: Array<{ icon: ReactNode; label: string }> = [
    { icon: <Send size={15} />, label: "You report" }, { icon: <FileSearch size={15} />, label: "NEXUS finds approved documents" },
    { icon: <ListChecks size={15} />, label: "Drafts and checks plans" }, { icon: <UserCheck size={15} />, label: "A manager decides" },
  ];
  return (
    <ol className={s.flowStrip} aria-label="What happens after you submit">
      {flow.map((f) => <li key={f.label}><span className={s.flowIcon} aria-hidden="true">{f.icon}</span>{f.label}</li>)}
    </ol>
  );
}

function FieldGroup({ children }: { children: ReactNode }) { return <div className={s.group}>{children}</div>; }

function Stepper({ step, reached, onGo, invalid }: { step: number; reached: number; onGo: (i: number) => void; invalid: (i: number) => boolean }) {
  return (
    <ol className={s.stepper} aria-label="Progress">
      {STEPS.map((st, i) => {
        const state = i === step ? "current" : i < step ? "done" : i <= reached ? "visited" : "todo";
        return (
          <li key={st.short} className={cx(s.stepItem, s[`step-${state}`], invalid(i) && s.stepInvalid)}>
            <button type="button" onClick={() => onGo(i)} disabled={i > reached} aria-current={i === step ? "step" : undefined}
                    aria-label={`Step ${i + 1}: ${st.short}${state === "done" ? " (done)" : ""}`}>
              <span className={s.stepDot} aria-hidden="true">{state === "done" ? <Check size={13} /> : i + 1}</span>
              <span className={s.stepName}>{st.tab ?? st.short}</span>
            </button>
          </li>
        );
      })}
    </ol>
  );
}

function Review({ form, supplierName, itemName, onEdit }: { form: FormState; supplierName: string; itemName: string; onEdit: (step: number) => void }) {
  const sev = SEVERITIES.find((x) => x.value === form.severity);
  const sections: Array<{ step: number; title: string; rows: Array<[string, string]> }> = [
    { step: 0, title: "What happened", rows: [
      ["Type of disruption", form.disruption_type],
      ["Affected supplier", supplierName],
      ["Units it can still deliver", `${Number(form.affected_supplier_remaining_capacity).toLocaleString()} units`],
      ["Affected item", itemName],
      ["Severity", sev ? `${sev.label}: ${sev.text.toLowerCase()}` : "—"],
      ["Description", form.description.trim() || "None given"],
    ] },
    { step: 1, title: "What you need", rows: [
      ["Quantity needed", `${Number(form.required_demand_units).toLocaleString()} units`],
      [TERMS.requiredDate, formatDate(form.required_by_date)],
      ["Date you learned about it", formatDate(form.signal_date)],
    ] },
    { step: 2, title: "Budget and reference", rows: [
      ["Approved spend limit", formatCents(Math.round(Number(form.approved_spend_limit) * 100))],
      ["Case reference", form.case_id],
    ] },
  ];
  return (
    <div className={s.review}>
      {sections.map((sec) => (
        <section key={sec.title} className={s.reviewSection} aria-label={sec.title}>
          <div className={s.reviewHead}>
            <h3>{sec.title}</h3>
            <button type="button" className={s.textLink} onClick={() => onEdit(sec.step)}><Pencil size={13} aria-hidden="true" /> Change</button>
          </div>
          <dl className={s.reviewList}>{sec.rows.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>
        </section>
      ))}
      <p className={s.note}>A Supply-Chain Manager decides whether any plan is used.
        <InfoTip label="What submitting does">By submitting, you ask NEXUS to draft response plans and check them against company rules. Nothing is ordered automatically.</InfoTip></p>
    </div>
  );
}

function FileUpload({ file, setFile, busy, onBack, onSubmit }: { file: File | null; setFile: (f: File | null) => void; busy: boolean; onBack: () => void; onSubmit: () => void }) {
  return (
    <div className={s.uploadSheet}>
      <button type="button" className={s.textLink} onClick={onBack}><ArrowLeft size={14} aria-hidden="true" /> Back to the guided form</button>
      <h2 className={s.stepTitle}>Upload JSON signal</h2>
      <p className={s.stepIntro}>JSON · up to 64 KB · signal schema 1.0
        <InfoTip label="Signal file">A JSON file in the NEXUS disruption-signal format (schema 1.0). NEXUS checks it exactly as uploaded; extra fields are rejected.</InfoTip></p>
      <label className={s.drop}>
        <FileUp size={22} aria-hidden="true" />
        <span>{file ? `${file.name} · ${(file.size / 1024).toFixed(1)} KB` : "Choose a .json file"}</span>
        <input type="file" accept=".json,application/json" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
      </label>
      <div className={s.actions}>
        <span />
        <Button variant="primary" icon={<Send size={15} />} disabled={!file} loading={busy} loadingText="Submitting…" onClick={onSubmit}>Submit signal file</Button>
      </div>
    </div>
  );
}

/** Live progress from the backend while the submission request is running. */
function SubmissionProgress({ caseId, startedAt }: { caseId: string | null; startedAt: number }) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(t); }, []);
  const runs = useQuery({
    queryKey: ["submission", caseId, startedAt], enabled: !!caseId, refetchInterval: 2_000,
    queryFn: ({ signal }) => runsApi.list({ case_id: caseId! }, signal),
  });
  // only a run created after this submission started can be this one
  const run: RunSummary | undefined = (runs.data ?? []).filter((r) => Date.parse(r.created_at) >= startedAt - 5_000)
    .sort((a, b) => b.created_at.localeCompare(a.created_at))[0];
  const history = useQuery({
    queryKey: ["submission-history", run?.run_id], enabled: !!run, refetchInterval: 2_000,
    queryFn: ({ signal }) => runsApi.history(run!.run_id, signal),
  });
  const stages = run && history.data ? deriveStages((history.data as RunHistory).node_events, run).stages : null;
  const shown = BRD_STAGES.slice(0, 6); // up to the comparison; the request returns when the workflow pauses
  const activeIndex = stages ? shown.findIndex((n) => stages.find((x) => x.node === n)?.state === "active") : -1;
  const secs = Math.max(0, Math.round((now - startedAt) / 1000));

  return (
    <div className={s.page}>
      <PageHeader eyebrow="Report a disruption" title={caseId ? `Submitting ${caseId}` : "Submitting your signal file"}
                  info="Keep this page open; you will be taken to the case." />
      <div className={s.progressSheet} role="status" aria-live="polite">
        <div className={s.progressHead}>
          <span className={s.spinner} aria-hidden="true" />
          <div>
            <div className={s.progressTitle}>{run ? `Working on it: ${STAGE_META[(run.current_node ?? "signal_intake") as NodeName]?.label.toLowerCase() ?? "processing"}` : "Sending your report to NEXUS…"}</div>
            <div className={s.hint}>{secs} s elapsed · this can take up to a minute</div>
          </div>
        </div>
        <ol className={s.progressSteps}>
          {shown.map((node, i) => {
            const stage = stages?.find((x) => x.node === node);
            const st = stage?.state;
            // The workflow is linear: when an earlier step runs again (an automatic redraft), steps after it
            // were completed for the earlier draft and will run again; say so instead of showing them as done.
            const earlier = activeIndex >= 0 && i > activeIndex && (st === "completed" || st === "routed");
            const done = !earlier && (st === "completed" || st === "routed");
            const active = st === "active";
            const runs = stage?.events.filter((e) => e.status === "started" || e.status === "succeeded").length ?? 0;
            return (
              <li key={node} className={cx(done && s.pDone, active && s.pActive, earlier && s.pEarlier)}>
                <span className={s.pIcon} aria-hidden="true">{done ? <Check size={13} /> : active ? <CircleDot size={13} /> : st === "failed" ? <X size={13} /> : <span className={s.pDot} />}</span>
                <span>{STAGE_META[node].label}</span>
                <span className={s.pState}>{done ? "Done" : active ? (runs > 1 ? "In progress (new draft)" : "In progress") : earlier ? "Done for an earlier draft" : ""}</span>
              </li>
            );
          })}
        </ol>
        <p className={s.hint}>{stages ? "Steps are shown as NEXUS records them." : caseId ? "Progress appears here once NEXUS has accepted the report." : "Progress for an uploaded file is shown on the case once it is created."}</p>
      </div>
    </div>
  );
}
