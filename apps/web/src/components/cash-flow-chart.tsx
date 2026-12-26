import { formatMoney } from "@/lib/i18n";
import type { CashFlowRow } from "@/lib/types-finance";

const MONTHS = ["jan", "feb", "mar", "apr", "máj", "jún", "júl", "aug", "sep", "okt", "nov", "dec"];
const label = (ym: string) => `${MONTHS[Number(ym.slice(5, 7)) - 1]} ${ym.slice(2, 4)}`;
// Kategórie: príjmy = slot 1 (petrolejová), výdavky = slot 2 (oranžová). Očakávané = rovnaký odtieň so šrafovaním.
const INCOME = "var(--color-chart-1)";
const EXPENSE = "var(--color-chart-2)";
const hatch = (c: string) => `repeating-linear-gradient(45deg, ${c} 0 2px, color-mix(in srgb, ${c} 20%, transparent) 2px 6px)`;

/** Mesačné príjmy a výdavky (skutočné + očakávané), dva stĺpce na mesiac, tooltip a tabuľka ako alternatíva. */
export function CashFlowChart({ rows, currency }: { rows: CashFlowRow[]; currency: string }) {
  const n = (v: string) => Math.max(0, Number(v)); // iba na výšku stĺpca, nie na výpočty
  const max = Math.max(1, ...rows.flatMap((r) => [n(r.income_actual) + n(r.income_expected), n(r.expense_actual) + n(r.expense_expected)]));
  const bar = (actual: string, expected: string, color: string) => (
    <div className="flex h-full w-1/2 max-w-6 flex-col justify-end">
      {n(expected) > 0 && <div className="rounded-t-[4px] border border-b-0" style={{ height: `${(n(expected) / max) * 100}%`, background: hatch(color), borderColor: color }} />}
      {n(actual) > 0 && <div className={n(expected) > 0 ? "mt-[2px]" : "rounded-t-[4px]"} style={{ height: `${(n(actual) / max) * 100}%`, background: color, minHeight: 2 }} />}
    </div>
  );
  return (
    <figure>
      <div className="mb-3 flex flex-wrap gap-4 text-xs text-slate-600">
        <span className="flex items-center gap-1.5"><span className="h-3 w-3 rounded-sm" style={{ background: INCOME }} />Príjmy</span>
        <span className="flex items-center gap-1.5"><span className="h-3 w-3 rounded-sm" style={{ background: EXPENSE }} />Výdavky</span>
        <span className="flex items-center gap-1.5"><span className="h-3 w-3 rounded-sm border border-slate-500" style={{ background: hatch("var(--color-slate-500)") }} />Očakávané (neuhradené faktúry)</span>
      </div>
      <div className="relative h-56 border-b border-slate-300 pt-5" role="img" aria-label={`Príjmy a výdavky po mesiacoch v ${currency}`}>
        <span aria-hidden className="absolute left-0 top-0 text-[11px] text-slate-400">{formatMoney(String(max), currency)}</span>
        <div aria-hidden className="pointer-events-none absolute inset-x-0 top-5 border-t border-dashed border-slate-200" />
        <div className="flex h-full items-end gap-1">
          {rows.map((r) => (
            <div key={r.month} className="group relative flex h-full flex-1 items-end justify-center gap-[2px]">
              {bar(r.income_actual, r.income_expected, INCOME)}
              {bar(r.expense_actual, r.expense_expected, EXPENSE)}
              <div role="tooltip" className="pointer-events-none absolute bottom-full z-10 mb-1 hidden whitespace-nowrap rounded-md bg-navy-900 px-2 py-1 text-xs text-white shadow group-hover:block">
                <div className="font-semibold">{label(r.month)}</div>
                <div>Príjmy: {formatMoney(r.income_actual, currency)} (+ očak. {formatMoney(r.income_expected, currency)})</div>
                <div>Výdavky: {formatMoney(r.expense_actual, currency)} (+ očak. {formatMoney(r.expense_expected, currency)})</div>
              </div>
            </div>
          ))}
        </div>
      </div>
      <div aria-hidden className="mt-1 flex gap-1 text-[11px] text-slate-500">
        {rows.map((r) => <span key={r.month} className="flex-1 text-center">{label(r.month)}</span>)}
      </div>
    </figure>
  );
}
