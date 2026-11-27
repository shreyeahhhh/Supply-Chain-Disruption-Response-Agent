/**
 * Awaiting approval (docs/design/admin_and_expert.md §3): draft document versions the Domain Expert approves or
 * rejects in the app. Administrators and Compliance Reviewers see the same list read-only. Approving rebuilds the
 * document index on the backend; nothing here edits the knowledge pack files.
 */
import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Eye, FileClock, ShieldCheck, XCircle } from "lucide-react";
import { ApiError } from "@/api/client";
import { approvalsApi } from "@/api/endpoints";
import type { KnowledgeDraft } from "@/api/types";
import { Badge, Button, Drawer, InfoTip, Skeleton, type Tone } from "@/components/ui";
import { ReasonDialog } from "@/components/ui/ReasonDialog";
import { formatDate, formatDateTime, humanize, personName } from "@/lib/format";
import { DOC_TYPE_LABELS } from "@/features/evidence/validity";
import s from "./drafts.module.css";

const STATUS: Record<KnowledgeDraft["status"], { label: string; tone: Tone }> = {
  awaiting_approval: { label: "Awaiting approval", tone: "warning" },
  approved: { label: "Approved", tone: "success" },
  rejected: { label: "Rejected", tone: "neutral" },
  retired: { label: "Retired", tone: "neutral" },
};

export function DraftsPanel({ canDecide, userId }: { canDecide: boolean; userId: string | null }) {
  const client = useQueryClient();
  const q = useQuery({ queryKey: ["knowledge", "drafts"], queryFn: ({ signal }) => approvalsApi.drafts(signal) });
  const [preview, setPreview] = useState<KnowledgeDraft | null>(null);
  const [acting, setActing] = useState<{ draft: KnowledgeDraft; kind: "approve" | "reject" } | null>(null);
  const m = useMutation({
    mutationFn: ({ draft, kind, reason }: { draft: KnowledgeDraft; kind: "approve" | "reject"; reason: string }) =>
      (kind === "approve" ? approvalsApi.approve : approvalsApi.reject)(draft.doc_id, draft.version, reason),
    onSuccess: () => { setActing(null); void client.invalidateQueries({ queryKey: ["knowledge"] }); },
  });
  const drafts = q.data ?? [];
  if (q.isLoading) return <Skeleton height={96} />;
  if (q.isError || drafts.length === 0) return null;
  const waiting = drafts.filter((d) => d.status === "awaiting_approval").length;
  const err = m.error instanceof ApiError ? m.error.message : null;

  return (
    <section className={s.panel} aria-label="Awaiting approval">
      <header className={s.head}>
        <FileClock size={18} aria-hidden="true" className={s.headIcon} />
        <h2 className={s.title}>Awaiting approval</h2>
        <span className={s.count}>{waiting}</span>
        <InfoTip label="Awaiting approval">New document versions are evidence only after a Domain Expert approves them. Approving rebuilds the document index; running cases keep the evidence they already used. The person who prepared a draft cannot approve it.</InfoTip>
      </header>
      <ul className={s.list}>
        {drafts.map((d) => {
          const st = STATUS[d.status];
          const own = !!userId && d.prepared_by === userId;
          return (
            <li key={`${d.doc_id}-${d.version}`} className={s.card}>
              <div className={s.cardTop}>
                <span className={s.docTitle}>{d.title.replace(/\s*\(synthetic\)/i, "")}</span>
                <Badge tone={st.tone} dot>{st.label}</Badge>
              </div>
              <div className={s.meta}>
                <span className={s.chip}>{DOC_TYPE_LABELS[d.doc_type] ?? humanize(d.doc_type)}</span>
                <span className={s.chip}>{d.doc_id} · v{d.version}</span>
                {d.replaces && <span className={s.chip}>Replaces v{d.replaces.version}</span>}
              </div>
              <dl className={s.facts}>
                <div><dt>Effective</dt><dd>{formatDate(d.decision?.effective_date ?? d.planned_effective_date)}</dd></div>
                <div><dt>Review due</dt><dd>{formatDate(d.review_due_date)}{d.replaces && <span className={s.was}> (was {formatDate(d.replaces.review_due_date)})</span>}</dd></div>
                <div><dt>Prepared by</dt><dd>{personName(d.prepared_by_name ?? d.prepared_by ?? "—")}</dd></div>
                <div><dt>Sections</dt><dd>{d.sections.length}</dd></div>
              </dl>
              {d.decision && (
                <p className={s.decision}>
                  {d.decision.decision === "approve" ? <CheckCircle2 size={14} aria-hidden="true" /> : <XCircle size={14} aria-hidden="true" />}
                  <span>{humanize(d.decision.decision)}d by {personName(d.decision.actor_name ?? d.decision.actor_id)} · {formatDateTime(d.decision.decided_at)}</span>
                  <InfoTip label="Decision reason">{d.decision.reason}{d.decision.index_build_id ? ` · Index ${d.decision.index_build_id}` : ""}</InfoTip>
                </p>
              )}
              <div className={s.actions}>
                <Button size="sm" variant="ghost" icon={<Eye size={14} />} onClick={() => setPreview(d)}>Preview</Button>
                {canDecide && d.status === "awaiting_approval" && (
                  <>
                    <Button size="sm" variant="dangerOutline" onClick={() => setActing({ draft: d, kind: "reject" })}>Reject</Button>
                    <Button size="sm" variant="primary" icon={<ShieldCheck size={14} />} disabled={own}
                            title={own ? "You prepared this draft, so another Domain Expert must approve it" : undefined}
                            onClick={() => setActing({ draft: d, kind: "approve" })}>Approve</Button>
                  </>
                )}
              </div>
            </li>
          );
        })}
      </ul>

      <PreviewDrawer draft={preview} onClose={() => setPreview(null)} />
      <ReasonDialog open={acting !== null} busy={m.isPending} error={err}
                    title={acting?.kind === "approve" ? `Approve ${acting.draft.doc_id} v${acting.draft.version}?` : `Reject ${acting?.draft.doc_id ?? ""} v${acting?.draft.version ?? ""}?`}
                    confirmLabel={acting?.kind === "approve" ? "Approve and rebuild index" : "Reject draft"}
                    confirmVariant={acting?.kind === "approve" ? "primary" : "danger"}
                    onCancel={() => { setActing(null); m.reset(); }}
                    onConfirm={(reason) => acting && m.mutate({ ...acting, reason })}>
        <p className={s.dialogText}>{acting?.kind === "approve"
          ? "It becomes evidence for new cases, and the document index is rebuilt. Cases already running keep their evidence."
          : "It stays out of the document index. A corrected version can be prepared as a new draft."}</p>
      </ReasonDialog>
    </section>
  );
}

function PreviewDrawer({ draft, onClose }: { draft: KnowledgeDraft | null; onClose: () => void }) {
  const q = useQuery({ queryKey: ["knowledge", "draft-preview", draft?.doc_id, draft?.version],
    queryFn: ({ signal }) => approvalsApi.preview(draft!.doc_id, draft!.version, signal), enabled: !!draft });
  return (
    <Drawer open={!!draft} onClose={onClose} title={draft ? `${draft.doc_id} v${draft.version}` : ""}
            subtitle="The text NEXUS would index, section by section" width={560}>
      {q.isLoading ? <Skeleton height={200} /> : q.data && (
        <ol className={s.sections}>
          {q.data.sections.map((sec) => (
            <li key={sec.section_id}>
              <div className={s.secHead}><span className={s.secTitle}>{sec.heading}</span><span className={s.secPage}>p. {sec.page}</span></div>
              {sec.tags.length > 0 && <div className={s.tags}>{sec.tags.map((t) => <span key={t} className={s.tag}>{humanize(t)}</span>)}</div>}
              <p className={s.secText}>{sec.text}</p>
            </li>
          ))}
        </ol>
      )}
    </Drawer>
  );
}
