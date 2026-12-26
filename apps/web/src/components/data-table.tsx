import type { ComponentProps, CSSProperties, ReactNode } from "react";
import { cx } from "./ui";

/** Popisky stĺpcov pre triedu .cards (globals.css): na telefóne je každý riadok karta a bunka má pred sebou názov stĺpca. */
export function cardLabels(...head: string[]) {
  return Object.fromEntries(head.map((h, i) => [`--h${i + 1}`, h ? JSON.stringify(h) : "none"])) as CSSProperties;
}

/** Tabuľka, na telefóne karty (do troch stĺpcov ostáva tabuľkou). Hlavička s „>“ na začiatku je zarovnaná doprava.
 *  `title` je poradie stĺpca, ktorý je na karte nadpisom. */
export function Table({ head, children, min = 640, title = 0 }: { head: string[]; children: ReactNode; min?: number; title?: 0 | 1 | 2 }) {
  const cards = head.length > 3;
  return (
    <div className="relative overflow-x-auto">
      <table className={cx("w-full text-sm max-sm:!min-w-0", cards && "cards", cards && title > 0 && `t${title + 1}`)} style={{ minWidth: min, ...(cards ? cardLabels(...head.map((h) => h.replace(/^>/, ""))) : {}) }}>
        <thead><tr className="text-left text-xs uppercase text-slate-500">
          {head.map((h, i) => <th key={i} className={cx("py-2 pr-3", h.startsWith(">") && "text-right")}>{h.replace(/^>/, "")}</th>)}
        </tr></thead>
        <tbody className="divide-y divide-slate-100">{children}</tbody>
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
export function Dl({ items }: { items: [string, ReactNode][] }) {
  return (
    <dl className="grid grid-cols-1 gap-x-6 gap-y-2 text-sm sm:grid-cols-2">
      {items.map(([k, v]) => (
        <div key={k} className="flex justify-between gap-3 border-b border-slate-100 py-1.5">
          <dt className="text-slate-500">{k}</dt><dd className="text-right font-medium text-slate-800">{v ?? "—"}</dd>
        </div>
      ))}
    </dl>
  );
}
