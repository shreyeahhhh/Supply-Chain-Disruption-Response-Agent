import type { RunDetail } from "@/api/types";
import { Badge, Callout, EmptyState, KeyValue, Panel } from "@/components/ui";
import { formatCents, formatDate, humanize } from "@/lib/format";
import { severityMeta } from "@/lib/status";
import { shortName } from "./labels";
import s from "./workspace.module.css";

const ALLOWLIST_TONE = { approved: "success", not_approved: "danger", suspended: "warning" } as const;

export function OverviewTab({ detail: d }: { detail: RunDetail }) {
  const c = d.case ?? {};
  const ctx = d.supplier_context;
  const item = ctx?.inventory_item;
  return (
    <div className={s.twoCol}>
      <div className={s.stack}>
        <Panel title="Disruption signal" description="As validated by Signal Intake">
          {d.case ? (
            <KeyValue items={[
              ["Case ID", String(c.case_id)],
              ["Disruption type", humanize(String(c.disruption_type ?? ""))],
              ["Severity", severityMeta(String(c.severity))?.label ?? String(c.severity)],
              ["Affected supplier", String(c.affected_supplier_id)],
              ["Remaining capacity", `${Number(c.affected_supplier_remaining_capacity ?? 0).toLocaleString()} units`],
              ["Affected item", String(c.affected_item_id)],
              ["Required demand", `${Number(c.required_demand_units ?? 0).toLocaleString()} units`],
              ["Signal date", formatDate(String(c.signal_date))],
              ["Required by", formatDate(String(c.required_by_date))],
              ["Approved spend limit", formatCents(Number(c.approved_spend_limit_cents))],
              ["Description", c.description ? String(c.description) : null],
              ["Source file", String(c.source_filename ?? "")],
            ]} />
          ) : d.error ? <Callout tone="danger" title="The signal was rejected at intake">{d.error.message} ({d.error.code})</Callout>
            : <EmptyState title="No validated signal" />}
        </Panel>
        {d.data_flags.length > 0 && (
          <Panel title="Data flags" description="Raised by the Supplier Context node">
            <ul className={s.flagList}>
              {d.data_flags.map((f, i) => (
                <li key={i}><Badge tone={f.severity === "blocking" ? "danger" : "warning"}>{String(f.severity)}</Badge>
                  <span><strong>{humanize(String(f.code))}</strong> · {String(f.detail)}</span></li>
              ))}
            </ul>
          </Panel>
        )}
        {item && (
          <Panel title="Inventory context">
            <KeyValue items={[
              ["Item", `${item.item_id} · ${shortName(item.description)}`],
              ["Stock on hand", `${item.stock_on_hand.toLocaleString()} units`],
              ["Reorder level", `${item.reorder_level.toLocaleString()} units (protected)`],
              ["Available on hand", `${(ctx?.available_on_hand ?? 0).toLocaleString()} units`],
            ]} />
          </Panel>
        )}
      </div>
      <div className={s.stack}>
        <Panel title="Supplier context" description="Master data used by validation; the affected supplier's capacity comes from the signal" flush>
          {ctx ? (
            <div className={s.tableScroll}>
              <table className={s.simpleTable}>
                <thead><tr><th>Supplier</th><th>Allowlist</th><th className={s.num}>Case capacity</th><th className={s.num}>Lead time</th><th className={s.num}>Unit price</th><th className={s.num}>Risk</th></tr></thead>
                <tbody>
                  {Object.values(ctx.suppliers).map((sp) => (
                    <tr key={sp.supplier_id}>
                      <td><div className={s.cell}><span className={s.strong}>{shortName(sp.name)}</span><span className={s.sub}>
                        {sp.supplier_id}{sp.supplier_id === ctx.affected_supplier_id ? " · affected" : ""}</span></div></td>
                      <td><Badge tone={ALLOWLIST_TONE[sp.allowlist_status]}>{humanize(sp.allowlist_status)}</Badge></td>
                      <td className={s.num}>{sp.case_capacity.toLocaleString()}</td>
                      <td className={s.num}>{sp.lead_time_days} d</td>
                      <td className={s.num}>{formatCents(sp.unit_price_cents)}</td>
                      <td className={s.num}>{sp.risk_rating}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : <EmptyState title="Supplier context not available">The run ended before the Supplier Context node.</EmptyState>}
        </Panel>
        {ctx && (
          <Panel title="Logistics options" flush>
            <div className={s.tableScroll}>
              <table className={s.simpleTable}>
                <thead><tr><th>Option</th><th>Mode</th><th className={s.num}>Transit</th><th className={s.num}>Cost per leg</th><th className={s.num}>Risk</th></tr></thead>
                <tbody>
                  {Object.values(ctx.logistics_options).map((o) => (
                    <tr key={o.option_id}>
                      <td><div className={s.cell}><span className={s.strong}>{o.option_id}</span><span className={s.sub}>{shortName(o.route)}</span></div></td>
                      <td>{humanize(o.mode)}</td>
                      <td className={s.num}>{o.transit_days} d</td>
                      <td className={s.num}>{formatCents(o.cost_cents)}</td>
                      <td className={s.num}>{o.risk_rating}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Panel>
        )}
      </div>
    </div>
  );
}
