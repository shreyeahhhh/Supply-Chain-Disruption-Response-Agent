/**
 * Administration (docs/design/admin_and_expert.md §2): users, approved settings and the change history.
 * Every change asks for a reason and is recorded by the backend; the backend also enforces the rules shown here
 * (not your own role or state, never the last administrator, approved values only).
 */
import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { History, Plus, Save, UserRound } from "lucide-react";
import { ApiError } from "@/api/client";
import { adminApi } from "@/api/endpoints";
import type { AdminSettings, AdminUser, Role } from "@/api/types";
import { useIdentity } from "@/auth/IdentityProvider";
import { ROLE_LABELS } from "@/auth/permissions";
import { Badge, Button, EmptyState, ErrorState, InfoTip, Panel, SelectField, Skeleton, TextField } from "@/components/ui";
import { ReasonDialog } from "@/components/ui/ReasonDialog";
import { cx } from "@/lib/cx";
import { formatDateTime, humanize, personName } from "@/lib/format";
import s from "./admin.module.css";

const ROLES = Object.keys(ROLE_LABELS) as Role[];

// ---- users ------------------------------------------------------------------------------------------------------------
type Pending = { user: AdminUser | null; change: { role?: Role; active?: boolean }; title: string } | null;

export function UsersPanel() {
  const { user: me } = useIdentity();
  const client = useQueryClient();
  const q = useQuery({ queryKey: ["admin", "users"], queryFn: ({ signal }) => adminApi.users(signal) });
  const [pending, setPending] = useState<Pending>(null);
  const [adding, setAdding] = useState(false);
  const [draft, setDraft] = useState({ user_id: "", display_name: "", role: "business_user" as Role });
  const m = useMutation({
    mutationFn: (reason: string) => pending?.user
      ? adminApi.updateUser(pending.user.user_id, { ...pending.change, reason })
      : adminApi.createUser({ ...draft, reason }),
    onSuccess: () => {
      setPending(null); setAdding(false); setDraft({ user_id: "", display_name: "", role: "business_user" });
      void client.invalidateQueries({ queryKey: ["admin"] }); void client.invalidateQueries({ queryKey: ["identities"] });
    },
  });
  const users = q.data ?? [];
  const counts = useMemo(() => ROLES.map((r) => [r, users.filter((u) => u.role === r && u.active).length] as const), [users]);
  const err = m.error instanceof ApiError ? m.error.message : null;
  const canAdd = /^[A-Za-z0-9_.-]{1,64}$/.test(draft.user_id) && draft.display_name.trim().length > 0;

  return (
    <Panel title="Users" info="Users are never deleted: deactivate them instead, so their recorded decisions keep their name. You cannot change your own role or active state, and the last active administrator cannot be removed."
           actions={<Button size="sm" variant={adding ? "ghost" : "secondary"} icon={<Plus size={14} />} onClick={() => setAdding((a) => !a)}>Add user</Button>} flush>
      <div className={s.roleStrip}>
        {counts.map(([r, n]) => <span key={r} className={s.roleCount}><strong>{n}</strong> {ROLE_LABELS[r]}</span>)}
      </div>
      {adding && (
        <div className={s.addRow}>
          <TextField label="User ID" value={draft.user_id} placeholder="U-BIZ-09" onChange={(e) => setDraft({ ...draft, user_id: e.target.value })} />
          <TextField label="Name" value={draft.display_name} placeholder="Demo Planner" onChange={(e) => setDraft({ ...draft, display_name: e.target.value })} />
          <SelectField label="Role" value={draft.role} onChange={(e) => setDraft({ ...draft, role: e.target.value as Role })}>
            {ROLES.map((r) => <option key={r} value={r}>{ROLE_LABELS[r]}</option>)}
          </SelectField>
          <Button variant="primary" disabled={!canAdd} onClick={() => setPending({ user: null, change: {}, title: `Add ${draft.user_id}?` })}>Add</Button>
        </div>
      )}
      {q.isLoading ? <div className={s.pad}><Skeleton height={160} /></div> : q.isError ? <ErrorState error={q.error} title="Users could not be loaded" onRetry={() => void q.refetch()} /> : (
        <table className={s.table}>
          <thead><tr><th>User</th><th>Role</th><th>Status</th><th aria-label="Actions" /></tr></thead>
          <tbody>
            {users.map((u) => {
              const self = u.user_id === me?.user_id;
              return (
                <tr key={u.user_id} className={cx(!u.active && s.inactive)}>
                  <td><span className={s.who}><span className={s.avatar} aria-hidden="true">{initials(u.display_name)}</span>
                    <span><span className={s.name}>{personName(u.display_name)}{self && <span className={s.you}>you</span>}</span><span className={s.id}>{u.user_id}</span></span></span></td>
                  <td>
                    <select className={s.inlineSelect} value={u.role} disabled={self} aria-label={`Role of ${u.user_id}`}
                            onChange={(e) => setPending({ user: u, change: { role: e.target.value as Role }, title: `Change ${u.user_id} to ${ROLE_LABELS[e.target.value as Role]}?` })}>
                      {ROLES.map((r) => <option key={r} value={r}>{ROLE_LABELS[r]}</option>)}
                    </select>
                  </td>
                  <td><Badge tone={u.active ? "success" : "neutral"} dot>{u.active ? "Active" : "Inactive"}</Badge></td>
                  <td className={s.right}>
                    {!self && <Button size="sm" variant={u.active ? "dangerOutline" : "secondary"}
                                      onClick={() => setPending({ user: u, change: { active: !u.active }, title: `${u.active ? "Deactivate" : "Reactivate"} ${u.user_id}?` })}>
                      {u.active ? "Deactivate" : "Reactivate"}</Button>}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
      <ReasonDialog open={pending !== null} title={pending?.title ?? ""} busy={m.isPending} error={err}
                    confirmLabel={pending?.user ? "Save change" : "Add user"}
                    confirmVariant={pending?.change.active === false ? "danger" : "primary"}
                    onCancel={() => { setPending(null); m.reset(); }} onConfirm={(reason) => m.mutate(reason)}>
        {pending?.change.active === false && <p className={s.note}>They can no longer sign in. Their recorded decisions are kept.</p>}
        {pending?.change.role && <p className={s.note}>Takes effect on their next request.</p>}
      </ReasonDialog>
    </Panel>
  );
}

function initials(name: string): string {
  const w = name.replace(/\(synthetic\)/i, "").replace(/[^A-Za-z0-9 ]/g, " ").split(/\s+/).filter(Boolean);
  return ((w[0]?.[0] ?? "") + (w.length > 1 ? w[w.length - 1]![0] : "")).toUpperCase() || "?";
}

// ---- settings ---------------------------------------------------------------------------------------------------------
export function SettingsPanel() {
  const client = useQueryClient();
  const q = useQuery({ queryKey: ["admin", "settings"], queryFn: ({ signal }) => adminApi.settings(signal) });
  const [edits, setEdits] = useState<Record<string, string | number>>({});
  const [confirming, setConfirming] = useState(false);
  const m = useMutation({
    mutationFn: (reason: string) => adminApi.changeSettings({ values: edits, reason }),
    onSuccess: () => { setEdits({}); setConfirming(false); void client.invalidateQueries({ queryKey: ["admin"] }); void client.invalidateQueries({ queryKey: ["ready"] }); },
  });
  const data = q.data;
  const changed = data ? Object.keys(edits).filter((k) => edits[k] !== data.values[k]) : [];
  if (q.isLoading) return <Panel title="Settings"><Skeleton height={200} /></Panel>;
  if (q.isError || !data) return <Panel title="Settings"><ErrorState error={q.error} title="Settings could not be loaded" onRetry={() => void q.refetch()} /></Panel>;
  return (
    <Panel title="Settings" info="Approved model and workflow settings. A change creates a new version: new cases use it, and later model calls use the new model settings. Cases already running keep the limits they started with. The API key and anything that changes the evidence (embedding, chunking, retrieval threshold, ranking weights) are not editable here."
           description={data.version ? `Version ${data.version} · ${formatDateTime(String(data.changed_at))}` : "Defaults from the environment"}>
      <div className={s.settings}>
        {Object.entries(data.spec).map(([key, spec]) => (
          <SettingRow key={key} name={key} spec={spec} value={edits[key] ?? data.values[key]!} changed={changed.includes(key)}
                      onChange={(v) => setEdits((e) => ({ ...e, [key]: v }))} />
        ))}
        <div className={s.settingRow}>
          <span className={s.settingLabel}>API key<InfoTip label="API key">Kept in the backend's environment file. It is never shown, returned or editable in the app.</InfoTip></span>
          <Badge tone={data.api_key_configured ? "success" : "warning"} dot>{data.api_key_configured ? "Configured" : "Not configured"}</Badge>
        </div>
      </div>
      <div className={s.settingsFoot}>
        {changed.length > 0 && <Button variant="ghost" onClick={() => setEdits({})}>Discard</Button>}
        <Button variant="primary" icon={<Save size={14} />} disabled={changed.length === 0} onClick={() => setConfirming(true)}>
          Save {changed.length > 0 ? `${changed.length} change${changed.length > 1 ? "s" : ""}` : "changes"}</Button>
      </div>
      <ReasonDialog open={confirming} title="Save settings?" confirmLabel="Save new version" busy={m.isPending}
                    error={m.error instanceof ApiError ? m.error.message : null}
                    onCancel={() => { setConfirming(false); m.reset(); }} onConfirm={(reason) => m.mutate(reason)}>
        <ul className={s.changeList}>
          {changed.map((k) => <li key={k}><strong>{data.spec[k]!.label}</strong>: {String(data.values[k])} → {String(edits[k])}</li>)}
        </ul>
      </ReasonDialog>
    </Panel>
  );
}

function SettingRow({ name, spec, value, changed, onChange }: { name: string; spec: AdminSettings["spec"][string]; value: string | number; changed: boolean; onChange: (v: string | number) => void }) {
  return (
    <label className={cx(s.settingRow, changed && s.settingChanged)}>
      <span className={s.settingLabel}>{spec.label}{spec.kind !== "choice" && <span className={s.range}>{spec.min}–{spec.max}</span>}</span>
      {spec.kind === "choice" ? (
        <select className={s.inlineSelect} value={String(value)} onChange={(e) => onChange(e.target.value)} aria-label={spec.label}>
          {spec.choices!.map((c) => <option key={c} value={c}>{c}</option>)}
        </select>
      ) : (
        <input className={s.number} type="number" min={spec.min} max={spec.max} step={spec.kind === "int" ? 1 : 5} value={value}
               aria-label={spec.label} data-name={name} onChange={(e) => onChange(Number(e.target.value))} />
      )}
    </label>
  );
}

// ---- history ----------------------------------------------------------------------------------------------------------
export function AdminHistoryPanel() {
  const q = useQuery({ queryKey: ["admin", "events"], queryFn: ({ signal }) => adminApi.events(signal) });
  const events = q.data ?? [];
  return (
    <Panel title="Administration history" info="Every user and settings change, with who made it, when, the values before and after, and the reason. Append-only." flush>
      {q.isLoading ? <div className={s.pad}><Skeleton height={120} /></div> : events.length === 0 ? <EmptyState icon={<History size={20} />} title="No administration changes yet" /> : (
        <ol className={s.events}>
          {events.map((e) => (
            <li key={e.event_seq}>
              <span className={s.eventIcon} aria-hidden="true">{e.action === "settings_changed" ? <Save size={14} /> : <UserRound size={14} />}</span>
              <div className={s.eventBody}>
                <div className={s.eventTop}><span className={s.name}>{humanize(e.action)} · {e.target}</span><time className={s.time}>{formatDateTime(e.created_at)}</time></div>
                <div className={s.diff}>{Object.keys(e.after).filter((k) => !e.before || JSON.stringify(e.before[k]) !== JSON.stringify(e.after[k])).map((k) => (
                  <span key={k} className={s.diffItem}>{humanize(k)}: {e.before ? `${String(e.before[k])} → ` : ""}{String(e.after[k])}</span>
                ))}</div>
                <p className={s.reason}>{e.reason}</p>
                <span className={s.id}>by {e.actor_id}</span>
              </div>
            </li>
          ))}
        </ol>
      )}
    </Panel>
  );
}
