import type { ComponentProps, ReactNode } from "react";
import { cx } from "./ui";

/** Tabuľka s vodorovným posunom na mobile. Hlavička s „>“ na začiatku je zarovnaná doprava. */
export function Table({ head, children, min = 640 }: { head: string[]; children: ReactNode; min?: number }) {
  return (
    <div className="relative overflow-x-auto">
      <table className="w-full text-sm" style={{ minWidth: min }}>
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
      <p className={cx("mt-1 text-xl font-bold tabular-nums", tone === "warn" ? "text-warn-600" : tone === "crit" ? "text-crit-600" : tone === "ok" ? "text-ok-600" : "text-slate-900")}>{value}</p>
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
