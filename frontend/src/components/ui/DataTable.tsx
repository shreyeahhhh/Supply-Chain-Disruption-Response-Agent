import { useMemo, useState, type KeyboardEvent, type ReactNode } from "react";
import { ArrowDown, ArrowUp, ArrowUpDown, ChevronLeft, ChevronRight } from "lucide-react";
import { cx } from "@/lib/cx";
import s from "./table.module.css";

export interface Column<T> {
  key: string;
  header: string;
  render: (row: T) => ReactNode;
  /** Value used for sorting; omit to make the column unsortable. */
  sortValue?: (row: T) => string | number | null | undefined;
  width?: string;
  align?: "left" | "right";
  /** Hide on narrow screens. */
  secondary?: boolean;
}

export function DataTable<T>({ columns, rows, rowKey, onRowClick, rowLabel, pageSize = 10, empty,
  initialSort, caption }: {
  columns: Column<T>[];
  rows: T[];
  rowKey: (row: T) => string;
  onRowClick?: (row: T) => void;
  rowLabel?: (row: T) => string;
  pageSize?: number;
  empty?: ReactNode;
  initialSort?: { key: string; dir: "asc" | "desc" } | null;
  caption?: string;
}) {
  const [sort, setSort] = useState(initialSort ?? null);
  const [page, setPage] = useState(0);
  const sorted = useMemo(() => {
    if (!sort) return rows;
    const col = columns.find((c) => c.key === sort.key);
    if (!col?.sortValue) return rows;
    const factor = sort.dir === "asc" ? 1 : -1;
    return [...rows].sort((a, b) => {
      const va = col.sortValue!(a);
      const vb = col.sortValue!(b);
      if (va === vb) return 0;
      if (va === null || va === undefined) return 1;
      if (vb === null || vb === undefined) return -1;
      return (va < vb ? -1 : 1) * factor;
    });
  }, [rows, columns, sort]);
  const pages = Math.max(1, Math.ceil(sorted.length / pageSize));
  const current = Math.min(page, pages - 1);
  const visible = sorted.slice(current * pageSize, current * pageSize + pageSize);

  const toggleSort = (key: string) => {
    setPage(0);
    setSort((prev) => (prev?.key === key ? { key, dir: prev.dir === "asc" ? "desc" : "asc" } : { key, dir: "asc" }));
  };
  const onRowKey = (e: KeyboardEvent, row: T) => {
    if (onRowClick && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); onRowClick(row); }
  };

  if (rows.length === 0) return <>{empty}</>;
  return (
    <div className={s.wrap}>
      <div className={s.scroll}>
        <table className={s.table}>
          {caption && <caption className="nx-visually-hidden">{caption}</caption>}
          <thead>
            <tr>
              {columns.map((c) => {
                const active = sort?.key === c.key;
                const Icon = !active ? ArrowUpDown : sort!.dir === "asc" ? ArrowUp : ArrowDown;
                return (
                  <th key={c.key} style={{ width: c.width }} className={cx(c.align === "right" && s.right, c.secondary && s.secondary)}
                      aria-sort={active ? (sort!.dir === "asc" ? "ascending" : "descending") : undefined}>
                    {c.sortValue ? (
                      <button type="button" className={cx(s.sortButton, active && s.sortActive)} onClick={() => toggleSort(c.key)}>
                        {c.header}<Icon size={12} aria-hidden="true" />
                      </button>
                    ) : c.header}
                  </th>
                );
              })}
            </tr>
          </thead>
          <tbody>
            {visible.map((row) => (
              <tr key={rowKey(row)} className={onRowClick ? s.clickable : undefined}
                  onClick={onRowClick ? () => onRowClick(row) : undefined}
                  onKeyDown={(e) => onRowKey(e, row)} tabIndex={onRowClick ? 0 : undefined}
                  aria-label={onRowClick && rowLabel ? rowLabel(row) : undefined}>
                {columns.map((c) => (
                  <td key={c.key} className={cx(c.align === "right" && s.right, c.secondary && s.secondary)}>{c.render(row)}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {pages > 1 && (
        <div className={s.pager}>
          <span className={s.pagerInfo}>
            {current * pageSize + 1}–{Math.min(sorted.length, (current + 1) * pageSize)} of {sorted.length}
          </span>
          <button type="button" className={s.pagerButton} onClick={() => setPage(current - 1)} disabled={current === 0}
                  aria-label="Previous page"><ChevronLeft size={14} /></button>
          <button type="button" className={s.pagerButton} onClick={() => setPage(current + 1)}
                  disabled={current >= pages - 1} aria-label="Next page"><ChevronRight size={14} /></button>
        </div>
      )}
    </div>
  );
}
