import { AlertTriangle } from "lucide-react";
import Link from "next/link";
import { formatDate, formatMoney } from "@/lib/i18n";
import { subMoney } from "@/lib/money";
import type { Operations } from "@/lib/types-ops";

type Totals = NonNullable<Operations["invoices"]>["totals"][number];

/** Neuhradené faktúry: pohľadávky a záväzky v spoločnej mierke, časť po splatnosti je oddelená farbou, ikonou aj textom. */
export function InvoiceBars({ t }: { t: Totals }) {
  const n = (v: string) => Math.max(0, Number(v)); // iba na dĺžku pruhu, nie na výpočty
  const max = Math.max(1, n(t.receivables_open), n(t.payables_open));
  const rows = [
    { label: "Pohľadávky", total: t.receivables_open, late: t.receivables_overdue, color: "var(--color-chart-1)" },
    { label: "Záväzky", total: t.payables_open, late: t.payables_overdue, color: "var(--color-chart-2)" },
  ];
  return (
    <div className="flex flex-col gap-4">
      {rows.map((r) => {
        const ok = subMoney(r.total, r.late);
        return (
          <div key={r.label}>
            <div className="flex items-baseline justify-between gap-3"><span className="text-sm text-slate-600">{r.label}</span><span className="font-semibold tabular-nums text-slate-900">{formatMoney(r.total, t.currency)}</span></div>
            <div className="mt-1.5 flex h-3 gap-[2px]" aria-hidden>
              {n(ok) > 0 && <span className="h-full rounded-[4px]" title={`V splatnosti: ${formatMoney(ok, t.currency)}`} style={{ width: `${(n(ok) / max) * 100}%`, background: r.color, minWidth: 3 }} />}
              {n(r.late) > 0 && <span className="h-full rounded-[4px] bg-crit-solid" title={`Po splatnosti: ${formatMoney(r.late, t.currency)}`} style={{ width: `${(n(r.late) / max) * 100}%`, minWidth: 3 }} />}
            </div>
            <div className="mt-1 flex flex-wrap justify-between gap-x-3 text-xs">
              <span className="text-slate-500">V splatnosti {formatMoney(ok, t.currency)}</span>
              {n(r.late) > 0 && <span className="inline-flex items-center gap-1 font-medium text-crit-600"><AlertTriangle size={12} aria-hidden />Po splatnosti {formatMoney(r.late, t.currency)}</span>}
            </div>
          </div>
        );
      })}
    </div>
  );
}

/** Najdlhšie po splatnosti; smer je pomenovaný slovom, nie iba šípkou. */
export function OverdueInvoices({ items }: { items: NonNullable<Operations["invoices"]>["overdue"] }) {
  if (items.length === 0) return null;
  return (
    <div className="mt-5 border-t border-slate-200/70 pt-3">
      <h3 className="mb-1 text-sm font-medium text-slate-600">Najdlhšie po splatnosti</h3>
      <ul className="divide-y divide-slate-100 text-sm">
        {items.map((i) => (
          <li key={i.id} className="flex items-baseline justify-between gap-3 py-2">
            <span className="min-w-0">
              <Link href={`/invoices/${i.id}`} className="block truncate font-medium text-accent-700 hover:underline">{i.partner_name}</Link>
              <span className="block truncate text-xs text-slate-500">{i.direction === "issued" ? "Pohľadávka" : "Záväzok"}{i.number ? ` ${i.number}` : ""}, splatnosť {formatDate(i.due_date)}</span>
            </span>
            <span className="shrink-0 font-semibold tabular-nums text-slate-900">{formatMoney(i.remaining, i.currency)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
