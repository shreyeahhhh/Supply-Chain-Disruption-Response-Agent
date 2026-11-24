/**
 * New disruption intake. Builds the signal exactly as the backend's DisruptionSignal schema expects (schema
 * version 1.0) and uploads it as a .json file to POST /cases (the T10 contract). Client-side checks only help the
 * user; Signal Intake validates everything again and its answer is shown as-is.
 */
import { useMemo, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate } from "react-router-dom";
import { FileUp, Send, Timer } from "lucide-react";
import { ApiError } from "@/api/client";
import { referenceApi, runsApi } from "@/api/endpoints";
import { PageHeader } from "@/components/layout/PageHeader";
import { Button, Callout, ErrorState, Panel, SelectField, Skeleton, TextAreaField, TextField, useToast } from "@/components/ui";
import { formatCents } from "@/lib/format";
import { STATUS_META } from "@/lib/status";
import s from "./cases.module.css";

interface FormState {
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

const today = () => new Date().toISOString().slice(0, 10);
const ID_RE = /^[A-Za-z0-9_.-]{1,64}$/;
const INT_RE = /^\d+$/;
const MONEY_RE = /^\d{1,12}(\.\d{1,2})?$/;

export function validate(f: FormState): Partial<Record<keyof FormState, string>> {
  const e: Partial<Record<keyof FormState, string>> = {};
  if (!ID_RE.test(f.case_id)) e.case_id = "Letters, digits, '.', '_' or '-' (1–64 characters)";
  if (f.disruption_type.trim().length < 3 || f.disruption_type.trim().length > 80) e.disruption_type = "3–80 characters";
  if (!f.affected_supplier_id) e.affected_supplier_id = "Choose the affected supplier";
  if (!f.affected_item_id) e.affected_item_id = "Choose the affected item";
  if (!INT_RE.test(f.affected_supplier_remaining_capacity)) e.affected_supplier_remaining_capacity = "Whole number, 0 or more";
  if (!f.severity) e.severity = "Choose a severity";
  if (!f.signal_date) e.signal_date = "Required";
  if (!f.required_by_date) e.required_by_date = "Required";
  else if (f.signal_date && f.required_by_date < f.signal_date) e.required_by_date = "Must not be earlier than the signal date";
  if (!INT_RE.test(f.required_demand_units) || Number(f.required_demand_units) <= 0) e.required_demand_units = "Whole number greater than 0";
  if (!MONEY_RE.test(f.approved_spend_limit) || Number(f.approved_spend_limit) <= 0) e.approved_spend_limit = "Amount in USD greater than 0, up to 2 decimals";
  if (f.description.length > 1000) e.description = "At most 1,000 characters";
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

export function NewDisruptionPage() {
  const ref = useQuery({ queryKey: ["reference"], queryFn: ({ signal }) => referenceApi.get(signal), staleTime: 300_000 });
  const [mode, setMode] = useState<"form" | "file">("form");
  const [form, setForm] = useState<FormState>({
    case_id: "", disruption_type: "supplier_plant_shutdown", affected_supplier_id: "", affected_item_id: "",
    affected_supplier_remaining_capacity: "0", severity: "high", signal_date: today(), required_by_date: "",
    required_demand_units: "", approved_spend_limit: "", description: "",
  });
  const [file, setFile] = useState<File | null>(null);
  const [touched, setTouched] = useState(false);
  const [started, setStarted] = useState<number | null>(null);
  const navigate = useNavigate();
  const { notify } = useToast();
  const client = useQueryClient();
  const errors = useMemo(() => validate(form), [form]);
  const set = (k: keyof FormState) => (e: { target: { value: string } }) => setForm((f) => ({ ...f, [k]: e.target.value }));
  const err = (k: keyof FormState) => (touched ? errors[k] ?? null : null);
  const supplier = ref.data?.suppliers.find((x) => x.supplier_id === form.affected_supplier_id);

  const submit = useMutation({
    mutationFn: (upload: File) => runsApi.submit(upload),
    onMutate: () => setStarted(Date.now()),
    onSettled: () => setStarted(null),
    onSuccess: (res) => {
      void client.invalidateQueries({ queryKey: ["runs"] });
      notify({ tone: res.status === "manual_review" ? "warning" : "success", title: `${res.case_id ?? "Case"} submitted`,
        text: `Workflow status: ${STATUS_META[res.status].label}.` });
      navigate(`/cases/${res.run_id}`);
    },
  });

  const onSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (mode === "file") {
      if (file) submit.mutate(file);
      return;
    }
    setTouched(true);
    if (Object.keys(errors).length) return;
    const body = JSON.stringify(buildSignal(form), null, 2);
    submit.mutate(new File([body], `${form.case_id.trim()}.json`, { type: "application/json" }));
  };

  const apiError = submit.error instanceof ApiError ? submit.error : null;
  return (
    <>
      <PageHeader eyebrow="Operations" title="New Disruption"
                  description="Submit a disruption signal. NEXUS retrieves approved evidence, generates scenarios, validates them deterministically and pauses for a manager decision." />
      <div className={s.newGrid}>
        <form onSubmit={onSubmit} noValidate>
          <Panel title="Disruption signal" description="All data in this environment is synthetic."
                 actions={<div className={s.modeSwitch} role="group" aria-label="Input method">
                   <button type="button" aria-pressed={mode === "form"} onClick={() => setMode("form")}>Form</button>
                   <button type="button" aria-pressed={mode === "file"} onClick={() => setMode("file")}>Upload JSON</button>
                 </div>}>
            {mode === "file" ? (
              <div className={s.fileBox}>
                <FileUp size={22} aria-hidden="true" />
                <label className={s.fileLabel}>
                  <span>Choose a signal file (.json, at most 64 KB)</span>
                  <input type="file" accept=".json,application/json" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
                </label>
                {file && <p className={s.muted}>{file.name} · {(file.size / 1024).toFixed(1)} KB</p>}
                <p className={s.muted}>The file is validated by the backend's Signal Intake exactly as uploaded.</p>
              </div>
            ) : ref.isLoading ? <div className={s.loading}><Skeleton height={36} /><Skeleton height={36} /><Skeleton height={36} /></div>
              : ref.isError ? <ErrorState error={ref.error} title="Master data could not be loaded" onRetry={() => void ref.refetch()} /> : (
              <div className={s.formGrid}>
                <TextField label="Case ID" required value={form.case_id} onChange={set("case_id")} error={err("case_id")}
                           placeholder="e.g. CASE-2026-014" hint="Your reference for this disruption" />
                <TextField label="Disruption type" required value={form.disruption_type} onChange={set("disruption_type")}
                           error={err("disruption_type")} list="disruption-types" hint="e.g. supplier_plant_shutdown" />
                <datalist id="disruption-types">
                  {["supplier_plant_shutdown", "port_closure", "quality_hold", "transport_strike", "capacity_shortfall"].map((t) => <option key={t} value={t} />)}
                </datalist>
                <SelectField label="Affected supplier" required value={form.affected_supplier_id} onChange={set("affected_supplier_id")} error={err("affected_supplier_id")}>
                  <option value="">Select a supplier</option>
                  {ref.data!.suppliers.map((sp) => <option key={sp.supplier_id} value={sp.supplier_id}>{sp.name.replace(/\s*\(synthetic\)/i, "")} ({sp.supplier_id})</option>)}
                </SelectField>
                <SelectField label="Affected item" required value={form.affected_item_id} onChange={set("affected_item_id")} error={err("affected_item_id")}>
                  <option value="">Select an item</option>
                  {ref.data!.inventory_items.map((it) => <option key={it.item_id} value={it.item_id}>{it.item_id} · {it.description.replace(/\s*\(synthetic\)/i, "")}</option>)}
                </SelectField>
                <TextField label="Affected supplier remaining capacity" required inputMode="numeric" value={form.affected_supplier_remaining_capacity}
                           onChange={set("affected_supplier_remaining_capacity")} error={err("affected_supplier_remaining_capacity")}
                           hint={supplier ? `Units the affected supplier can still deliver (recorded capacity ${supplier.capacity_units.toLocaleString()})` : "Units the affected supplier can still deliver; 0 if none"} />
                <SelectField label="Severity" required value={form.severity} onChange={set("severity")} error={err("severity")}
                             hint="Expedited air freight is only permitted for high or critical severity">
                  <option value="low">Low</option><option value="medium">Medium</option><option value="high">High</option><option value="critical">Critical</option>
                </SelectField>
                <TextField label="Signal date" type="date" required value={form.signal_date} onChange={set("signal_date")} error={err("signal_date")} />
                <TextField label="Required by" type="date" required value={form.required_by_date} onChange={set("required_by_date")} error={err("required_by_date")} />
                <TextField label="Required demand (units)" required inputMode="numeric" value={form.required_demand_units}
                           onChange={set("required_demand_units")} error={err("required_demand_units")} />
                <TextField label="Approved spend limit (USD)" required inputMode="decimal" value={form.approved_spend_limit}
                           onChange={set("approved_spend_limit")} error={err("approved_spend_limit")}
                           hint={MONEY_RE.test(form.approved_spend_limit) ? formatCents(Math.round(Number(form.approved_spend_limit) * 100)) : "e.g. 50000.00"} />
                <div className={s.full}>
                  <TextAreaField label="Description" value={form.description} onChange={set("description")} error={err("description")}
                                 hint="Optional context for reviewers (at most 1,000 characters)" />
                </div>
              </div>
            )}
          </Panel>
          {apiError && (
            <div className={s.submitError}>
              <Callout tone="danger" title={apiError.code === "invalid_input" ? "The signal was rejected by Signal Intake" : "Submission failed"}>
                {apiError.message}
                {apiError.details[0]?.code ? <> ({String(apiError.details[0].code)})</> : null}
                {apiError.runId && <> · <Link to={`/cases/${apiError.runId}`}>View the recorded failed run</Link></>}
              </Callout>
            </div>
          )}
          <div className={s.submitBar}>
            {started ? (
              <span className={s.running} role="status"><Timer size={15} aria-hidden="true" />
                Running the workflow: evidence retrieval, scenario generation and validation. This can take up to a minute.</span>
            ) : <span className={s.muted}>The workflow runs until it needs a manager decision or a manual review.</span>}
            <Button type="submit" variant="primary" icon={<Send size={15} />} loading={submit.isPending}
                    disabled={mode === "file" ? !file : false}>Submit disruption</Button>
          </div>
        </form>
        <aside className={s.helpColumn}>
          <Panel title="What happens next">
            <ol className={s.steps}>
              <li><strong>Signal intake</strong> validates the file and the referenced supplier and item.</li>
              <li><strong>Evidence retrieval</strong> finds approved contract, procedure and policy passages.</li>
              <li><strong>Scenario generation</strong> proposes response plans that cite that evidence.</li>
              <li><strong>Constraint validation</strong> checks stock, lead time, spend limit and supplier allowlist.</li>
              <li><strong>Manager approval</strong> — no plan is final until a supply-chain manager decides.</li>
            </ol>
          </Panel>
        </aside>
      </div>
    </>
  );
}
