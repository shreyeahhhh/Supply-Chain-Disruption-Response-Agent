/**
 * Knowledge & Documents: read-only visibility of the registered policy documents (GET /knowledge/sources).
 * Validity, approval and index membership are the backend's (T5 document_validity, the active index build);
 * the "as of" date is only passed through so a user can see how validity changes over time. No document
 * operation is offered: documents are registered, approved and indexed by the governed ingestion pipeline.
 */
import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { BookCheck, Database, Library, RotateCcw, Search, ShieldCheck, TriangleAlert } from "lucide-react";
import { identityApi, knowledgeApi } from "@/api/endpoints";
import type { KnowledgeSource } from "@/api/types";
import { PageHeader } from "@/components/layout/PageHeader";
import { Badge, Callout, DataTable, EmptyState, ErrorState, KeyValue, Panel, Skeleton, type Column } from "@/components/ui";
import { formatDate, formatDateTime, humanize, personName } from "@/lib/format";
import { DOC_TYPE_LABELS, VALIDITY_META } from "@/features/evidence/validity";
import { knowledgeHealth } from "@/features/overview/derive";
import o from "@/features/overview/overview.module.css";
import s from "./knowledge.module.css";

const APPROVAL_TONE: Record<string, "success" | "warning" | "neutral"> = { approved: "success", draft: "warning", retired: "neutral" };

interface Filters { search: string; type: string; validity: string }
const NO_FILTERS: Filters = { search: "", type: "all", validity: "all" };

export function filterSources(sources: KnowledgeSource[], f: Filters): KnowledgeSource[] {
  const q = f.search.trim().toLowerCase();
  return sources.filter((d) => (f.type === "all" || d.doc_type === f.type)
    && (f.validity === "all" || (f.validity === "not_usable" ? d.validity !== "usable" : d.validity === f.validity))
    && (!q || `${d.name} ${d.doc_id}`.toLowerCase().includes(q)));
}

export function KnowledgePage() {
  const [asOf, setAsOf] = useState("");
  const [filters, setFilters] = useState<Filters>(NO_FILTERS);
  const q = useQuery({
    queryKey: ["knowledge", "sources", asOf || "today"],
    queryFn: ({ signal }) => knowledgeApi.sources(asOf ? { as_of: asOf } : {}, signal),
  });
  const identities = useQuery({ queryKey: ["identities"], queryFn: ({ signal }) => identityApi.identities(signal), retry: false, staleTime: 300_000 });
  const names = new Map((identities.data?.identities ?? []).map((i) => [i.user_id, i.display_name]));
  const sources = q.data?.sources ?? [];
  const rows = useMemo(() => filterSources(sources, filters), [sources, filters]);
  const health = knowledgeHealth(sources);
  const build = q.data?.active_index_build ?? null;
  const set = (patch: Partial<Filters>) => setFilters((f) => ({ ...f, ...patch }));
  const filtered = JSON.stringify(filters) !== JSON.stringify(NO_FILTERS);

  const columns: Column<KnowledgeSource>[] = [
    { key: "doc", header: "Document", sortValue: (d) => d.name, render: (d) => (
      <div className={s.cell}><span className={s.strong}>{d.name}</span>
        <span className={s.sub}><span className={s.mono}>{d.doc_id}</span> · {DOC_TYPE_LABELS[d.doc_type] ?? humanize(d.doc_type)}</span></div>) },
    { key: "version", header: "Version", align: "right", sortValue: (d) => d.version, render: (d) => <span className="nx-tabular">v{d.version}</span> },
    { key: "approval", header: "Approval", sortValue: (d) => d.approval_status, render: (d) => (
      <div className={s.cell}><Badge tone={APPROVAL_TONE[d.approval_status] ?? "neutral"}>{humanize(d.approval_status)}</Badge>
        {d.approved_by && <span className={s.sub}>{personName(names.get(d.approved_by) ?? d.approved_by)}</span>}</div>) },
    { key: "dates", header: "Dates", sortValue: (d) => d.review_due_date, secondary: true, render: (d) => (
      <div className={s.cell}>
        <span className={s.nowrap}>{formatDate(d.effective_date)} → review {formatDate(d.review_due_date)}</span>
        <span className={s.sub}>{d.expiry_date ? `Expires ${formatDate(d.expiry_date)}` : "No expiry date"}</span>
      </div>) },
    { key: "index", header: "Index", sortValue: (d) => (d.indexed ? 0 : 1), render: (d) => d.indexed
      ? <Badge tone="info" title="Part of the active index build used for retrieval">Indexed</Badge>
      : <Badge tone="outline" title="Not part of the active index build">Not indexed</Badge> },
    { key: "validity", header: "Evidence validity", sortValue: (d) => (d.validity === "usable" ? 0 : 1), render: (d) => {
      const m = VALIDITY_META[d.validity];
      return <Badge tone={m?.tone ?? "neutral"} dot title={m?.text}>{m?.label ?? humanize(d.validity)}</Badge>;
    } },
  ];

  return (
    <>
      <PageHeader eyebrow="Knowledge" title="Knowledge & Documents"
                  description="The approved contracts, procedures and supplier policies NEXUS may cite as evidence, with their version, approval, validity and index status." />

      <Callout tone="info" title="Read-only view">
        Documents are registered, approved and indexed by the governed ingestion pipeline on the backend. Only approved,
        current, indexed documents are used as evidence; this page never changes them.
      </Callout>

      <div className={s.stats} role="group" aria-label="Knowledge summary">
        <Stat icon={<Library size={18} />} label="Registered documents" value={q.data ? health.total : null} />
        <Stat icon={<BookCheck size={18} />} label="Usable as evidence" value={q.data ? health.usable : null} tone="success" />
        <Stat icon={<TriangleAlert size={18} />} label="Approved but not usable" value={q.data ? health.notUsable.length : null}
              tone={health.notUsable.length ? "warning" : undefined} />
        <Stat icon={<Database size={18} />} label="In the active index" value={q.data ? health.indexed : null} />
      </div>

      <div className={s.layout}>
        <Panel flush title="Documents" description={q.data ? `Validity evaluated on ${formatDate(q.data.as_of)} by the backend` : undefined}>
          <div className={o.filters}>
            <label className={o.search}>
              <Search size={15} aria-hidden="true" />
              <input type="search" placeholder="Search document name or ID" value={filters.search}
                     onChange={(e) => set({ search: e.target.value })} aria-label="Search documents" />
            </label>
            <select aria-label="Document type" value={filters.type} onChange={(e) => set({ type: e.target.value })}>
              <option value="all">All types</option>
              {Object.entries(DOC_TYPE_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
            <select aria-label="Evidence validity" value={filters.validity} onChange={(e) => set({ validity: e.target.value })}>
              <option value="all">Any validity</option>
              <option value="usable">Usable evidence</option>
              <option value="not_usable">Not usable</option>
            </select>
            <label className={s.asOf}>
              <span>Validity as of</span>
              <input type="date" value={asOf} onChange={(e) => setAsOf(e.target.value)} aria-label="Validity as of" />
            </label>
            {(filtered || asOf) && (
              <button type="button" className={o.clear} onClick={() => { setFilters(NO_FILTERS); setAsOf(""); }}>
                <RotateCcw size={13} aria-hidden="true" /> Reset</button>
            )}
          </div>
          {q.isLoading && <div className={s.loading}>{[0, 1, 2].map((i) => <Skeleton key={i} height={44} />)}</div>}
          {q.isError && <ErrorState error={q.error} title="Documents could not be loaded" onRetry={() => void q.refetch()} />}
          {q.isSuccess && (
            <DataTable columns={columns} rows={rows} rowKey={(d) => `${d.doc_id}:${d.version}`} pageSize={20} caption="Registered documents"
                       empty={sources.length === 0
                         ? <EmptyState icon={<Library size={20} />} title="No documents are registered">Run the ingestion pipeline on the backend to register the knowledge pack.</EmptyState>
                         : <EmptyState title="No document matches these filters" />} />
          )}
        </Panel>

        <div className={s.aside}>
          <Panel title="Active index build" description="The index retrieval reads from">
            {q.isLoading ? <Skeleton height={120} /> : build ? (
              <KeyValue items={[
                ["Build", <span key="b" className={s.mono}>{String(build.index_build_id)}</span>],
                ["Embedding model", <span key="m" className={s.mono}>{String(build.embedding_model)}</span>],
                ["Dimensions", String(build.embedding_dim ?? "—")],
                ["Chunking", build.chunk_size ? `${String(build.chunk_size)} characters, ${String(build.chunk_overlap ?? 0)} overlap` : "—"],
                ["Built", formatDateTime(String(build.built_at))],
              ]} />
            ) : <EmptyState title="No active index build">Retrieval is unavailable until the backend builds an index.</EmptyState>}
          </Panel>
          {health.notUsable.length > 0 && (
            <Panel title="Needs attention" description="Approved documents that cannot be cited on this date">
              <ul className={s.attention}>
                {health.notUsable.map((d) => (
                  <li key={`${d.doc_id}:${d.version}`}>
                    <span className={s.strong}>{d.name}</span> <span className={s.mono}>{d.doc_id} v{d.version}</span>
                    <div><Badge tone={VALIDITY_META[d.validity]?.tone ?? "warning"}>{VALIDITY_META[d.validity]?.label ?? humanize(d.validity)}</Badge></div>
                  </li>
                ))}
              </ul>
            </Panel>
          )}
          <Panel title="What the validity states mean">
            <ul className={s.legend}>
              {["usable", "stale_review_expired", "superseded", "expired", "not_yet_effective", "unapproved"].map((k) => (
                <li key={k}><Badge tone={VALIDITY_META[k]!.tone}>{VALIDITY_META[k]!.label}</Badge><span>{VALIDITY_META[k]!.text}</span></li>
              ))}
            </ul>
            <p className={s.note}><ShieldCheck size={13} aria-hidden="true" /> Answers and scenarios may cite only usable, indexed documents.</p>
          </Panel>
        </div>
      </div>
    </>
  );
}

function Stat({ icon, label, value, tone }: { icon: React.ReactNode; label: string; value: number | null; tone?: "success" | "warning" }) {
  return (
    <div className={s.stat}>
      <span className={tone === "success" ? s.statIconOk : tone === "warning" ? s.statIconWarn : s.statIcon} aria-hidden="true">{icon}</span>
      <div>
        <div className={s.statValue}>{value === null ? <Skeleton width={28} height={22} /> : value}</div>
        <div className={s.statLabel}>{label}</div>
      </div>
    </div>
  );
}
