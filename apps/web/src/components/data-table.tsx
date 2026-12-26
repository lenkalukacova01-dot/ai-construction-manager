import { Children, cloneElement, isValidElement, type ComponentProps, type CSSProperties, type ReactNode } from "react";
import { RowToggle } from "./row-toggle";
import { cx } from "./ui";

const MARK = /^([!+]?)(>?)(.*)$/;
/** Vlastnosti <table>, ktorej riadky sú na telefóne karty (globals.css, .cards). Bunka má pred sebou názov stĺpca.
 *  Zbalená karta ukáže nadpis a stĺpce označené „!“ (bez popisku) alebo „+“ (s malým popiskom), ostatné sa rozbalia ťuknutím. */
export function cardTable(className: string, ...head: string[]) {
  const marks = head.map((h) => MARK.exec(h)!);
  const title = className.includes("t3") ? 2 : className.includes("t2") ? 1 : 0;
  const keys = marks.flatMap((m, i) => (m[1] ? [`k${i + 1}`, ...(m[1] === "+" ? [`l${i + 1}`] : [])] : []));
  const end = marks.findLastIndex((m) => m[1] === "!" && m[3]) + 1;   // posledný údaj je pri pravom okraji
  const fold = keys.length > 0 && marks.some((m, i) => !m[1] && i !== title);
  return {
    className: cx("cards", fold && ["fold", ...keys, `e${end}`].join(" "), className),
    style: Object.fromEntries(marks.map((m, i) => [`--h${i + 1}`, m[3] ? JSON.stringify(m[3]) : "none"])) as CSSProperties,
  };
}

/** <tbody>, ktorý každému riadku pridá tlačidlo na rozbalenie karty. Súčtové riadky (.total) ho nemajú. */
export function Rows({ children, className }: { children: ReactNode; className?: string }) {
  return (
    <tbody className={className}>
      {Children.map(children, (row) => isValidElement<ComponentProps<"tr">>(row) && row.type === "tr" && !row.props.className?.includes("total")
        ? cloneElement(row, undefined, ...Children.toArray(row.props.children), <RowToggle key="toggle" />) : row)}
    </tbody>
  );
}

/** Tabuľka, na telefóne karty (do troch stĺpcov ostáva tabuľkou). Hlavička s „>“ na začiatku je zarovnaná doprava, „!“ a „+“ pozri cardTable.
 *  `title` je poradie stĺpca, ktorý je na karte nadpisom. */
export function Table({ head, children, min = 640, title = 0 }: { head: string[]; children: ReactNode; min?: number; title?: 0 | 1 | 2 }) {
  const card = head.length > 3 ? cardTable(title > 0 ? `t${title + 1}` : "", ...head) : null;
  return (
    <div className="relative overflow-x-auto">
      <table className={cx("w-full text-sm max-sm:!min-w-0", card?.className)} style={{ minWidth: min, ...card?.style }}>
        <thead><tr className="text-left text-xs uppercase text-slate-500">
          {head.map((h, i) => { const [, , right, label] = MARK.exec(h)!; return <th key={i} className={cx("py-2 pr-3", right && "text-right")}>{label}</th>; })}
        </tr></thead>
        {card ? <Rows className="divide-y divide-slate-100">{children}</Rows> : <tbody className="divide-y divide-slate-100">{children}</tbody>}
      </table>
    </div>
  );
}
export function Td({ r, className, ...p }: ComponentProps<"td"> & { r?: boolean }) {
  return <td {...p} className={cx("py-2 pr-3 align-top", r && "text-right tabular-nums whitespace-nowrap", className)} />;
}

/** Ukazovateľ na dashboarde. */
export function Stat({ label, value, note, tone }: { label: string; value: ReactNode; note?: ReactNode; tone?: "warn" | "crit" | "ok" }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-surface p-4 shadow-sm">
      <p className="text-xs font-medium text-slate-500">{label}</p>
      <p className={cx("mt-1 text-base font-bold tabular-nums sm:text-xl", tone === "warn" ? "text-warn-600" : tone === "crit" ? "text-crit-600" : tone === "ok" ? "text-ok-600" : "text-slate-900")}>{value}</p>
      {note && <p className="mt-0.5 text-xs text-slate-500">{note}</p>}
    </div>
  );
}
export function Dl({ items, one }: { items: [string, ReactNode][]; one?: boolean }) {
  return (
    <dl className={cx("grid grid-cols-1 gap-x-6 gap-y-2 text-sm", !one && "sm:grid-cols-2")}>
      {items.map(([k, v]) => (
        <div key={k} className="flex justify-between gap-3 border-b border-slate-100 py-1.5">
          <dt className="text-slate-500">{k}</dt><dd className="text-right font-medium text-slate-800">{v ?? "—"}</dd>
        </div>
      ))}
    </dl>
  );
}
