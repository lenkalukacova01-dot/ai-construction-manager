import { formatMoney } from "@/lib/i18n";

const MONTHS = ["jan", "feb", "mar", "apr", "máj", "jún", "júl", "aug", "sep", "okt", "nov", "dec"];
const label = (ym: string) => `${MONTHS[Number(ym.slice(5, 7)) - 1]} ${ym.slice(2, 4)}`;

/** Stĺpcový graf jednej série (mesačné náklady): tenké stĺpce, tooltip pri prejdení myšou, tabuľka ako alternatíva. */
export function MonthlyBars({ data, currency }: { data: { month: string; amount: string }[]; currency: string }) {
  const values = data.map((d) => Math.max(0, Number(d.amount))); // iba na výšku stĺpca, nie na výpočty
  const max = Math.max(1, ...values);
  return (
    <figure className="pt-5">
      <div className="relative h-48 border-b border-slate-300" role="img" aria-label={`Skutočné náklady po mesiacoch v ${currency}`}>
        <div aria-hidden className="pointer-events-none absolute inset-x-0 top-0 border-t border-dashed border-slate-200" />
        <span aria-hidden className="absolute -top-5 left-0 text-[11px] text-slate-400">{formatMoney(String(max), currency)}</span>
        <div className="flex h-full items-end gap-[2px]">
          {data.map((d, i) => (
            <div key={d.month} className="group relative flex h-full flex-1 items-end justify-center">
              <div className="w-full max-w-7 rounded-t-[4px] bg-accent-600 transition group-hover:bg-accent-700"
                style={{ height: `${(values[i] / max) * 100}%`, minHeight: values[i] > 0 ? 2 : 0 }} />
              <div role="tooltip" className="pointer-events-none absolute bottom-full z-10 mb-1 hidden whitespace-nowrap rounded-md bg-navy-900 px-2 py-1 text-xs text-white shadow group-hover:block">
                {label(d.month)}: {formatMoney(d.amount, currency)}
              </div>
            </div>
          ))}
        </div>
      </div>
      <div aria-hidden className="mt-1 flex gap-[2px] text-[11px] text-slate-500">
        {data.map((d) => <span key={d.month} className="flex-1 text-center">{label(d.month)}</span>)}
      </div>
      <details className="mt-3 text-sm">
        <summary className="cursor-pointer text-accent-700">Zobraziť ako tabuľku</summary>
        <table className="mt-2 w-full text-sm">
          <thead><tr className="text-left text-xs text-slate-500"><th className="py-1">Mesiac</th><th className="py-1 text-right">Náklady</th></tr></thead>
          <tbody>{data.map((d) => <tr key={d.month}><td className="py-1">{label(d.month)}</td><td className="py-1 text-right tabular-nums">{formatMoney(d.amount, currency)}</td></tr>)}</tbody>
        </table>
      </details>
    </figure>
  );
}
