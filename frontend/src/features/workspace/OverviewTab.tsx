/**
 * Summary tab: the disruption as validated by the backend, the stock position and the data the checks used.
 * Values are the backend's (validated case input and the Supplier Context output); the reference tables are kept
 * but collapsed, because most readers only need the situation.
 */
import type { RunDetail } from "@/api/types";
import { Badge, Callout, Disclosure, EmptyState, KeyValue, Panel, TechnicalDetails } from "@/components/ui";
import { formatCents, formatDate, humanize } from "@/lib/format";
import { severityMeta } from "@/lib/status";
import { TERMS } from "@/lib/vocabulary";
import { shortName } from "./labels";
import s from "./workspace.module.css";

const SUPPLIER_STATUS = {
  approved: { label: TERMS.approvedSupplier, tone: "success" },
  not_approved: { label: TERMS.notApprovedSupplier, tone: "danger" },
  suspended: { label: "Suspended", tone: "warning" },
} as const;

export function OverviewTab({ detail: d }: { detail: RunDetail }) {
  const c = d.case ?? {};
  const ctx = d.supplier_context;
  const item = ctx?.inventory_item;
  const affected = ctx ? ctx.suppliers[ctx.affected_supplier_id] : undefined;
  return (
    <div className={s.stack}>
      <div className={s.twoCol}>
        <Panel title="The disruption" description="As reported, after NEXUS checked the report">
          {d.case ? (
            <>
              <KeyValue items={[
                ["What happened", humanize(String(c.disruption_type ?? ""))],
                ["Severity", severityMeta(String(c.severity))?.label ?? String(c.severity)],
                ["Affected supplier", affected ? `${shortName(affected.name)} (${String(c.affected_supplier_id)})` : String(c.affected_supplier_id)],
                ["Units it can still deliver", `${Number(c.affected_supplier_remaining_capacity ?? 0).toLocaleString()} units`],
                ["Affected item", item ? `${shortName(item.description)} (${String(c.affected_item_id)})` : String(c.affected_item_id)],
                ["Quantity needed", `${Number(c.required_demand_units ?? 0).toLocaleString()} units`],
                [TERMS.requiredDate, formatDate(String(c.required_by_date))],
                ["Approved spend limit", formatCents(Number(c.approved_spend_limit_cents))],
                ["Reported on", formatDate(String(c.signal_date))],
                ["Description", c.description ? String(c.description) : null],
              ]} />
              <TechnicalDetails>
                <KeyValue items={[["Case ID", String(c.case_id)], ["Source file", String(c.source_filename ?? "—")], ["Run", <span key="r" className="nx-mono">{d.run_id}</span>]]} />
              </TechnicalDetails>
            </>
          ) : d.error ? <Callout tone="danger" title="The report could not be accepted">{d.error.message}</Callout>
            : <EmptyState title="No checked report yet" />}
        </Panel>
        <div className={s.stack}>
          {item && (
            <Panel title="Stock position" description="On-hand stock that response plans may use">
              <KeyValue items={[
                ["In stock", `${item.stock_on_hand.toLocaleString()} units`],
                ["Protected minimum (reorder level)", `${item.reorder_level.toLocaleString()} units`],
                ["Available to use", `${(ctx?.available_on_hand ?? 0).toLocaleString()} units`],
              ]} />
            </Panel>
          )}
          {d.data_flags.length > 0 && (
            <Panel title="Data quality notes" description="Issues found while gathering supplier data">
              <ul className={s.flagList}>
                {d.data_flags.map((f, i) => (
                  <li key={i}><Badge tone={f.severity === "blocking" ? "danger" : "warning"}>{f.severity === "blocking" ? "Blocking" : "Warning"}</Badge>
                    <span><strong>{humanize(String(f.code))}</strong> · {String(f.detail)}</span></li>
                ))}
              </ul>
            </Panel>
          )}
        </div>
      </div>

      <Panel title="Suppliers and delivery options" description="The reference data NEXUS used to check every response plan">
        {ctx ? (
          <Disclosure summary={`Show ${Object.keys(ctx.suppliers).length} suppliers and ${Object.keys(ctx.logistics_options).length} delivery options`}>
            <div className={s.tableScroll}>
              <table className={s.simpleTable}>
                <caption className={s.reportCaption}>Suppliers</caption>
                <thead><tr><th>Supplier</th><th>Status</th><th className={s.num}>Units available</th><th className={s.num}>{TERMS.leadTime}</th><th className={s.num}>Unit price</th><th className={s.num}>Risk (1–5)</th></tr></thead>
                <tbody>
                  {Object.values(ctx.suppliers).map((sp) => (
                    <tr key={sp.supplier_id}>
                      <td><div className={s.cell}><span className={s.strong}>{shortName(sp.name)}</span><span className={s.sub}>
                        {sp.supplier_id}{sp.supplier_id === ctx.affected_supplier_id ? " · affected by the disruption" : ""}</span></div></td>
                      <td><Badge tone={SUPPLIER_STATUS[sp.allowlist_status].tone}>{SUPPLIER_STATUS[sp.allowlist_status].label}</Badge></td>
                      <td className={s.num}>{sp.case_capacity.toLocaleString()}</td>
                      <td className={s.num}>{sp.lead_time_days} days</td>
                      <td className={s.num}>{formatCents(sp.unit_price_cents)}</td>
                      <td className={s.num}>{sp.risk_rating}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className={s.tableScroll}>
              <table className={s.simpleTable}>
                <caption className={s.reportCaption}>Delivery options</caption>
                <thead><tr><th>Option</th><th>Mode</th><th className={s.num}>Transit time</th><th className={s.num}>Cost per shipment</th><th className={s.num}>Risk (1–5)</th></tr></thead>
                <tbody>
                  {Object.values(ctx.logistics_options).map((o) => (
                    <tr key={o.option_id}>
                      <td><div className={s.cell}><span className={s.strong}>{shortName(o.route)}</span><span className={s.sub}>{o.option_id}</span></div></td>
                      <td>{humanize(o.mode)}</td>
                      <td className={s.num}>{o.transit_days} days</td>
                      <td className={s.num}>{formatCents(o.cost_cents)}</td>
                      <td className={s.num}>{o.risk_rating}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Disclosure>
        ) : <EmptyState title="Supplier data not gathered">The case stopped before NEXUS gathered supplier data.</EmptyState>}
      </Panel>
    </div>
  );
}
