/**
 * Evidence side panel. Any citation in the app calls ``useEvidence().open(chunkId, {...})``; the panel loads the
 * actual cited passage from GET /knowledge/chunks/{id} (A6). Nothing is fabricated: if a field is not available
 * from the backend it is shown as unavailable, and an unknown chunk shows the backend's error.
 */
import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { BookOpen, ShieldCheck, Tag } from "lucide-react";
import { knowledgeApi } from "@/api/endpoints";
import { Badge, Drawer, ErrorState, KeyValue, Skeleton } from "@/components/ui";
import { formatDate, humanize } from "@/lib/format";
import { VALIDITY_META, DOC_TYPE_LABELS } from "./validity";
import s from "./evidence.module.css";

export interface EvidenceContextInfo {
  /** Date on which validity is evaluated (case signal date for workflow evidence; the answer date for Q&A). */
  asOf?: string;
  /** Retrieval score and query when the citation comes from a retrieval result. */
  score?: number | null;
  queryId?: string | null;
  /** Where the citation was used, e.g. "Scenario 2 · action 1". */
  usedFor?: string;
}

interface EvidenceApi {
  open: (chunkId: string, info?: EvidenceContextInfo) => void;
}

const EvidenceContext = createContext<EvidenceApi | null>(null);

export function EvidenceProvider({ children }: { children: ReactNode }) {
  const [current, setCurrent] = useState<{ chunkId: string; info: EvidenceContextInfo } | null>(null);
  const open = useCallback((chunkId: string, info: EvidenceContextInfo = {}) => setCurrent({ chunkId, info }), []);
  const api = useMemo(() => ({ open }), [open]);
  return (
    <EvidenceContext.Provider value={api}>
      {children}
      {current && <EvidencePanel chunkId={current.chunkId} info={current.info} onClose={() => setCurrent(null)} />}
    </EvidenceContext.Provider>
  );
}

export function useEvidence(): EvidenceApi {
  const ctx = useContext(EvidenceContext);
  if (!ctx) throw new Error("useEvidence must be used inside <EvidenceProvider>");
  return ctx;
}

function EvidencePanel({ chunkId, info, onClose }: { chunkId: string; info: EvidenceContextInfo; onClose: () => void }) {
  const q = useQuery({ queryKey: ["chunk", chunkId, info.asOf ?? null], queryFn: ({ signal }) => knowledgeApi.chunk(chunkId, info.asOf, signal) });
  const c = q.data;
  const validity = c ? (VALIDITY_META[c.validity] ?? { label: humanize(c.validity), tone: "warning" as const, text: "" }) : null;
  return (
    <Drawer open title={c ? c.doc_name : "Evidence"} onClose={onClose}
            subtitle={c ? <>{c.doc_id} · version {c.version} · {DOC_TYPE_LABELS[c.doc_type] ?? humanize(c.doc_type)}</> : chunkId}>
      {q.isLoading && <div className={s.loading}><Skeleton height={18} /><Skeleton height={120} /><Skeleton height={80} /></div>}
      {q.isError && <ErrorState error={q.error} title="This passage could not be loaded" onRetry={() => void q.refetch()} />}
      {c && validity && (
        <div className={s.panel}>
          <div className={s.status}>
            <Badge tone={validity.tone} dot>{validity.label}</Badge>
            <Badge tone={c.approval_status === "approved" ? "success" : "warning"}>{humanize(c.approval_status)}</Badge>
            {c.in_active_index ? <Badge tone="outline">In active index</Badge> : <Badge tone="warning">Not in active index</Badge>}
          </div>
          {validity.text && <p className={s.validityText}>{validity.text} (evaluated for {formatDate(c.as_of)}).</p>}

          <section>
            <h3 className={s.heading}><BookOpen size={14} aria-hidden="true" />
              {c.section_heading ?? `Section ${c.section_id}`} <span className={s.page}>· page {c.page}</span></h3>
            <blockquote className={s.passage}>{c.text}</blockquote>
            {info.usedFor && <p className={s.usedFor}>Cited for: {info.usedFor}</p>}
          </section>

          {c.tags.length > 0 && (
            <section>
              <h3 className={s.heading}><Tag size={14} aria-hidden="true" /> Approved claim tags</h3>
              <ul className={s.tags}>
                {c.tags.map((t) => (
                  <li key={t.tag}>
                    <span className={s.tagName}>{humanize(t.tag)}</span>
                    <span className={s.tagScope}>
                      {t.scope_supplier_ids ? `Suppliers: ${t.scope_supplier_ids.join(", ")}` : "Any supplier"}
                      {t.scope_modes ? ` · Modes: ${t.scope_modes.join(", ")}` : ""}
                    </span>
                  </li>
                ))}
              </ul>
              <p className={s.note}><ShieldCheck size={12} aria-hidden="true" /> Tags come from the Domain Expert-approved
                manifest, never from document text or the model.</p>
            </section>
          )}

          <section>
            <h3 className={s.heading}>Citation metadata</h3>
            <KeyValue items={[
              ["Document", `${c.doc_id} v${c.version}`],
              ["Approved by", c.approved_by],
              ["Effective", formatDate(c.effective_date)],
              ["Review due", formatDate(c.review_due_date)],
              ["Expiry", c.expiry_date ? formatDate(c.expiry_date) : "None"],
              ["Retrieval score", info.score != null ? info.score.toFixed(3) : null],
              ["Query", info.queryId ?? null],
              ["Chunk", <span className="nx-mono">{c.chunk_id}</span>],
              ["Characters", `${c.char_start}–${c.char_end}`],
              ["Index build", <span className="nx-mono">{c.index_build_id}</span>],
            ]} />
          </section>
        </div>
      )}
    </Drawer>
  );
}
