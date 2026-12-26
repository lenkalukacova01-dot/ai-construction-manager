import { cardTable, Rows } from "@/components/data-table";
import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import { formatDateTime, formatMoney, formatNumber } from "@/lib/i18n";
import { subMoney } from "@/lib/money";
import { BUDGET_STATUS_LABEL, COST_TYPE_LABEL, type BudgetDetail } from "@/lib/types-economy";
import { Alert, Badge, ButtonLink, Card, EmptyState } from "@/components/ui";
import { ActionCard } from "@/components/action-card";
import { ActionButton } from "@/components/action-button";
import { loadProject } from "../../context";
import { approveBudget, deleteBudget, deleteBudgetItem } from "../../economy-actions";
import { ItemForm } from "./item-form";
import { ImportForm } from "./import-form";

export const metadata: Metadata = { title: "Rozpočet" };

export default async function BudgetPage({ params }: { params: Promise<{ id: string; budgetId: string }> }) {
  const { id, budgetId } = await params;
  const { project, may } = await loadProject(id);
  if (!may("budget.read") || !/^[0-9a-f-]{36}$/.test(budgetId)) notFound();
  let b: BudgetDetail;
  try {
    b = await api<BudgetDetail>(`/budgets/${budgetId}`);
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) notFound();
    throw e;
  }
  if (b.project_id !== project.id) notFound();
  const draft = b.status === "draft";
  const canWrite = draft && may("budget.write");
  const canApprove = draft && may("budget.approve") && b.item_count > 0;
  const cur = project.currency;
  const margin = subMoney(b.total_price, b.total_cost);
  const exportBase = `/projects/${id}/budget/${b.id}/export`;

  return (
    <div className="flex flex-col gap-6">
      <Card title={<span className="flex items-center gap-3">v{b.version_no} · {b.name}
        <Badge tone={b.status === "approved" ? "ok" : draft ? "info" : "neutral"}>{BUDGET_STATUS_LABEL[b.status]}</Badge></span>}
        actions={<div className="flex flex-wrap gap-2">
          <ButtonLink variant="secondary" href={`${exportBase}?format=xlsx`} prefetch={false}>Export XLSX</ButtonLink>
          <ButtonLink variant="secondary" href={`${exportBase}?format=csv`} prefetch={false}>Export CSV</ButtonLink>
        </div>}>
        <dl className="grid grid-cols-2 gap-3 sm:gap-4 sm:grid-cols-4">
          <div><dt className="text-xs text-slate-500">Plánované náklady</dt><dd className="text-lg font-semibold tabular-nums">{formatMoney(b.total_cost, cur)}</dd></div>
          <div><dt className="text-xs text-slate-500">Predajná cena položiek</dt><dd className="text-lg font-semibold tabular-nums">{formatMoney(b.total_price, cur)}</dd></div>
          <div><dt className="text-xs text-slate-500">Rozdiel cena − náklady</dt><dd className="text-lg font-semibold tabular-nums">{formatMoney(margin, cur)}</dd></div>
          <div><dt className="text-xs text-slate-500">{b.approved_at ? "Schválený" : "Posledná zmena"}</dt><dd className="text-sm">{formatDateTime(b.approved_at ?? b.updated_at)}</dd></div>
        </dl>
        {!draft && <div className="mt-4"><Alert tone="info">Schválená verzia je uzamknutá. Na zmenu vytvorte novú verziu (položky sa skopírujú).</Alert></div>}
        {(canApprove || canWrite) && (
          <div className="mt-4 flex flex-wrap gap-3">
            {canApprove && <ActionButton action={approveBudget} variant="primary" pendingText="Schvaľujem…"
              confirm="Schváliť rozpočet? Po schválení sa už nedá meniť a nahradí doterajší platný rozpočet."
              fields={{ project_id: id, budget_id: b.id, version: b.version }}>Schváliť rozpočet</ActionButton>}
            {canWrite && <ActionButton action={deleteBudget} variant="danger" confirm="Naozaj zmazať tento návrh rozpočtu aj s položkami?"
              fields={{ project_id: id, budget_id: b.id }}>Zmazať návrh</ActionButton>}
          </div>
        )}
      </Card>

      <Card title={`Položky (${b.item_count})`}
        actions={b.item_count > 0 ? <ButtonLink variant="secondary" href={`/projects/${id}/budget/${b.id}/prices`}>Cenové podklady z histórie</ButtonLink> : undefined}>
        {b.items.length === 0 ? <EmptyState title="Rozpočet nemá položky" text={canWrite ? "Pridajte položku nižšie alebo importujte súbor." : undefined} /> : (
          <div className="overflow-x-auto">
            <table {...cardTable("t3 w-full min-w-[900px] text-sm", "Kód", "Oddiel", "Názov", "Typ", "!Množstvo", "!MJ", "J. náklad", "Náklad spolu", "J. cena", "!Cena spolu", ...(canWrite ? [""] : []))}>
              <thead><tr className="text-left text-xs uppercase text-slate-500">
                <th className="py-2 pr-3">Kód</th><th className="py-2 pr-3">Oddiel</th><th className="py-2 pr-3">Názov</th>
                <th className="py-2 pr-3">Typ</th><th className="py-2 pr-3 text-right">Množstvo</th><th className="py-2 pr-3">MJ</th>
                <th className="py-2 pr-3 text-right">J. náklad</th><th className="py-2 pr-3 text-right">Náklad spolu</th>
                <th className="py-2 pr-3 text-right">J. cena</th><th className="py-2 pr-3 text-right">Cena spolu</th>{canWrite && <th />}
              </tr></thead>
              <Rows className="divide-y divide-slate-100">
                {b.items.map((it) => (
                  <tr key={it.id}>
                    <td className="py-2 pr-3 font-mono text-xs">{it.code}</td>
                    <td className="py-2 pr-3 text-slate-500">{it.section ?? ""}</td>
                    <td className="py-2 pr-3">{it.name}</td>
                    <td className="py-2 pr-3 text-slate-500">{COST_TYPE_LABEL[it.cost_type]}</td>
                    <td className="py-2 pr-3 text-right tabular-nums">{formatNumber(it.quantity)}</td>
                    <td className="py-2 pr-3">{it.unit}</td>
                    <td className="py-2 pr-3 text-right tabular-nums">{formatNumber(it.unit_cost)}</td>
                    <td className="py-2 pr-3 text-right font-medium tabular-nums">{formatMoney(it.total_cost, cur)}</td>
                    <td className="py-2 pr-3 text-right tabular-nums">{formatNumber(it.unit_price)}</td>
                    <td className="py-2 pr-3 text-right font-medium tabular-nums">{formatMoney(it.total_price, cur)}</td>
                    {canWrite && <td className="py-1"><ActionButton action={deleteBudgetItem} variant="ghost" pendingText="…"
                      fields={{ project_id: id, budget_id: b.id, item_id: it.id }}>Odstrániť</ActionButton></td>}
                  </tr>
                ))}
              </Rows>
              <tfoot><tr className="border-t-2 border-slate-200 font-semibold">
                <td colSpan={7} className="py-2 pr-3 text-right">Spolu</td>
                <td data-label="Náklad" className="py-2 pr-3 text-right tabular-nums">{formatMoney(b.total_cost, cur)}</td><td />
                <td data-label="Cena" className="py-2 pr-3 text-right tabular-nums">{formatMoney(b.total_price, cur)}</td>{canWrite && <td />}
              </tr></tfoot>
            </table>
          </div>
        )}
      </Card>

      {canWrite && (
        <div className="grid gap-6 xl:grid-cols-2">
          <ActionCard title="Pridať položku"><ItemForm projectId={id} budgetId={b.id} /></ActionCard>
          <Card title="Import z Excelu alebo CSV"><ImportForm projectId={id} budgetId={b.id} hasItems={b.item_count > 0} /></Card>
        </div>
      )}
    </div>
  );
}
