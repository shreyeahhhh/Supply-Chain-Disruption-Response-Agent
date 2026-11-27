/**
 * System Health (administrators only). Tabs: Health (readiness from GET /ready, engineering detail collapsed),
 * Users, Settings and History (administration in the app; docs/design/admin_and_expert.md). The backend never
 * returns the API key.
 */
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  BrainCircuit, CheckCircle2, ChevronRight, CircleAlert, CircleDashed, Database, History, KeyRound, Network,
  RefreshCw, XCircle, type LucideIcon,
} from "lucide-react";
import { systemApi } from "@/api/endpoints";
import type { ReadyComponent } from "@/api/types";
import { PageHeader } from "@/components/layout/PageHeader";
import { Badge, Button, ErrorState, KeyValue, Panel, Skeleton, Tabs, type TabDef, type Tone } from "@/components/ui";
import { AdminHistoryPanel, SettingsPanel, UsersPanel } from "./AdminPanels";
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

const TABS: TabDef[] = [{ key: "health", label: "Health" }, { key: "users", label: "Users" }, { key: "settings", label: "Settings" },
  { key: "history", label: "History" }];

export function SystemPage() {
  const [tab, setTab] = useState(() => new URLSearchParams(window.location.search).get("tab") ?? "health");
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
                  info="Health: whether each service NEXUS needs is ready. Users and Settings: administration with a recorded reason for every change. History: who changed what, and why. Secrets are never shown."
                  actions={tab === "health" ? <Button size="sm" icon={<RefreshCw size={14} />} onClick={() => void ready.refetch()}
                                   loading={ready.isFetching}>Refresh</Button> : undefined} />
      <div className={s.tabs}><Tabs tabs={TABS} active={tab} onChange={setTab} label="System sections" /></div>
      {tab === "users" && <UsersPanel />}
      {tab === "settings" && <SettingsPanel />}
      {tab === "history" && <AdminHistoryPanel />}
      {tab === "health" && <>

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
      </>}
    </>
  );
}
