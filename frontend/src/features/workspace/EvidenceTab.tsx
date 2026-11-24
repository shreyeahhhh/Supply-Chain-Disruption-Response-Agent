/**
 * Supporting documents tab: what the document search found for each topic the plans must be backed by. The
 * search, its result per topic and each document's validity are the backend's (Policy Retrieval); ranks, scores,
 * tags and query identifiers stay available under "Technical details".
 */
import { FileText } from "lucide-react";
import type { RunDetail } from "@/api/types";
import { Badge, EmptyState, Panel, TechnicalDetails } from "@/components/ui";
import { formatDate, humanize } from "@/lib/format";
import { EVIDENCE_STATUS_LABELS } from "@/lib/vocabulary";
import { useEvidence } from "@/features/evidence/EvidenceProvider";
import { CitationChip } from "@/features/evidence/CitationChip";
import { VALIDITY_META } from "@/features/evidence/validity";
import s from "./workspace.module.css";

/** Topic names for the backend's fixed retrieval queries (labels only). */
export const QUERY_LABELS: Record<string, string> = {
  "Q-ALT": "Using alternate suppliers", "Q-AIR": "Expedited air freight", "Q-STD": "Standard freight",
  "Q-INV": "Using on-hand stock", "Q-ALLOW": "Approved supplier list", "Q-SPEND": "Spend approval",
};

interface Item { query_id: string; rank: number; chunk_id: string; score: number; doc_id: string; doc_name: string;
  version: number; page: number; section_id: string; evidence_status: string; tags: string[] }

export function EvidenceTab({ detail: d }: { detail: RunDetail }) {
  const { open } = useEvidence();
  const ev = d.evidence as { retrieval_round?: number; overall?: string; per_query?: Record<string, string>; items?: Item[] };
  const items = ev.items ?? [];
  const asOf = (d.case?.signal_date as string | undefined) ?? undefined;
  if (!ev.overall) return <Panel><EmptyState title="No document search yet">The case stopped before NEXUS searched for supporting documents.</EmptyState></Panel>;
  const byQuery = new Map<string, Item[]>();
  for (const it of items) byQuery.set(it.query_id, [...(byQuery.get(it.query_id) ?? []), it]);
  const overall = EVIDENCE_STATUS_LABELS[ev.overall] ?? { label: humanize(ev.overall), tone: "neutral" as const };
  const topics = Object.entries(ev.per_query ?? {});
  const found = topics.filter(([, st]) => st === "evidenced").length;

  return (
    <div className={s.stack}>
      <Panel title="Supporting documents"
             description={`NEXUS searched the approved document library for each topic below. Response plans may only rely on documents that are usable on the reporting date${asOf ? ` (${formatDate(asOf)})` : ""}.`}
             actions={<Badge tone={overall.tone} dot>{found} of {topics.length} topics backed</Badge>}>
        <ul className={s.topicList}>
          {topics.map(([q, status]) => {
            const st = EVIDENCE_STATUS_LABELS[status] ?? { label: humanize(status), tone: "neutral" as const };
            const docs = (byQuery.get(q) ?? []).sort((a, b) => a.rank - b.rank);
            return (
              <li key={q} className={s.topic}>
                <div className={s.topicHead}>
                  <span className={s.strong}>{QUERY_LABELS[q] ?? q}</span>
                  <Badge tone={st.tone}>{st.label}</Badge>
                </div>
                {docs.length === 0 ? <p className={s.sub}>No document matched this topic.</p> : (
                  <ul className={s.docList}>
                    {docs.map((h) => {
                      const v = VALIDITY_META[h.evidence_status] ?? { label: humanize(h.evidence_status), tone: "neutral" as const };
                      return (
                        <li key={h.chunk_id}>
                          <button type="button" className={s.docRow} onClick={() => open(h.chunk_id, { asOf, score: h.score, queryId: h.query_id })}>
                            <FileText size={15} className={s.docIcon} aria-hidden="true" />
                            <span className={s.docMain}>
                              <span className={s.docName}>{h.doc_name}</span>
                              <span className={s.sub}>{h.doc_id} · version {h.version} · section {h.section_id.replace(/^s/, "")} · page {h.page}</span>
                            </span>
                            <Badge tone={v.tone}>{v.label}</Badge>
                            <span className={s.docOpen}>Read passage</span>
                          </button>
                        </li>
                      );
                    })}
                  </ul>
                )}
              </li>
            );
          })}
        </ul>
        <TechnicalDetails hint="search round, ranks, scores and tags">
          <p className={s.sub}>Search round {ev.retrieval_round ?? 1}; up to three approved passages per query; validity evaluated on the reporting date.</p>
          <div className={s.tableScroll}>
            <table className={s.simpleTable}>
              <thead><tr><th>Query</th><th>Rank</th><th>Source</th><th>Section · page</th><th>Tags</th><th className={s.num}>Score</th><th>Passage</th></tr></thead>
              <tbody>
                {items.slice().sort((a, b) => a.query_id.localeCompare(b.query_id) || a.rank - b.rank).map((h) => (
                  <tr key={`${h.query_id}:${h.chunk_id}`}>
                    <td className="nx-mono">{h.query_id}</td>
                    <td>{h.rank}</td>
                    <td>{h.doc_id} v{h.version}</td>
                    <td>{h.section_id} · p.{h.page}</td>
                    <td className={s.tagCell}>{h.tags.length ? h.tags.join(", ") : "—"}</td>
                    <td className={s.num}>{h.score.toFixed(3)}</td>
                    <td><CitationChip chunkId={h.chunk_id} info={{ asOf, score: h.score, queryId: h.query_id }} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </TechnicalDetails>
      </Panel>
    </div>
  );
}
