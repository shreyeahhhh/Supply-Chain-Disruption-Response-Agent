/**
 * Knowledge & Documents: the company's document library of approved contracts, procedures and supplier policies.
 * GET /knowledge/sources gives every registered document version with its approval, dates, validity (computed by
 * the backend for the chosen date) and whether it is in the active document index. The Domain Expert approves or
 * rejects draft versions and retires approved ones here (DraftsPanel; the backend rebuilds the index); everyone
 * else reads.
 */
import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { CalendarClock, FileSearch, FileText, Library, Lock, RotateCcw, Search } from "lucide-react";
import { ApiError } from "@/api/client";
import { approvalsApi, identityApi, knowledgeApi } from "@/api/endpoints";
import { useIdentity } from "@/auth/IdentityProvider";
import { can } from "@/auth/permissions";
import { Button } from "@/components/ui";
import { ReasonDialog } from "@/components/ui/ReasonDialog";
import { DraftsPanel } from "./DraftsPanel";
import type { KnowledgeSource } from "@/api/types";
import { PageHeader } from "@/components/layout/PageHeader";
import { Badge, Disclosure, Drawer, EmptyState, ErrorState, Skeleton, TechnicalDetails } from "@/components/ui";
import { cx } from "@/lib/cx";
import { formatDate, formatDateTime, humanize, personName } from "@/lib/format";
import { useMediaQuery } from "@/lib/useMediaQuery";
import { DOC_TYPE_LABELS, VALIDITY_META } from "@/features/evidence/validity";
import s from "./knowledge.module.css";

const SHELVES: Array<{ type: string; label: string; plural: string; what: string }> = [
  { type: "contract", label: "Contract", plural: "Contracts", what: "Agreements with suppliers: alternate sourcing, capacity, pricing" },
  { type: "sop", label: "Procedure", plural: "Procedures", what: "How disruptions are handled: stock use, freight, decision control" },
  { type: "supplier_policy", label: "Supplier policy", plural: "Supplier policies", what: "Approved suppliers and spend control" },
];

export interface DocumentEntry { doc_id: string; name: string; doc_type: string; current: KnowledgeSource; versions: KnowledgeSource[] }

/** Groups document versions by document; the current version is the newest approved one (else the newest). */
export function groupDocuments(sources: KnowledgeSource[]): DocumentEntry[] {
  const by = new Map<string, KnowledgeSource[]>();
  for (const v of sources) by.set(v.doc_id, [...(by.get(v.doc_id) ?? []), v]);
  return [...by.entries()].map(([doc_id, vs]) => {
    const versions = [...vs].sort((a, b) => b.version - a.version);
    const current = versions.find((v) => v.approval_status === "approved") ?? versions[0]!;
    return { doc_id, name: current.name, doc_type: current.doc_type, current, versions };
  }).sort((a, b) => a.name.localeCompare(b.name));
}

export function filterDocuments(docs: DocumentEntry[], f: { search: string; type: string; attention: boolean }): DocumentEntry[] {
  const q = f.search.trim().toLowerCase();
  return docs.filter((d) => (f.type === "all" || d.doc_type === f.type)
    && (!f.attention || d.current.validity !== "usable" || !d.current.indexed)
    && (!q || `${d.name} ${d.doc_id}`.toLowerCase().includes(q)));
}

function daysFrom(from: string, to: string): number {
  return Math.round((Date.parse(`${to}T00:00:00Z`) - Date.parse(`${from}T00:00:00Z`)) / 86_400_000);
}
function relative(from: string, to: string): string {
  const d = daysFrom(from, to);
  if (d === 0) return "today";
  return d > 0 ? `in ${d} ${d === 1 ? "day" : "days"}` : `${-d} ${d === -1 ? "day" : "days"} ago`;
}
const plain = (n: string) => n.replace(/\s*\(synthetic\)/i, "");

export function KnowledgePage() {
  const { user } = useIdentity();
  const canDecide = !!user && can(user.role, "knowledge:approve");
  const seesDrafts = !!user && can(user.role, "knowledge:drafts");
  const [asOf, setAsOf] = useState("");
  const [search, setSearch] = useState("");
  const [type, setType] = useState("all");
  const [attention, setAttention] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const narrow = useMediaQuery("(max-width: 1100px)");
  const q = useQuery({ queryKey: ["knowledge", "sources", asOf || "today"], queryFn: ({ signal }) => knowledgeApi.sources(asOf ? { as_of: asOf } : {}, signal) });
  const identities = useQuery({ queryKey: ["identities"], queryFn: ({ signal }) => identityApi.identities(signal), retry: false, staleTime: 300_000 });
  const names = new Map((identities.data?.identities ?? []).map((i) => [i.user_id, i.display_name]));
  const docs = useMemo(() => groupDocuments(q.data?.sources ?? []), [q.data]);
  const shown = useMemo(() => filterDocuments(docs, { search, type, attention }), [docs, search, type, attention]);
  const selected = docs.find((d) => d.doc_id === selectedId) ?? shown[0] ?? null;
  const evaluatedOn = q.data?.as_of ?? "";
  const usable = docs.filter((d) => d.current.validity === "usable").length;
  const attentionCount = docs.filter((d) => d.current.validity !== "usable" || !d.current.indexed).length;
  const build = q.data?.active_index_build ?? null;
  const open = (id: string) => { setSelectedId(id); if (narrow) setDrawerOpen(true); };

  return (
    <div className={s.page}>
      <PageHeader eyebrow="Knowledge" title="Knowledge & Documents"
                  info="The approved documents NEXUS may rely on: contracts, procedures and supplier policies, with their version and whether they are valid evidence today. The library is read-only here."
                  actions={canDecide ? undefined : <span className={s.readOnly} title="Documents are approved by a Domain Expert and indexed through the governed ingestion process."><Lock size={13} aria-hidden="true" /> Read-only library</span>} />

      {seesDrafts && <DraftsPanel canDecide={canDecide} userId={user?.user_id ?? null} />}

      <section className={s.libraryBar} aria-label="Library status">
        {q.isLoading ? <Skeleton width="50%" height={20} /> : q.isError ? null : (
          <div className={s.libraryStatus}>
            <span><strong>{docs.length}</strong> documents</span>
            <span className={s.sep} aria-hidden="true" />
            <span className={usable === docs.length ? s.ok : s.warn}><strong>{usable}</strong> usable as evidence on {formatDate(evaluatedOn)}</span>
            <span className={s.sep} aria-hidden="true" />
            <span className={build ? s.ok : s.warn}>{build ? `Document index up to date · built ${formatDateTime(String(build.built_at))}` : "No active document index"}</span>
          </div>
        )}
        <label className={s.asOf}>
          <CalendarClock size={14} aria-hidden="true" />
          <span>Check validity on</span>
          <input type="date" value={asOf} onChange={(e) => setAsOf(e.target.value)} aria-label="Check validity on" />
          {asOf && <button type="button" className={s.reset} onClick={() => setAsOf("")}><RotateCcw size={12} aria-hidden="true" /> Today</button>}
        </label>
      </section>

      {q.isError ? <ErrorState error={q.error} title="Documents could not be loaded" onRetry={() => void q.refetch()} /> : (
        <div className={s.library}>
          <div className={s.shelfColumn}>
            <div className={s.libraryTools}>
              <label className={s.search}>
                <Search size={15} aria-hidden="true" />
                <input type="search" placeholder="Search by title or document ID" value={search} onChange={(e) => setSearch(e.target.value)} aria-label="Search documents" />
              </label>
              <div className={s.typeTabs} role="group" aria-label="Document type">
                {[{ type: "all", plural: "All" }, ...SHELVES].map((t) => (
                  <button key={t.type} type="button" aria-pressed={type === t.type} className={cx(s.typeTab, type === t.type && s.typeOn)} onClick={() => setType(t.type)}>{t.plural}</button>
                ))}
              </div>
              <label className={s.attention}><input type="checkbox" checked={attention} onChange={(e) => setAttention(e.target.checked)} /> Needs attention only ({attentionCount})</label>
            </div>

            {q.isLoading ? <div className={s.loading}>{[0, 1, 2].map((i) => <Skeleton key={i} height={56} />)}</div>
              : docs.length === 0 ? <EmptyState icon={<Library size={20} />} title="No documents are registered">The library is empty until the ingestion process registers the approved documents.</EmptyState>
                : shown.length === 0 ? <EmptyState title="No document matches" />
                  : (
                    <div className={s.shelves}>
                      {SHELVES.map((shelf) => {
                        const items = shown.filter((d) => d.doc_type === shelf.type);
                        if (items.length === 0) return null;
                        return (
                          <section key={shelf.type} className={s.shelf} aria-label={shelf.plural}>
                            <header className={s.shelfHead}><h2>{shelf.plural} <span className={s.shelfCount}>{items.length}</span></h2></header>
                            <ul className={s.docList}>
                              {items.map((d) => {
                                const v = VALIDITY_META[d.current.validity];
                                return (
                                  <li key={d.doc_id}>
                                    <button type="button" className={cx(s.docRow, selected?.doc_id === d.doc_id && !narrow && s.docRowOn)} onClick={() => open(d.doc_id)}
                                            aria-current={selected?.doc_id === d.doc_id && !narrow ? "true" : undefined}>
                                      <FileText size={18} className={s.docIcon} aria-hidden="true" />
                                      <span className={s.docMain}>
                                        <span className={s.docTitle}>{plain(d.name)}</span>
                                        <span className={s.docMeta}>{d.doc_id} · version {d.current.version}{d.versions.length > 1 ? ` (${d.versions.length} versions)` : ""} · review due {formatDate(d.current.review_due_date)}</span>
                                      </span>
                                      <Badge tone={v?.tone ?? "neutral"} dot>{v?.label ?? humanize(d.current.validity)}</Badge>
                                    </button>
                                  </li>
                                );
                              })}
                            </ul>
                          </section>
                        );
                      })}
                    </div>
                  )}
          </div>

          {!narrow && (
            <aside className={s.detailPane} aria-label="Document details">
              {selected ? <DocumentDetail doc={selected} evaluatedOn={evaluatedOn} names={names} canRetire={canDecide} /> : q.isLoading ? <Skeleton height={300} /> : <EmptyState title="Select a document" />}
            </aside>
          )}
        </div>
      )}

      {narrow && selected && (
        <Drawer open={drawerOpen} title={plain(selected.name)} subtitle={<>{selected.doc_id} · version {selected.current.version}</>} onClose={() => setDrawerOpen(false)}>
          <DocumentDetail doc={selected} evaluatedOn={evaluatedOn} names={names} canRetire={canDecide} inDrawer />
        </Drawer>
      )}

      <div className={s.footer}>
        <Disclosure summary="What the document statuses mean">
          <ul className={s.legend}>
            {["usable", "stale_review_expired", "superseded", "expired", "not_yet_effective", "unapproved"].map((k) => (
              <li key={k}><Badge tone={VALIDITY_META[k]!.tone}>{VALIDITY_META[k]!.label}</Badge><span>{VALIDITY_META[k]!.text}</span></li>
            ))}
          </ul>
        </Disclosure>
        {build && (
          <TechnicalDetails hint="document index build">
            <dl className={s.tech}>
              <div><dt>Index build</dt><dd className="nx-mono">{String(build.index_build_id)}</dd></div>
              <div><dt>Embedding model</dt><dd className="nx-mono">{String(build.embedding_model)}</dd></div>
              <div><dt>Dimensions</dt><dd>{String(build.embedding_dim ?? "—")}</dd></div>
              <div><dt>Chunking</dt><dd>{build.chunk_size ? `${String(build.chunk_size)} characters, ${String(build.chunk_overlap ?? 0)} overlap` : "—"}</dd></div>
            </dl>
          </TechnicalDetails>
        )}
      </div>
    </div>
  );
}

function DocumentDetail({ doc, evaluatedOn, names, inDrawer, canRetire }: { doc: DocumentEntry; evaluatedOn: string; names: Map<string, string>; inDrawer?: boolean; canRetire?: boolean }) {
  const c = doc.current;
  const client = useQueryClient();
  const [retiring, setRetiring] = useState<number | null>(null);
  const retire = useMutation({
    mutationFn: ({ version, reason }: { version: number; reason: string }) => approvalsApi.retire(doc.doc_id, version, reason),
    onSuccess: () => { setRetiring(null); void client.invalidateQueries({ queryKey: ["knowledge"] }); },
  });
  const approvedCount = doc.versions.filter((x) => x.approval_status === "approved").length;
  const v = VALIDITY_META[c.validity];
  const shelf = SHELVES.find((x) => x.type === doc.doc_type);
  const reviewIn = evaluatedOn ? daysFrom(evaluatedOn, c.review_due_date) : null;
  return (
    <div className={s.detail}>
      {!inDrawer && (
        <header className={s.detailHead}>
          <span className={s.detailType}>{shelf?.label ?? DOC_TYPE_LABELS[doc.doc_type] ?? humanize(doc.doc_type)}</span>
          <h2 className={s.detailTitle}>{plain(doc.name)}</h2>
          <span className={s.docMeta}>{doc.doc_id} · version {c.version}</span>
        </header>
      )}
      <div className={cx(s.validity, s[`validity-${v?.tone ?? "neutral"}`])}>
        <Badge tone={v?.tone ?? "neutral"} dot>{v?.label ?? humanize(c.validity)}</Badge>
        <p>{c.validity === "usable"
          ? `Response plans may cite this document as a supporting document on ${formatDate(evaluatedOn)}.`
          : `Response plans cannot cite this document on ${formatDate(evaluatedOn)}: ${(v?.text ?? humanize(c.validity)).replace(/^./, (x) => x.toLowerCase())}.`}</p>
      </div>
      <dl className={s.facts}>
        <div><dt>Approval</dt><dd>{c.approval_status === "approved" ? `Approved${c.approved_by ? ` by ${personName(names.get(c.approved_by) ?? c.approved_by)}` : ""}` : humanize(c.approval_status)}</dd></div>
        <div><dt>In effect from</dt><dd>{formatDate(c.effective_date)}</dd></div>
        <div><dt>Review due</dt><dd>{formatDate(c.review_due_date)}{evaluatedOn && <span className={reviewIn !== null && reviewIn < 0 ? s.warnText : s.subtle}>{" · "}{relative(evaluatedOn, c.review_due_date)}</span>}</dd></div>
        <div><dt>Expires</dt><dd>{c.expiry_date ? formatDate(c.expiry_date) : "No expiry date"}</dd></div>
        <div><dt>Searchable by NEXUS</dt><dd>{c.indexed ? "Yes, in the current document index" : "No, not in the current document index"}</dd></div>
      </dl>
      <div className={s.versions}>
        <h3>Version history</h3>
        <ul>
          {doc.versions.map((ver) => (
            <li key={ver.version} className={ver.version === c.version ? s.versionCurrent : undefined}>
              <span className={s.versionNo}>v{ver.version}</span>
              <span className={s.versionMain}>{ver.version === c.version ? "Current version" : "Earlier version"} · {humanize(ver.approval_status)} · in effect from {formatDate(ver.effective_date)}</span>
              <Badge tone={VALIDITY_META[ver.validity]?.tone ?? "neutral"}>{VALIDITY_META[ver.validity]?.label ?? humanize(ver.validity)}</Badge>
              {canRetire && ver.approval_status === "approved" && approvedCount > 1 && (
                <Button size="sm" variant="ghost" onClick={() => setRetiring(ver.version)}>Retire</Button>
              )}
            </li>
          ))}
        </ul>
        {doc.versions.length === 1 && <p className={s.subtle}>Only one version is registered.</p>}
      </div>
      <ReasonDialog open={retiring !== null} title={`Retire ${doc.doc_id} v${retiring ?? ""}?`} confirmLabel="Retire and rebuild index"
                    confirmVariant="danger" busy={retire.isPending}
                    error={retire.error instanceof ApiError ? retire.error.message : null}
                    onCancel={() => { setRetiring(null); retire.reset(); }}
                    onConfirm={(reason) => retiring !== null && retire.mutate({ version: retiring, reason })}>
        <p className={s.subtle}>It stops being evidence for new cases. Cases already running keep the evidence they used.</p>
      </ReasonDialog>
      <div className={s.detailActions}>
        <Link to={`/ask?q=${encodeURIComponent(`What does the ${plain(doc.name)} say about `)}`} className={s.askLink}>
          <FileSearch size={15} aria-hidden="true" /> Ask a question about this document</Link>
      </div>
    </div>
  );
}
