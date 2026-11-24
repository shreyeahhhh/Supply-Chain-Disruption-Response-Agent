/**
 * Ask Documents: a knowledge-search workspace around the existing POST /knowledge/ask (T10). The backend retrieves
 * approved passages, validates that every statement cites one, and decides Evidenced / Insufficient Evidence /
 * Not Evidenced. The frontend shows that answer as returned; it never retrieves, filters or judges evidence.
 */
import { useEffect, useState, type FormEvent, type KeyboardEvent } from "react";
import { useSearchParams } from "react-router-dom";
import { useMutation } from "@tanstack/react-query";
import { BookOpenCheck, CircleHelp, Clock, FileSearch, FileText, History, Search, ShieldQuestion, TriangleAlert } from "lucide-react";
import { ApiError } from "@/api/client";
import { knowledgeApi } from "@/api/endpoints";
import type { AnswerStatus, QuestionResponse } from "@/api/types";
import { PageHeader } from "@/components/layout/PageHeader";
import { Badge, Button, Callout, ErrorState, Panel, Skeleton, type Tone } from "@/components/ui";
import { cx } from "@/lib/cx";
import { formatDate, formatRelative } from "@/lib/format";
import { CitationChip, citationLabel } from "@/features/evidence/CitationChip";
import { useEvidence } from "@/features/evidence/EvidenceProvider";
import { DOC_TYPE_LABELS, VALIDITY_META } from "@/features/evidence/validity";
import s from "./ask.module.css";

const MIN = 3;
const MAX = 500;
const HISTORY_KEY = "nexus.ask.history";
const HISTORY_LIMIT = 8;

/** Suggestions point at topics the approved knowledge pack covers, plus one it does not (to show Not Evidenced). */
export const SUGGESTIONS: Array<{ topic: string; question: string }> = [
  { topic: "Contract", question: "Which alternate suppliers may be used if Aurora cannot deliver ITEM-VALVE-200?" },
  { topic: "Procedure", question: "When is expedited air freight allowed during a supply disruption?" },
  { topic: "Procedure", question: "How much on-hand inventory may be allocated to a disrupted order?" },
  { topic: "Policy", question: "What spend controls apply to a disruption response plan?" },
  { topic: "Policy", question: "Which suppliers are on the approved supplier list?" },
  { topic: "Outside the documents", question: "What is the warranty period for the V200 control valve?" },
];

export const STATUS_META: Record<AnswerStatus, { tone: Tone; icon: React.ReactNode; title: string; text: string }> = {
  "Evidenced": { tone: "success", icon: <BookOpenCheck size={18} />, title: "Evidenced",
    text: "Every statement below is supported by a cited passage from an approved, current document." },
  "Insufficient Evidence": { tone: "warning", icon: <TriangleAlert size={18} />, title: "Insufficient evidence",
    text: "The approved documents support only part of an answer, or the relevant documents are not currently valid evidence." },
  "Not Evidenced": { tone: "neutral", icon: <ShieldQuestion size={18} />, title: "Not evidenced",
    text: "No approved, current passage answers this question. NEXUS does not answer from general knowledge." },
};

interface HistoryEntry { at: string; response: QuestionResponse }

function loadHistory(): HistoryEntry[] {
  try { return JSON.parse(sessionStorage.getItem(HISTORY_KEY) ?? "[]") as HistoryEntry[]; } catch { return []; }
}

export function AskPage() {
  const [params] = useSearchParams();
  // ?q= prefills the question (e.g. from a document in the library); it is never sent until the user asks.
  const [question, setQuestion] = useState(() => params.get("q") ?? "");
  const [asOf, setAsOf] = useState("");
  const [history, setHistory] = useState<HistoryEntry[]>(loadHistory);
  const [shown, setShown] = useState<QuestionResponse | null>(() => loadHistory()[0]?.response ?? null);
  useEffect(() => { sessionStorage.setItem(HISTORY_KEY, JSON.stringify(history)); }, [history]);

  const ask = useMutation({
    mutationFn: (body: { question: string; as_of?: string }) => knowledgeApi.ask(body),
    onSuccess: (res) => {
      setShown(res);
      setHistory((h) => [{ at: new Date().toISOString(), response: res }, ...h].slice(0, HISTORY_LIMIT));
    },
  });
  const trimmed = question.trim();
  const tooShort = trimmed.length < MIN;
  const submit = (q = trimmed) => {
    if (q.length < MIN || q.length > MAX || ask.isPending) return;
    ask.mutate({ question: q, ...(asOf ? { as_of: asOf } : {}) });
  };
  const onSubmit = (e: FormEvent) => { e.preventDefault(); submit(); };
  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); submit(); } };
  const pick = (q: string) => { setQuestion(q); submit(q); };

  return (
    <>
      <PageHeader eyebrow="Knowledge" title="Ask Documents"
                  description="Ask questions about supplier contracts, disruption procedures and supplier policies. Answers come only from approved documents, with citations you can open." />
      <div className={s.layout}>
        <div className={s.main}>
          <Panel>
            <form onSubmit={onSubmit} className={s.form}>
              <label htmlFor="ask-question" className={s.label}>Your question</label>
              <div className={s.inputWrap}>
                <Search size={16} className={s.inputIcon} aria-hidden="true" />
                <textarea id="ask-question" className={s.input} rows={3} maxLength={MAX} value={question}
                          placeholder="e.g. When is expedited air freight allowed?"
                          onChange={(e) => setQuestion(e.target.value)} onKeyDown={onKey} />
              </div>
              <div className={s.formBar}>
                <label className={s.asOf}>
                  <span>Documents valid on</span>
                  <input type="date" value={asOf} onChange={(e) => setAsOf(e.target.value)} aria-label="Documents valid on" />
                  {!asOf && <span className={s.hint}>today</span>}
                </label>
                <span className={s.count}>{trimmed.length}/{MAX}</span>
                <Button type="submit" variant="primary" icon={<FileSearch size={15} />} loading={ask.isPending} disabled={tooShort}>
                  Ask documents</Button>
              </div>
              <p className={s.hint}>Ctrl + Enter to ask. Questions are answered read-only: nothing is stored on the backend.</p>
            </form>
          </Panel>

          {ask.isPending && <Pending question={ask.variables?.question ?? trimmed} />}
          {ask.isError && !ask.isPending && <AskError error={ask.error} onRetry={() => ask.variables && ask.mutate(ask.variables)} />}
          {!ask.isPending && !ask.isError && shown && <Answer res={shown} />}
          {!ask.isPending && !ask.isError && !shown && (
            <Panel>
              <div className={s.intro}>
                <CircleHelp size={22} aria-hidden="true" />
                <div>
                  <div className={s.introTitle}>Grounded answers, or an honest “not evidenced”</div>
                  <p>NEXUS searches the approved knowledge index, answers only with statements it can cite, and tells you when the
                    documents do not cover your question. Try one of the suggested questions.</p>
                </div>
              </div>
            </Panel>
          )}
        </div>

        <aside className={s.aside}>
          <Panel title="Suggested questions" description="Topics covered by the approved knowledge pack">
            <ul className={s.suggestions}>
              {SUGGESTIONS.map((sg) => (
                <li key={sg.question}>
                  <button type="button" className={s.suggestion} onClick={() => pick(sg.question)} disabled={ask.isPending}>
                    <span className={s.topic}>{sg.topic}</span>
                    <span>{sg.question}</span>
                  </button>
                </li>
              ))}
            </ul>
          </Panel>
          {history.length > 0 && (
            <Panel title="Recent questions" description="This browser session only" flush>
              <ul className={s.history}>
                {history.map((h) => (
                  <li key={h.at}>
                    <button type="button" className={cx(s.historyItem, shown === h.response && s.historyOn)}
                            onClick={() => { setShown(h.response); ask.reset(); }}>
                      <History size={13} aria-hidden="true" />
                      <span className={s.historyQ}>{h.response.question}</span>
                      <Badge tone={STATUS_META[h.response.status].tone}>{STATUS_META[h.response.status].title}</Badge>
                      <span className={s.historyAt}>{formatRelative(h.at)}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </Panel>
          )}
        </aside>
      </div>
    </>
  );
}

function Pending({ question }: { question: string }) {
  return (
    <Panel>
      <div className={s.pending} role="status">
        <Clock size={16} aria-hidden="true" />
        <div>
          <div className={s.strong}>Searching approved documents…</div>
          <div className={s.hint}>“{question}” · retrieving passages, then checking that every statement cites one. This can take a few seconds.</div>
        </div>
      </div>
      <div className={s.pendingBody}><Skeleton height={18} width="70%" /><Skeleton height={14} /><Skeleton height={14} width="85%" /></div>
    </Panel>
  );
}

function AskError({ error, onRetry }: { error: unknown; onRetry: () => void }) {
  const e = error instanceof ApiError ? error : null;
  if (e?.status === 429) {
    return <Panel><Callout tone="warning" title="The language model is busy">
      The model's rate limit was reached.{e.retryAfterS ? ` Try again in about ${e.retryAfterS} seconds.` : " Try again shortly."}
      <div className={s.retry}><Button size="sm" onClick={onRetry}>Try again</Button></div></Callout></Panel>;
  }
  if (e?.status === 502) {
    return <Panel><Callout tone="danger" title="No validated answer">
      The model did not produce an answer in which every statement cites an approved passage, so nothing is shown. {e.message}
      <div className={s.retry}><Button size="sm" onClick={onRetry}>Try again</Button></div></Callout></Panel>;
  }
  return <Panel><ErrorState error={error} title={e?.status === 503 ? "Document Q&A is unavailable" : "The question could not be answered"} onRetry={onRetry} /></Panel>;
}

export function Answer({ res }: { res: QuestionResponse }) {
  const meta = STATUS_META[res.status];
  const { open } = useEvidence();
  const number = new Map(res.citations.map((c, i) => [c.chunk_id, i + 1]));
  return (
    <div className={s.answer}>
      <Panel>
        <div className={s.answerHead}>
          <span className={cx(s.statusIcon, s[`status-${meta.tone}`])} aria-hidden="true">{meta.icon}</span>
          <div className={s.answerTitles}>
            <div className={s.question}>{res.question}</div>
            <div className={s.statusLine}><Badge tone={meta.tone} dot>{meta.title}</Badge><span className={s.hint}>{meta.text}</span></div>
          </div>
        </div>
        {res.reason && res.status !== "Evidenced" && <p className={s.reason}>Backend assessment: {res.reason}.</p>}
        {res.statements.length > 0 && (
          <ol className={s.statements} aria-label="Answer statements">
            {res.statements.map((st, i) => (
              <li key={i}>
                <p>{st.text}</p>
                <span className={s.chips}>
                  {st.citations.map((c) => (
                    <CitationChip key={c} chunkId={c} tone="ok"
                                  info={{ asOf: res.as_of, score: res.citations.find((x) => x.chunk_id === c)?.score, usedFor: `Answer statement ${i + 1}` }} />
                  ))}
                </span>
              </li>
            ))}
          </ol>
        )}
      </Panel>

      {res.citations.length > 0 && (
        <Panel title="Sources" description="Approved passages cited by the answer; open one to read the exact text" flush>
          <ol className={s.sources}>
            {res.citations.map((c) => (
              <li key={c.chunk_id}>
                <button type="button" className={s.source} onClick={() => open(c.chunk_id, { asOf: res.as_of, score: c.score, usedFor: "Document Q&A answer" })}>
                  <span className={s.sourceNo}>{number.get(c.chunk_id)}</span>
                  <FileText size={16} className={s.sourceIcon} aria-hidden="true" />
                  <span className={s.sourceMain}>
                    <span className={s.strong}>{c.doc_name}</span>
                    <span className={s.hint}>{c.doc_id} · version {c.version} · {DOC_TYPE_LABELS[c.doc_type] ?? c.doc_type} · section {c.section_id.replace(/^s/, "")} · page {c.page}</span>
                  </span>
                  <span className={s.score} title="Retrieval similarity score">score {c.score.toFixed(3)}</span>
                  <span className={s.sourceRef}>{citationLabel(c.chunk_id)}</span>
                </button>
              </li>
            ))}
          </ol>
        </Panel>
      )}

      {res.excluded_sources.length > 0 && (
        <Panel title="Relevant but not usable" description="Matching documents the backend excluded because they are not currently valid evidence">
          <ul className={s.excluded}>
            {res.excluded_sources.map((x) => (
              <li key={`${x.doc_id}:${x.version}`}>
                <span className={s.strong}>{x.doc_name}</span> <span className={s.hint}>{x.doc_id} v{x.version}</span>
                <Badge tone={VALIDITY_META[x.status]?.tone ?? "warning"}>{VALIDITY_META[x.status]?.label ?? x.status}</Badge>
              </li>
            ))}
          </ul>
        </Panel>
      )}

      <p className={s.provenance}>
        Documents valid on {formatDate(res.as_of)}
        {res.index_build_id && <> · index <span className={s.mono}>{res.index_build_id}</span></>}
        {res.llm_called ? <> · answered by <span className={s.mono}>{res.model}</span>{typeof res.usage.latency_ms === "number" && ` in ${(res.usage.latency_ms / 1000).toFixed(1)} s`}</>
          : <> · no language model call was needed</>}
      </p>
    </div>
  );
}
