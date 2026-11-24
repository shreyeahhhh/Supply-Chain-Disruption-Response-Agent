/** Workspace display labels. Shared wording lives in @/lib/vocabulary and is re-exported here. */

export { CHECK_LABELS } from "@/lib/vocabulary";
import { CHECK_ORDER as ORDER } from "@/lib/vocabulary";
export const CHECK_ORDER: string[] = [...ORDER];

export function claimLabel(ref: string): string {
  const [kind, idx] = ref.split(":");
  if (kind === "action") return `Action ${Number(idx) + 1}`;
  if (kind === "on_hand") return "On-hand stock use";
  if (kind === "assumption") return `Assumption ${Number(idx) + 1}`;
  if (kind === "trade_off") return `Trade-off ${Number(idx) + 1}`;
  return ref;
}

export { OUTCOME_LABELS, TRIGGER_LABELS } from "@/lib/vocabulary";

export const ACTION_TEXT: Record<string, { label: string; text: string; variant: "primary" | "secondary" | "danger" }> = {
  retry_retrieval: { label: "Retry evidence retrieval", text: "Retrieve evidence again (for example after a corrected document was approved and indexed), with a fresh attempt budget.", variant: "primary" },
  regenerate: { label: "Regenerate scenarios", text: "Generate new scenarios from the existing evidence with a fresh attempt budget.", variant: "primary" },
  close: { label: "Close case", text: "End the workflow without a selected plan. No report is produced.", variant: "secondary" },
  escalate: { label: "Escalate case", text: "End the workflow and escalate it outside NEXUS. No report is produced.", variant: "danger" },
};

export function shortName(name: string | null | undefined): string {
  return (name ?? "").replace(/\s*\(synthetic[^)]*\)/i, "");
}
