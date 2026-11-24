/** Display helpers. They format backend values; they never compute business results. */

/**
 * Seeded display names look like "Demo Supply-Chain Manager A (synthetic)". The interface shows the clean name
 * ("Supply-Chain Manager A"); the synthetic nature of the environment is disclosed once, in the shell, instead.
 * Presentation only: the stored records are unchanged.
 */
export function personName(name: string): string {
  return name.replace(/\s*\((synthetic|Synthetic)[^)]*\)\s*/g, "").replace(/^\s*Demo\s+/i, "").trim();
}

export function isSynthetic(name: string): boolean {
  return /\(synthetic/i.test(name);
}

export function initials(name: string): string {
  return personName(name).split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]?.toUpperCase() ?? "").join("");
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, { year: "numeric", month: "short", day: "2-digit", hour: "2-digit", minute: "2-digit" });
}

export function formatDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(`${iso.length === 10 ? `${iso}T00:00:00` : iso}`);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString("en-GB", { year: "numeric", month: "short", day: "2-digit" });
}

/** Integer cents from the backend -> USD string. */
export function formatCents(cents: number | null | undefined): string {
  if (cents === null || cents === undefined) return "—";
  return (cents / 100).toLocaleString(undefined, { style: "currency", currency: "USD", maximumFractionDigits: 0 });
}

/** "5 min ago", "3 h ago", "2 d ago"; falls back to the date for older values. */
export function formatRelative(iso: string | null | undefined, now: Date = new Date()): string {
  if (!iso) return "—";
  const t = new Date(iso).getTime();
  if (Number.isNaN(t)) return iso;
  const s = Math.max(0, Math.round((now.getTime() - t) / 1000));
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86_400) return `${Math.floor(s / 3600)} h ago`;
  if (s < 7 * 86_400) return `${Math.floor(s / 86_400)} d ago`;
  return formatDate(iso);
}

export function humanize(value: string | null | undefined): string {
  if (!value) return "—";
  return value.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());
}

/**
 * The backend's weighted risk score (1 low to 5 high), shown exactly as stored: the backend rounds it to 4
 * decimals (scenario_calculator) and quotes the same value in the comparison rationale, so the UI must not round
 * it further. Only trailing zeros are dropped (1.5, 1.625, 1.6875).
 */
export function formatRisk(score: number | string | null | undefined): string {
  if (score === null || score === undefined || score === "") return "—";
  const n = Number(score);
  return Number.isFinite(n) ? n.toLocaleString("en-US", { maximumFractionDigits: 4, useGrouping: false }) : String(score);
}
