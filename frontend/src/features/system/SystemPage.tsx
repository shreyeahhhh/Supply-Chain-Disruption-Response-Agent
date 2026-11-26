/**
 * System Health (administrators only): a concise readiness overview from GET /ready, with the engineering detail
 * (component internals and non-secret configuration) in a collapsible "Technical details" section. The backend
 * never returns the API key; this page shows only what /ready reports.
 */
import { useQuery } from "@tanstack/react-query";
import {
  BrainCircuit, CheckCircle2, ChevronRight, CircleAlert, CircleDashed, Database, History, KeyRound, Network,
  RefreshCw, XCircle, type LucideIcon,
} from "lucide-react";
import { systemApi } from "@/api/endpoints";
import type { ReadyComponent } from "@/api/types";
import { PageHeader } from "@/components/layout/PageHeader";
import { Badge, Button, ErrorState, KeyValue, Panel, Skeleton, type Tone } from "@/components/ui";
import { cx } from "@/lib/cx";
import { formatDateTime, humanize } from "@/lib/format";
import s from "./system.module.css";

interface ServiceDef {
  key: string;
  name: string;
  icon: LucideIcon;
  required: boolean;
  summary: (c: ReadyComponent) => string;
}

const SERVICES: ServiceDef[] = [
  { key: "database", name: "Database", icon: Database, required: true,
    summary: (c) => (c.status === "ok" ? `Reachable · schema version ${String(c.schema_version ?? "?")}` : "Not reachable or schema out of date") },
  { key: "checkpointer", name: "Workflow checkpoints", icon: History, required: true,
    summary: (c) => (c.status === "ok" ? "Paused workflows can resume after a restart" : "Checkpoint store unavailable") },
  { key: "groq_api_key", name: "LLM provider", icon: KeyRound, required: true,
    summary: (c) => (c.status === "ok" ? `Credential configured · ${String(c.model ?? "")}` : "Credential not configured: scenarios cannot be generated") },
  { key: "embedding_model", name: "Embedding model", icon: BrainCircuit, required: false,
    summary: (c) => `${String(c.model ?? "").split("/").pop()} · loads on first use` },
  { key: "vector_index", name: "Vector index", icon: Network, required: false,
    summary: (c) => (c.status === "ok" ? `Active build ${String(c.index_build_id ?? "")}` : String(c.detail ?? "No usable index: run ingestion")) },
];

function statusView(status: string): { tone: Tone; Icon: LucideIcon; label: string } {
  if (status === "ok") return { tone: "success", Icon: CheckCircle2, label: "Ready" };
  if (status === "configured") return { tone: "info", Icon: CircleDashed, label: "Configured" };
  if (status === "missing") return { tone: "warning", Icon: CircleAlert, label: "Missing" };
  return { tone: "danger", Icon: XCircle, label: humanize(status) };
}

const CONFIG_GROUPS: Array<{ title: string; match: (key: string) => boolean }> = [
  { title: "Language model", match: (k) => k.startsWith("groq_") || k === "llm_provider" },
  { title: "Retrieval and embeddings", match: (k) => k.startsWith("embedding_") || k.startsWith("chunk_") || k === "top_k" || k.startsWith("retrieval_") },
  { title: "Workflow limits", match: (k) => k.startsWith("max_scenario") || k.startsWith("max_manual") },
  { title: "Platform", match: () => true },
];

function display(v: unknown): string {
  return typeof v === "object" && v !== null ? JSON.stringify(v) : String(v);
}

export function SystemPage() {
  const ready = useQuery({ queryKey: ["ready"], queryFn: ({ signal }) => systemApi.ready(signal) });
  const data = ready.data;
  const used = new Set<string>();
  const groups = data ? CONFIG_GROUPS.map((g) => {
    const items = Object.entries(data.config).filter(([k]) => !used.has(k) && g.match(k));
    items.forEach(([k]) => used.add(k));
    return { title: g.title, items };
  }).filter((g) => g.items.length) : [];

  return (
    <>
      <PageHeader eyebrow="Governance" title="System Health"
                  info="Whether each service NEXUS needs is ready: database, workflow checkpoints, language model key, embedding model and document index. Configuration is shown without secrets."
                  actions={<Button size="sm" icon={<RefreshCw size={14} />} onClick={() => void ready.refetch()}
                                   loading={ready.isFetching}>Refresh</Button>} />

      {ready.isError && <Panel><ErrorState error={ready.error} title="Readiness could not be loaded" onRetry={() => void ready.refetch()} /></Panel>}
      {ready.isLoading && <div className={s.tiles}>{[0, 1, 2, 3, 4].map((i) => <Skeleton key={i} height={112} />)}</div>}

      {data && (
        <>
          <div className={cx(s.banner, data.ready ? s.bannerOk : s.bannerWarn)} role="status">
            {data.ready ? <CheckCircle2 size={18} aria-hidden="true" /> : <CircleAlert size={18} aria-hidden="true" />}
            <div>
              <div className={s.bannerTitle}>{data.ready ? "All required services are ready" : "Some required services are not ready"}</div>
              <div className={s.bannerText}>Required: database, workflow checkpoints and LLM provider. Last checked {formatDateTime(new Date(ready.dataUpdatedAt).toISOString())}.</div>
            </div>
          </div>

          <div className={s.tiles}>
            {SERVICES.map((svc) => {
              const c = data.components[svc.key];
              if (!c) return null;
              const v = statusView(c.status);
              return (
                <div key={svc.key} className={s.tile}>
                  <div className={s.tileTop}>
                    <span className={s.tileIcon} aria-hidden="true"><svc.icon size={18} /></span>
                    <Badge tone={v.tone} dot>{v.label}</Badge>
                  </div>
                  <div className={s.tileName}>{svc.name}{svc.required && <span className={s.required}>Required</span>}</div>
                  <div className={s.tileSummary}>{svc.summary(c)}</div>
                </div>
              );
            })}
          </div>

          <details className={s.details}>
            <summary className={s.detailsSummary}>
              <ChevronRight size={16} className={s.chevron} aria-hidden="true" />
              <span>Technical details</span>
              <span className={s.detailsHint}>Component internals and non-secret configuration</span>
            </summary>
            <div className={s.detailsBody}>
              <Panel title="Components" flush>
                <ul className={s.components}>
                  {Object.entries(data.components).map(([name, component]) => (
                    <li key={name} className={s.component}>
                      <div className={s.componentName}>{SERVICES.find((x) => x.key === name)?.name ?? humanize(name)}</div>
                      <KeyValue items={Object.entries(component).map(([k, v]) => [humanize(k), <span className="nx-mono">{display(v)}</span>])} />
                    </li>
                  ))}
                </ul>
              </Panel>
              <Panel title="Configuration" info="The API key is never returned by the backend.">
                <div className={s.configGroups}>
                  {groups.map((g) => (
                    <section key={g.title}>
                      <h3 className={s.configTitle}>{g.title}</h3>
                      <KeyValue items={g.items.map(([k, v]) => [humanize(k), <span className="nx-mono">{display(v)}</span>])} />
                    </section>
                  ))}
                </div>
              </Panel>
            </div>
          </details>
        </>
      )}
    </>
  );
}
