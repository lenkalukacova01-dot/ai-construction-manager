import { cardTable, Rows } from "@/components/data-table";
import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { api } from "@/lib/api";
import { formatDate, formatMoney } from "@/lib/i18n";
import { COST_TYPE_LABEL, type Budget, type BudgetDetail, type Cost } from "@/lib/types-economy";
import type { Page } from "@/lib/types";
import { Badge, Card, EmptyState } from "@/components/ui";
import { ActionCard } from "@/components/action-card";
import { ActionButton } from "@/components/action-button";
import { loadProject } from "../context";
import { setCostArchived } from "../economy-actions";
import { CostForm } from "./cost-form";

export const metadata: Metadata = { title: "Náklady" };

/** Náklady zo systémových modulov sa menia iba v pôvodnom module (databáza ich ručnú zmenu odmietne). */
const SYSTEM_SOURCE: Record<string, { label: string; title: string }> = {
  timesheet: { label: "z dochádzky", title: "Mení sa iba vrátením hodín v dochádzke" },
  invoice: { label: "z faktúry", title: "Mení sa iba schválením alebo stornom faktúry" },
  warehouse: { label: "zo skladu", title: "Ruší sa stornom výdajky v sklade" },
  fleet: { label: "z vozového parku", title: "Mení sa vo vozovom parku pri náklade vozidla" },
};

export default async function CostsPage({ params, searchParams }: { params: Promise<{ id: string }>; searchParams: Promise<{ archived?: string }> }) {
  const { id } = await params;
  const showArchived = (await searchParams).archived === "1";
  const { project, may } = await loadProject(id);
  if (!may("cost.read")) notFound();
  const canWrite = may("cost.write");
  const costs = await api<Page<Cost>>(`/projects/${id}/costs`, { query: { limit: "500", include_archived: showArchived ? "true" : undefined } });
  // Kódy z platného rozpočtu na výber pri zápise nákladu.
  let codes: { code: string; name: string }[] = [];
  if (canWrite && may("budget.read")) {
    const approved = (await api<Budget[]>(`/projects/${id}/budgets`)).find((b) => b.status === "approved");
    if (approved) codes = (await api<BudgetDetail>(`/budgets/${approved.id}`)).items.map((i) => ({ code: i.code, name: i.name }));
  }
  const cur = project.currency;
  return (
    <div className="grid gap-6 xl:grid-cols-3">
      <Card title={`Skutočné náklady (${costs.items.filter((c) => !c.archived).length})`} className="xl:col-span-2"
        actions={<a className="text-sm text-accent-700 hover:underline" href={showArchived ? "?" : "?archived=1"}>{showArchived ? "Skryť stornované" : "Zobraziť stornované"}</a>}>
        {costs.items.length === 0 ? <EmptyState title="Zatiaľ žiadne náklady" text="Zapíšte náklad ručne. Schválené hodiny z dochádzky, prijaté faktúry a výdajky zo skladu sa sem zapisujú automaticky." /> : (
          <div className="overflow-x-auto">
            <table {...cardTable("t2 w-full min-w-[720px] text-sm", "!Dátum", "Popis", "Typ", "Položka", "Dodávateľ / doklad", "!Suma bez DPH", ...(canWrite ? [""] : []))}>
              <thead><tr className="text-left text-xs uppercase text-slate-500">
                <th className="py-2 pr-3">Dátum</th><th className="py-2 pr-3">Popis</th><th className="py-2 pr-3">Typ</th>
                <th className="py-2 pr-3">Položka</th><th className="py-2 pr-3">Dodávateľ / doklad</th>
                <th className="py-2 pr-3 text-right">Suma bez DPH</th>{canWrite && <th />}
              </tr></thead>
              <Rows className="divide-y divide-slate-100">
                {costs.items.map((c) => (
                  <tr key={c.id} className={c.archived ? "text-slate-400 line-through" : undefined}>
                    <td className="py-2 pr-3 whitespace-nowrap">{formatDate(c.entry_date)}</td>
                    <td className="py-2 pr-3">{c.description}{c.archived && <> <Badge>stornované</Badge></>}</td>
                    <td className="py-2 pr-3">{COST_TYPE_LABEL[c.cost_type]}</td>
                    <td className="py-2 pr-3 font-mono text-xs">{c.budget_code ?? "—"}</td>
                    <td className="py-2 pr-3 text-slate-500">{[c.supplier_name, c.document_number].filter(Boolean).join(" · ") || "—"}</td>
                    <td className="py-2 pr-3 text-right font-medium tabular-nums">{formatMoney(c.amount, cur)}</td>
                    {canWrite && <td className="py-1 no-underline">
                      {SYSTEM_SOURCE[c.source] ? <span className="text-xs text-slate-500" title={SYSTEM_SOURCE[c.source].title}>{SYSTEM_SOURCE[c.source].label}</span> :
                      <ActionButton action={setCostArchived} variant="ghost" pendingText="…"
                        confirm={c.archived ? undefined : "Stornovať tento náklad? Zostane v histórii, ale nebude sa započítavať."}
                        fields={{ project_id: id, cost_id: c.id, version: c.version, archived: String(!c.archived) }}>
                        {c.archived ? "Obnoviť" : "Stornovať"}
                      </ActionButton>}
                    </td>}
                  </tr>
                ))}
              </Rows>
            </table>
          </div>
        )}
      </Card>
      {canWrite && <ActionCard title="Zapísať náklad"><CostForm projectId={id} codes={codes} currency={cur} /></ActionCard>}
    </div>
  );
}
