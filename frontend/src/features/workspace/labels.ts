/** Display labels for backend vocabularies used in the workspace. */

export const CHECK_LABELS: Record<string, { title: string; text: string }> = {
  stock: { title: "Stock availability", text: "On-hand use plus ordered units cover demand, within available stock and supplier capacity" },
  lead_time: { title: "Lead-time compliance", text: "Every delivery arrives by the required-by date" },
  spend_limit: { title: "Spend-limit compliance", text: "Purchase plus logistics cost is within the approved spend limit" },
  supplier_allowlist: { title: "Supplier allowlist compliance", text: "Every supplier is approved (not suspended or not approved)" },
};
export const CHECK_ORDER = ["stock", "lead_time", "spend_limit", "supplier_allowlist"];

export function claimLabel(ref: string): string {
  const [kind, idx] = ref.split(":");
  if (kind === "action") return `Action ${Number(idx) + 1}`;
  if (kind === "on_hand") return "On-hand stock use";
  if (kind === "assumption") return `Assumption ${Number(idx) + 1}`;
  if (kind === "trade_off") return `Trade-off ${Number(idx) + 1}`;
  return ref;
}

export const TRIGGER_LABELS: Record<string, string> = {
  initial: "Initial generation",
  auto_retry_insufficient_feasible: "Automatic regeneration (fewer than two feasible)",
  manager_request_changes: "Manager requested changes",
  manual_review_regenerate: "Manual review: regenerate",
  manual_review_retry_retrieval: "Manual review: retry retrieval",
};

export const OUTCOME_LABELS: Record<string, string> = {
  scenarios_generated: "Scenarios generated",
  model_output_invalid: "Model output invalid",
  provider_error: "Provider error",
  rate_limited: "Rate limited",
  context_budget_exceeded: "Prompt budget exceeded",
};

export const ACTION_TEXT: Record<string, { label: string; text: string; variant: "primary" | "secondary" | "danger" }> = {
  retry_retrieval: { label: "Retry evidence retrieval", text: "Retrieve evidence again (for example after a corrected document was approved and indexed), with a fresh attempt budget.", variant: "primary" },
  regenerate: { label: "Regenerate scenarios", text: "Generate new scenarios from the existing evidence with a fresh attempt budget.", variant: "primary" },
  close: { label: "Close case", text: "End the workflow without a selected plan. No report is produced.", variant: "secondary" },
  escalate: { label: "Escalate case", text: "End the workflow and escalate it outside NEXUS. No report is produced.", variant: "danger" },
};

export function shortName(name: string | null | undefined): string {
  return (name ?? "").replace(/\s*\(synthetic[^)]*\)/i, "");
}
