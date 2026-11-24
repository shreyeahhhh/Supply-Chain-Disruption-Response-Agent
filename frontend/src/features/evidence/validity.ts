import type { Tone } from "@/components/ui";

/** Labels for the backend's document validity values (services/knowledge_manifest.DocumentStatus) and chunk status. */
export const VALIDITY_META: Record<string, { label: string; tone: Tone; text: string }> = {
  usable: { label: "Usable evidence", tone: "success", text: "Approved, current version, effective, not expired and within its review date" },
  stale_review_expired: { label: "Stale: review overdue", tone: "warning", text: "The document's review date has passed" },
  superseded: { label: "Superseded", tone: "warning", text: "A newer approved version of this document exists" },
  expired: { label: "Expired", tone: "danger", text: "The document has expired" },
  not_yet_effective: { label: "Not yet effective", tone: "warning", text: "The document is not effective yet" },
  unapproved: { label: "Not approved", tone: "danger", text: "The document is not approved" },
  below_threshold: { label: "Below relevance threshold", tone: "neutral", text: "Retrieved, but not relevant enough to count as evidence" },
};

/** Labels for the backend's document types (models.enums.DocType). */
export const DOC_TYPE_LABELS: Record<string, string> = { contract: "Contract", sop: "Standard operating procedure", supplier_policy: "Supplier policy" };
