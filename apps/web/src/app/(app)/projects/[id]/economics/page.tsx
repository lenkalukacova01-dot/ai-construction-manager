import { cardLabels } from "@/components/data-table";
import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { api } from "@/lib/api";
import { formatMoney, formatPct } from "@/lib/i18n";
import { COST_TYPES, COST_TYPE_LABEL, type Indicators } from "@/lib/types-economy";
import { Alert, Card, cx } from "@/components/ui";
import { loadProject } from "../context";

export const metadata: Metadata = { title: "Ekonomika projektu" };

function Kpi({ label, value, sub, tone }: { label: string; value: string; sub?: string; tone?: "ok" | "warn" | "crit" }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-surface p-4 shadow-sm">
      <p className="text-xs font-medium text-slate-500">{label}</p>
      <p className={cx("mt-1 text-base font-bold tabular-nums sm:text-xl", tone === "crit" ? "text-crit-600" : tone === "warn" ? "text-warn-600" : "text-slate-900")}>{value}</p>
      {sub && <p className="mt-0.5 text-xs text-slate-500">{sub}</p>}
    </div>
  );
}
const neg = (v: string | null) => v !== null && v.trim().startsWith("-");

export default async function EconomicsPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const { may } = await loadProject(id);
  if (!may("controlling.read")) notFound();
  const ind = await api<Indicators>(`/projects/${id}/indicators`);
  const cur = ind.currency;
  const consumption = ind.budget_consumption_pct ? Number(ind.budget_consumption_pct) : null;
  const overBudgetItems = ind.items.filter((i) => i.in_budget && !neg(i.variance) && Number(i.variance) > 0);

  return (
    <div className="flex flex-col gap-6">
      {!ind.approved_budget_id && <Alert tone="warn">Projekt nemá schválený rozpočet. Plánované náklady a plánovaná marža sa počítajú až zo schválenej verzie.</Alert>}
      {ind.contract_value === null && <Alert tone="warn">Projekt nemá zadanú zmluvnú cenu, preto nie je možné vypočítať maržu.</Alert>}
      {ind.changes && ind.changes.approved_count > 0 && (
        <Card title={`Schválené zmenové listy (${ind.changes.approved_count})`}>
          <div className="grid grid-cols-2 gap-3 sm:gap-4 text-sm xl:grid-cols-4">
            <div><div className="text-slate-500">Zmluvná cena so zmenami</div><div className="text-lg font-semibold tabular-nums">{formatMoney(ind.revised_contract_value ?? null, cur)}</div>
              <div className="text-xs text-slate-500">zmeny {formatMoney(ind.changes.approved_price, cur)}</div></div>
            <div><div className="text-slate-500">Plánované náklady so zmenami</div><div className="text-lg font-semibold tabular-nums">{formatMoney(ind.revised_planned_cost ?? null, cur)}</div>
              <div className="text-xs text-slate-500">odhad nákladu zmien {formatMoney(ind.changes.approved_cost, cur)}</div></div>
            <div><div className="text-slate-500">Plánovaná marža so zmenami</div><div className={`text-lg font-semibold tabular-nums ${neg(ind.revised_planned_margin ?? null) ? "text-crit-600" : ""}`}>{formatMoney(ind.revised_planned_margin ?? null, cur)}</div>
              <div className="text-xs text-slate-500">{formatPct(ind.revised_planned_margin_pct ?? null)}</div></div>
            <div><div className="text-slate-500">Predĺženie termínu</div><div className="text-lg font-semibold tabular-nums">{ind.changes.extension_days > 0 ? "+" : ""}{ind.changes.extension_days} dní</div>
              <div className="text-xs text-slate-500">čaká na schválenie {formatMoney(ind.changes.pending_price, cur)}</div></div>
          </div>
          {ind.changes.lines_without_cost > 0 && (
            <p className="mt-3 text-sm text-warn-600">{ind.changes.lines_without_cost} položiek schválených zmien nemá odhad nákladu – ich náklad nie je v pláne ani v prognóze, kým sa neprejaví v skutočných nákladoch.</p>
          )}
        </Card>
      )}
      <div className="grid grid-cols-2 gap-3 sm:gap-4 xl:grid-cols-4">
        <Kpi label="Zmluvná cena" value={formatMoney(ind.contract_value, cur)}
          sub={ind.contract_vs_budget_price !== null ? `Rozdiel oproti cene rozpočtu: ${formatMoney(ind.contract_vs_budget_price, cur)}` : undefined} />
        <Kpi label={`Plánované náklady${ind.approved_budget_version ? ` (rozpočet v${ind.approved_budget_version})` : ""}`} value={formatMoney(ind.planned_cost, cur)} />
        <Kpi label="Skutočné náklady" value={formatMoney(ind.actual_cost, cur)}
          sub={`Čerpanie rozpočtu: ${formatPct(ind.budget_consumption_pct)}`}
          tone={consumption !== null && consumption > 100 ? "crit" : consumption !== null && consumption > 90 ? "warn" : undefined} />
        <Kpi label="Odchýlka nákladov" value={formatMoney(ind.cost_variance, cur)} sub="kladná = prekročenie plánu"
          tone={ind.cost_variance !== null && !neg(ind.cost_variance) && Number(ind.cost_variance) > 0 ? "crit" : undefined} />
        <Kpi label="Plánovaná marža" value={formatMoney(ind.planned_margin, cur)} sub={formatPct(ind.planned_margin_pct)}
          tone={neg(ind.planned_margin) ? "crit" : undefined} />
        <Kpi label="Prognóza nákladov (EAC)" value={formatMoney(ind.forecast_cost, cur)} sub="po položkách: väčšie z plánu a skutočnosti" />
        <Kpi label="Prognóza marže" value={formatMoney(ind.forecast_margin, cur)}
          sub={`${formatPct(ind.forecast_margin_pct)}${ind.changes?.approved_count ? " · so schválenými zmenami" : ""}`}
          tone={neg(ind.forecast_margin) ? "crit" : ind.forecast_margin_pct !== null && Number(ind.forecast_margin_pct) < 5 ? "warn" : undefined} />
        <Kpi label="Náklady mimo rozpočtu" value={formatMoney(ind.unbudgeted_cost, cur)} sub="bez kódu alebo s kódom mimo platného rozpočtu"
          tone={Number(ind.unbudgeted_cost) > 0 ? "warn" : undefined} />
      </div>

      <div className="grid gap-6 xl:grid-cols-2">
        <Card title="Podľa typu nákladu">
          <table className="w-full text-sm">
            <thead><tr className="text-left text-xs uppercase text-slate-500"><th className="py-2">Typ</th><th className="py-2 text-right">Plán</th><th className="py-2 text-right">Skutočnosť</th></tr></thead>
            <tbody className="divide-y divide-slate-100">
              {COST_TYPES.map((t) => (
                <tr key={t}><td className="py-2">{COST_TYPE_LABEL[t]}</td>
                  <td className="py-2 pl-3 text-right tabular-nums">{formatMoney(ind.by_cost_type[t].planned_cost, cur)}</td>
                  <td className="py-2 pl-3 text-right tabular-nums">{formatMoney(ind.by_cost_type[t].actual_cost, cur)}</td></tr>
              ))}
            </tbody>
          </table>
        </Card>
        <Card title={`Prekročené položky (${overBudgetItems.length})`}>
          {overBudgetItems.length === 0 ? <p className="text-sm text-slate-500">Žiadna položka rozpočtu nie je prekročená.</p> : (
            <ul className="divide-y divide-slate-100 text-sm">
              {overBudgetItems.map((i) => (
                <li key={i.code} className="flex justify-between gap-3 py-2">
                  <span><span className="font-mono text-xs">{i.code}</span> {i.name}</span>
                  <span className="text-crit-600 tabular-nums">+{formatMoney(i.variance, cur)} ({formatPct(i.consumption_pct)})</span>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      <Card title="Plán a skutočnosť po položkách">
        {ind.items.length === 0 ? <p className="text-sm text-slate-500">Zatiaľ nie sú dáta.</p> : (
          <div className="overflow-x-auto">
            <table className="cards t2 w-full min-w-[640px] text-sm" style={cardLabels("Kód", "Názov", "Plán", "Skutočnosť", "Odchýlka", "Čerpanie")}>
              <thead><tr className="text-left text-xs uppercase text-slate-500">
                <th className="py-2 pr-3">Kód</th><th className="py-2 pr-3">Názov</th><th className="py-2 pr-3 text-right">Plán</th>
                <th className="py-2 pr-3 text-right">Skutočnosť</th><th className="py-2 pr-3 text-right">Odchýlka</th><th className="py-2 text-right">Čerpanie</th>
              </tr></thead>
              <tbody className="divide-y divide-slate-100">
                {ind.items.map((i) => (
                  <tr key={i.code}>
                    <td className="py-2 pr-3 font-mono text-xs">{i.code}</td>
                    <td className="py-2 pr-3">{i.in_budget ? i.name : <span className="text-warn-600">mimo platného rozpočtu</span>}</td>
                    <td className="py-2 pr-3 text-right tabular-nums">{formatMoney(i.planned_cost, cur)}</td>
                    <td className="py-2 pr-3 text-right tabular-nums">{formatMoney(i.actual_cost, cur)}</td>
                    <td className={cx("py-2 pr-3 text-right tabular-nums", !neg(i.variance) && Number(i.variance) > 0 && "text-crit-600")}>{formatMoney(i.variance, cur)}</td>
                    <td className="py-2 text-right tabular-nums">{formatPct(i.consumption_pct)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
      <p className="text-xs text-slate-500">Všetky sumy sú bez DPH v mene projektu. Výpočty robí databáza nad presnými desatinnými číslami; definície ukazovateľov sú v dokumentácii etapy 3.</p>
    </div>
  );
}
