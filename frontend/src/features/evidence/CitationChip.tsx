import { FileText } from "lucide-react";
import { cx } from "@/lib/cx";
import { useEvidence, type EvidenceContextInfo } from "./EvidenceProvider";
import s from "./evidence.module.css";

/** Parses "IB-…:DOC-ID:v2:s3:c0" into a short readable label; the chunk id itself is never altered. */
export function citationLabel(chunkId: string): string {
  const parts = chunkId.split(":");
  if (parts.length >= 5) return `${parts[parts.length - 4]} ${parts[parts.length - 3]} §${parts[parts.length - 2]!.replace(/^s/, "")}`;
  return chunkId;
}

export function CitationChip({ chunkId, info, tone }: { chunkId: string; info?: EvidenceContextInfo; tone?: "ok" | "fail" }) {
  const { open } = useEvidence();
  return (
    <button type="button" className={cx(s.chip, tone === "ok" && s.chipOk, tone === "fail" && s.chipFail)}
            onClick={() => open(chunkId, info)} title={`Open cited passage ${chunkId}`}>
      <FileText size={12} aria-hidden="true" />{citationLabel(chunkId)}
    </button>
  );
}
