import { Card } from "@/components/ui";
import type { DrawingSummary } from "@/lib/types-search";

const num = (n: number) => n.toLocaleString("sk-SK", { maximumFractionDigits: 2 });

/** Prehľad výkresu DXF/DWG zostavený iba z textov a blokov uložených vo výkrese. */
export function DrawingSummaryCard({ s }: { s: DrawingSummary }) {
  const facts: [string, string | null][] = [
    ["Názov", s.title], ["Číslo výkresu", s.drawing_number], ["Mierka", s.scales.join(", ") || null], ["Jednotky", s.units],
  ];
  return (
    <Card title={`Prehľad výkresu (${s.source.toUpperCase()})`}>
      <div className="flex flex-col gap-4 text-sm">
        <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
          {facts.filter(([, v]) => v).map(([k, v]) => (
            <div key={k} className="contents"><dt className="text-slate-500">{k}</dt><dd className="font-medium text-slate-900">{v}</dd></div>
          ))}
          <dt className="text-slate-500">Obsah</dt>
          <dd className="text-slate-700">{s.text_count} textov · {s.dimension_count} kót · {s.layers.length} vrstiev</dd>
        </dl>
        {s.rooms.length > 0 && (
          <div>
            <h3 className="mb-1 font-medium text-slate-900">Miestnosti podľa textov vo výkrese</h3>
            <table className="w-full text-left">
              <thead className="text-xs text-slate-500"><tr><th className="py-1 pr-2">Č.</th><th className="py-1 pr-2">Miestnosť</th><th className="py-1 text-right">Plocha</th></tr></thead>
              <tbody>
                {s.rooms.map((r, i) => (
                  <tr key={i} className="border-t border-slate-100">
                    <td className="py-1 pr-2 text-slate-500">{r.number ?? "–"}</td><td className="py-1 pr-2">{r.name}</td>
                    <td className="py-1 text-right tabular-nums">{num(r.area_m2)} m²</td>
                  </tr>
                ))}
              </tbody>
              {s.rooms_area_total_m2 !== null && (
                <tfoot><tr className="border-t border-slate-200 font-medium"><td /><td className="py-1">Súčet uvedených plôch</td>
                  <td className="py-1 text-right tabular-nums">{num(s.rooms_area_total_m2)} m²</td></tr></tfoot>
              )}
            </table>
          </div>
        )}
        {s.blocks.length > 0 && (
          <div>
            <h3 className="mb-1 font-medium text-slate-900">Vložené bloky (okná, dvere, zariadenie …)</h3>
            <ul className="grid grid-cols-1 gap-x-4 sm:grid-cols-2">
              {s.blocks.map((b) => (
                <li key={b.name} className="flex justify-between border-b border-slate-100 py-1">
                  <span className="truncate pr-2">{b.name}</span><span className="tabular-nums text-slate-700">{b.count} ks</span>
                </li>
              ))}
            </ul>
          </div>
        )}
        {Object.keys(s.attributes).length > 0 && (
          <details>
            <summary className="cursor-pointer text-slate-600">Údaje z pečiatky výkresu</summary>
            <dl className="mt-1 grid grid-cols-[auto_1fr] gap-x-4 gap-y-1">
              {Object.entries(s.attributes).map(([k, v]) => (
                <div key={k} className="contents"><dt className="text-slate-500">{k}</dt><dd>{v}</dd></div>
              ))}
            </dl>
          </details>
        )}
        <p className="text-xs text-slate-500">{s.note} Údaje overte vo výkrese; nejde o výkaz výmer.</p>
      </div>
    </Card>
  );
}
