import { cardLabels } from "@/components/data-table";
import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import { formatDate, formatMoney } from "@/lib/i18n";
import type { PriceHint, PriceHints } from "@/lib/types-ai";
import { Badge, ButtonLink, Card, EmptyState } from "@/components/ui";
import { loadProject } from "../../../context";

export const metadata: Metadata = { title: "Cenové podklady" };
const FLAG: Record<PriceHint["flag"], ["ok" | "warn" | "crit" | "neutral", string]> = {
  ok: ["ok", "v rozpätí"], high: ["crit", "vyššia ako obvykle"], low: ["warn", "nižšia ako obvykle"], zero: ["warn", "bez ceny"], no_data: ["neutral", "bez podkladov"],
};
const SRC: Record<string, string> = { purchase_order: "objednávka", invoice: "faktúra", budget: "rozpočet" };

export default async function PricesPage({ params }: { params: Promise<{ id: string; budgetId: string }> }) {
  const { id, budgetId } = await params;
  const { may } = await loadProject(id);
  if (!may("budget.read") || !/^[0-9a-f-]{36}$/.test(budgetId)) notFound();
  let h: PriceHints;
  try {
    h = await api<PriceHints>(`/budgets/${budgetId}/ai-price-hints`);
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) notFound();
    throw e;
  }
  return (
    <Card title="Cenové podklady z histórie firmy" actions={<ButtonLink variant="secondary" href={`/projects/${id}/budget/${budgetId}`}>Späť na rozpočet</ButtonLink>}>
      {h.items.length === 0 ? <EmptyState title="Rozpočet nemá položky" text="Vráťte sa na rozpočet a pridajte prvú položku." /> : (
        <div className="overflow-x-auto">
          <table className="cards w-full text-sm" style={cardLabels("Položka", "MJ", "Náklad/MJ", "Medián", "Rozpätie", "Stav", "Zdroje")}>
            <thead className="text-left text-xs uppercase text-slate-500">
              <tr><th className="py-2 pr-3">Položka</th><th className="pr-3">MJ</th><th className="pr-3 text-right">Náklad/MJ</th><th className="pr-3 text-right">Medián</th>
                <th className="pr-3 text-right">Rozpätie</th><th className="pr-3">Stav</th><th>Zdroje</th></tr>
            </thead>
            <tbody className="divide-y divide-slate-100 align-top">
              {h.items.map((x) => (
                <tr key={x.item_id}>
                  <td className="py-2 pr-3"><span className="text-slate-500">{x.code}</span> {x.name}{x.matched_by && <span className="block text-xs text-slate-500">{x.matched_by === "code" ? "párované podľa kódu" : "párované podľa názvu"}</span>}</td>
                  <td className="pr-3">{x.unit}</td>
                  <td className="pr-3 text-right">{formatMoney(x.unit_cost)}</td>
                  <td className="pr-3 text-right font-medium">{x.median ? formatMoney(x.median) : "—"}{x.samples > 0 && <span className="block text-xs text-slate-500">{x.samples} cien</span>}</td>
                  <td className="pr-3 text-right text-xs">{x.min && x.max ? `${formatMoney(x.min)} – ${formatMoney(x.max)}` : "—"}</td>
                  <td className="pr-3"><Badge tone={FLAG[x.flag][0]}>{FLAG[x.flag][1]}</Badge>{x.deviation_pct && <span className="block text-xs text-slate-500">{Number(x.deviation_pct) > 0 ? "+" : ""}{x.deviation_pct} %</span>}</td>
                  <td className="text-xs text-slate-600">
                    {x.sources.slice(0, 3).map((s, i) => (
                      <p key={i}>{SRC[s.source]} {s.reference ?? ""} · {s.project_number ?? ""} · {formatDate(s.on_date)} · {formatMoney(s.unit_price)} · „{s.description}“</p>
                    ))}
                    {x.sources.length > 3 && <p>… a ďalšie {x.sources.length - 3}</p>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="mt-4 text-xs text-slate-500">{h.note}</p>
    </Card>
  );
}
