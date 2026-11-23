import { Fragment, type ReactNode } from "react";
import s from "./ui.module.css";

export function KeyValue({ items }: { items: Array<[label: string, value: ReactNode]> }) {
  return (
    <dl className={s.kv}>
      {items.map(([label, value]) => (
        <Fragment key={label}>
          <dt>{label}</dt>
          <dd>{value ?? <span aria-label="not available">—</span>}</dd>
        </Fragment>
      ))}
    </dl>
  );
}
