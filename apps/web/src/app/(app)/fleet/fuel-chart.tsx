import { formatDateTime, formatNumber } from "@/lib/i18n";
import type { FuelLevel } from "@/lib/types-fleet";

/** Hladina paliva zo senzora: jedna čiara, os v litroch, tabuľka zmien pod grafom slúži ako textová alternatíva. */
export function FuelChart({ level, tank }: { level: FuelLevel; tank: string | null }) {
  const pts = level.readings.map((r) => ({ t: new Date(r.recorded_at).getTime(), l: Number(r.liters) }));
  if (pts.length < 2) return <p className="text-sm text-slate-500">Senzor zatiaľ neposlal dosť údajov. Hladina sa zobrazí po pripojení senzora paliva, CAN alebo OBD.</p>;
  const [t0, t1] = [pts[0].t, pts[pts.length - 1].t];
  const max = Math.max(Number(tank ?? 0), ...pts.map((p) => p.l), 1);
  const x = (t: number) => ((t - t0) / Math.max(1, t1 - t0)) * 600; const y = (l: number) => 160 - (l / max) * 150;
  return (
    <figure>
      <svg viewBox="0 0 640 185" className="w-full" role="img" aria-label={`Hladina paliva, posledná hodnota ${formatNumber(pts[pts.length - 1].l, 0)} litrov`}>
        <g transform="translate(36,5)">
          {[0, 0.5, 1].map((k) => <g key={k}><line x1="0" x2="600" y1={y(max * k)} y2={y(max * k)} stroke="var(--color-slate-200)" /><text x="-6" y={y(max * k) + 4} textAnchor="end" fontSize="11" fill="var(--color-slate-500)">{Math.round(max * k)}</text></g>)}
          <polyline fill="none" stroke="var(--color-chart-1)" strokeWidth="2" strokeLinejoin="round" points={pts.map((p) => `${x(p.t).toFixed(1)},${y(p.l).toFixed(1)}`).join(" ")} />
          <text x="0" y="178" fontSize="11" fill="var(--color-slate-500)">{formatDateTime(new Date(t0).toISOString())}</text><text x="600" y="178" fontSize="11" textAnchor="end" fill="var(--color-slate-500)">{formatDateTime(new Date(t1).toISOString())}</text>
        </g>
      </svg>
      <ul className="mt-2 text-sm">{level.events.map((e) => <li key={e.id} className="flex justify-between border-b border-slate-100 py-1"><span>{formatDateTime(e.ended_at)} · {e.kind === "rise" ? "nárast" : "pokles"}{e.kind === "rise" && !e.fuel_record_id ? " bez zapísaného tankovania" : ""}</span><strong className="tabular-nums">{e.kind === "rise" ? "+" : "−"}{formatNumber(e.liters, 0)} l</strong></li>)}</ul>
    </figure>
  );
}
