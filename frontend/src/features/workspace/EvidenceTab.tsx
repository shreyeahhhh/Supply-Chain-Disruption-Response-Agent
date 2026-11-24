import type { RunDetail } from "@/api/types";
import { Badge, EmptyState, Panel } from "@/components/ui";
import { humanize } from "@/lib/format";
import { CitationChip } from "@/features/evidence/CitationChip";
import { VALIDITY_META } from "@/features/evidence/validity";
import s from "./workspace.module.css";

const QUERY_LABELS: Record<string, string> = {
  "Q-ALT": "Alternate supplier sourcing", "Q-AIR": "Expedited air freight", "Q-STD": "Standard freight",
  "Q-INV": "Use of on-hand inventory", "Q-ALLOW": "Supplier allowlist policy", "Q-SPEND": "Spend approval policy",
};
const ASSESSMENT_TONE: Record<string, "success" | "warning" | "danger" | "neutral"> = {
  evidenced: "success", not_evidenced: "danger", insufficient_evidence: "warning", stale_source: "warning",
  index_outdated: "warning", retrieval_error: "danger",
};

interface Item { query_id: string; rank: number; chunk_id: string; score: number; doc_id: string; doc_name: string;
  version: number; page: number; section_id: string; evidence_status: string; tags: string[] }

export function EvidenceTab({ detail: d }: { detail: RunDetail }) {
  const ev = d.evidence as { retrieval_round?: number; overall?: string; per_query?: Record<string, string>; items?: Item[] };
  const items = ev.items ?? [];
  const asOf = (d.case?.signal_date as string | undefined) ?? undefined;
  if (!ev.overall) return <Panel><EmptyState title="No evidence retrieved">The run ended before Policy Retrieval.</EmptyState></Panel>;
  const byQuery = new Map<string, Item[]>();
  for (const it of items) byQuery.set(it.query_id, [...(byQuery.get(it.query_id) ?? []), it]);
  return (
    <div className={s.stack}>
      <Panel title="Evidence assessment" description={`Retrieval round ${ev.retrieval_round ?? 1} · top-3 approved passages per query, validity on the signal date`}
             actions={<Badge tone={ASSESSMENT_TONE[ev.overall] ?? "neutral"} dot>{humanize(ev.overall)}</Badge>}>
        <div className={s.queryGrid}>
          {Object.entries(ev.per_query ?? {}).map(([q, status]) => (
            <div key={q} className={s.queryCard}>
              <div className={s.strong}>{QUERY_LABELS[q] ?? q}</div>
              <div className={s.sub}>{q}</div>
              <Badge tone={ASSESSMENT_TONE[status] ?? "neutral"}>{humanize(status)}</Badge>
            </div>
          ))}
        </div>
      </Panel>
      {[...byQuery.entries()].map(([q, hits]) => (
        <Panel key={q} title={QUERY_LABELS[q] ?? q} description={`Query ${q} · ${hits.length} retrieved passages`} flush>
          <div className={s.tableScroll}>
            <table className={s.simpleTable}>
              <thead><tr><th>Rank</th><th>Source</th><th>Section · page</th><th>Tags</th><th className={s.num}>Score</th><th>Status</th><th>Passage</th></tr></thead>
              <tbody>
                {hits.sort((a, b) => a.rank - b.rank).map((h) => {
                  const v = VALIDITY_META[h.evidence_status] ?? { label: humanize(h.evidence_status), tone: "neutral" as const };
                  return (
                    <tr key={h.chunk_id}>
                      <td>{h.rank}</td>
                      <td><div className={s.cell}><span className={s.strong}>{h.doc_id} v{h.version}</span><span className={s.sub}>{h.doc_name}</span></div></td>
                      <td>{h.section_id} · p.{h.page}</td>
                      <td className={s.tagCell}>{h.tags.length ? h.tags.map((t) => humanize(t)).join(", ") : <span className={s.sub}>none</span>}</td>
                      <td className={s.num}>{h.score.toFixed(3)}</td>
                      <td><Badge tone={v.tone}>{v.label}</Badge></td>
                      <td><CitationChip chunkId={h.chunk_id} info={{ asOf, score: h.score, queryId: h.query_id }} /></td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </Panel>
      ))}
    </div>
  );
}
