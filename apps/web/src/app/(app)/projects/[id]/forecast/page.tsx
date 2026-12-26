import { cardLabels } from "@/components/data-table";
import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { api } from "@/lib/api";
import { formatDate, formatMoney, formatNumber } from "@/lib/i18n";
import type { CostDriver, Forecast, Level } from "@/lib/types-ai";
import { Alert, Badge, Card } from "@/components/ui";
import { loadProject } from "../context";

export const metadata: Metadata = { title: "Predikcia" };
const RISK: Record<Level, ["ok" | "warn" | "crit", string]> = { low: ["ok", "nízke riziko"], medium: ["warn", "stredné riziko"], high: ["crit", "vysoké riziko"] };
const CONF: Record<Level, string> = { low: "nízka", medium: "stredná", high: "vysoká" };
const METHOD: Record<CostDriver["method"], string> = { progress: "podľa postupu prác", commitments: "skutočnosť + objednávky", plan: "podľa plánu" };

function Stat({ label, value, sub }: { label: string; value: React.ReactNode; sub?: React.ReactNode }) {
  return (
    <div className="rounded-lg bg-slate-50 p-3">
      <p className="text-xs text-slate-500">{label}</p>
      <p className="mt-1 text-base font-semibold text-slate-900 sm:text-lg">{value}</p>
      {sub && <p className="text-xs text-slate-500">{sub}</p>}
    </div>
  );
}

function days(n: number | null): string {
  if (n === null) return "—";
  if (n === 0) return "v termíne";
  return n > 0 ? `+${n} dní` : `${n} dní (skôr)`;
}

export default async function ForecastPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const { may } = await loadProject(id);
  if (!may("schedule.read") && !may("controlling.read")) notFound();
  const f = await api<Forecast>(`/projects/${id}/ai-forecast`);
  const s = f.schedule;
  const c = f.cost;
  return (
    <div className="flex flex-col gap-6">
      <Card title={<span className="flex items-center gap-2">Predikcia termínu{s.risk && <Badge tone={RISK[s.risk][0]}>{RISK[s.risk][1]}</Badge>}</span>}
        actions={s.confidence && <span className="text-xs text-slate-500">spoľahlivosť: {CONF[s.confidence]}</span>}>
        {!s.available ? <Alert tone="info">{s.reason}</Alert> : (
          <div className="flex flex-col gap-4">
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              <Stat label="Predpokladané dokončenie" value={formatDate(s.projected_finish)} sub={`plán ${formatDate(s.planned_finish)}`} />
              <Stat label="Oneskorenie oproti plánu" value={days(s.delay_days)} />
              <Stat label="Oproti zmluvnému termínu" value={days(s.delay_vs_contract_days)} sub={s.contract_finish ? formatDate(s.contract_finish) : "termín v zmluve nie je zadaný"} />
              <Stat label="Postup k dnešku" value={s.progress_pct !== null ? `${formatNumber(s.progress_pct, 1)} %` : "—"}
                sub={s.planned_progress_pct !== null ? `plán ${formatNumber(s.planned_progress_pct, 1)} %${s.spi ? ` · index ${s.spi}` : ""}` : undefined} />
            </div>
            {s.baseline_finish && <p className="text-sm text-slate-600">Oproti základnému plánu ({formatDate(s.baseline_finish)}): {days(s.delay_vs_baseline_days)}.</p>}
            {s.drivers.length > 0 && (
              <div>
                <h3 className="mb-2 text-sm font-semibold text-slate-900">Hlavné príčiny</h3>
                <ul className="divide-y divide-slate-100 text-sm">
                  {s.drivers.map((d) => (
                    <li key={d.activity_id} className="flex flex-wrap justify-between gap-2 py-2">
                      <span><span className="font-medium">{d.code ? `${d.code} ` : ""}{d.name}</span>{d.critical && <> <Badge tone="crit">kritická cesta</Badge></>}
                        <span className="block text-xs text-slate-500">{d.reason} · postup {formatNumber(d.progress_pct, 0)} %</span></span>
                      <span className="text-right">+{d.slip_days} dní<span className="block text-xs text-slate-500">{formatDate(d.planned_end)} → {formatDate(d.projected_end)}</span></span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        )}
      </Card>

      <Card title={<span className="flex items-center gap-2">Predikcia nákladov{c.risk && <Badge tone={RISK[c.risk][0]}>{RISK[c.risk][1]}</Badge>}</span>}
        actions={c.confidence && <span className="text-xs text-slate-500">spoľahlivosť: {CONF[c.confidence]}{c.progress_coverage_pct ? ` (postup známy pri ${formatNumber(c.progress_coverage_pct, 1)} % plánu)` : ""}</span>}>
        {!c.available ? <Alert tone="info">{c.reason}</Alert> : (
          <div className="flex flex-col gap-4">
            <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
              <Stat label="Plánované náklady" value={formatMoney(c.planned_cost, c.currency ?? "EUR")} />
              <Stat label="Predpokladané náklady" value={formatMoney(c.forecast_cost, c.currency ?? "EUR")}
                sub={`skutočnosť ${formatMoney(c.actual_cost, c.currency ?? "EUR")} · objednané ${formatMoney(c.committed, c.currency ?? "EUR")}`} />
              <Stat label="Prekročenie" value={<span className={Number(c.overrun) > 0 ? "text-crit-600" : "text-ok-600"}>{formatMoney(c.overrun, c.currency ?? "EUR")}</span>}
                sub={c.overrun_pct !== null ? `${c.overrun_pct} % plánu${c.cpi ? ` · nákladový index ${c.cpi}` : ""}` : undefined} />
              <Stat label="Predpokladaná marža" value={c.forecast_margin !== null ? formatMoney(c.forecast_margin, c.currency ?? "EUR") : "—"}
                sub={c.forecast_margin_pct !== null ? `${c.forecast_margin_pct} % z ceny diela` : "cena diela nie je zadaná"} />
            </div>
            {c.drivers.length > 0 && (
              <div className="overflow-x-auto">
                <h3 className="mb-2 text-sm font-semibold text-slate-900">Položky s prekročením</h3>
                <table className="cards w-full text-sm" style={cardLabels("Kód", "Plán", "Skutočnosť", "Objednané", "Postup", "Prognóza", "Prekročenie")}>
                  <thead className="text-left text-xs uppercase text-slate-500">
                    <tr><th className="py-1 pr-3">Kód</th><th className="pr-3 text-right">Plán</th><th className="pr-3 text-right">Skutočnosť</th>
                      <th className="pr-3 text-right">Objednané</th><th className="pr-3 text-right">Postup</th><th className="pr-3 text-right">Prognóza</th><th className="text-right">Prekročenie</th></tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {c.drivers.map((d) => (
                      <tr key={d.code}>
                        <td className="py-1.5 pr-3"><span className="font-medium">{d.code}</span> {d.name ?? "mimo rozpočtu"}<span className="block text-xs text-slate-500">{METHOD[d.method]}</span></td>
                        <td className="pr-3 text-right">{formatMoney(d.planned_cost)}</td>
                        <td className="pr-3 text-right">{formatMoney(d.actual_cost)}</td>
                        <td className="pr-3 text-right">{formatMoney(d.committed)}</td>
                        <td className="pr-3 text-right">{d.progress_pct !== null ? `${formatNumber(d.progress_pct, 0)} %` : "—"}</td>
                        <td className="pr-3 text-right">{formatMoney(d.forecast_cost)}</td>
                        <td className="text-right font-medium text-crit-600">{formatMoney(d.overrun)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}
      </Card>

      <Card title="Ako predikcia vzniká">
        <ul className="list-disc pl-5 text-sm text-slate-700">{f.method.map((m) => <li key={m}>{m}</li>)}</ul>
        <p className="mt-3 text-xs text-slate-500">{f.note} Stav k {formatDate(f.as_of)}.</p>
      </Card>
    </div>
  );
}
