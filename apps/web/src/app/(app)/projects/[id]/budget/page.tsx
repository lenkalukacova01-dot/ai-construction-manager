import { cardTable, Rows } from "@/components/data-table";
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { api } from "@/lib/api";
import { formatDateTime, formatMoney } from "@/lib/i18n";
import { BUDGET_STATUS_LABEL, type Budget } from "@/lib/types-economy";
import { Badge, Card, EmptyState } from "@/components/ui";
import { ActionCard } from "@/components/action-card";
import { loadProject } from "../context";
import { NewBudgetForm } from "./new-budget-form";

export const metadata: Metadata = { title: "Rozpočet" };

export default async function BudgetsPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const { project, may } = await loadProject(id);
  if (!may("budget.read")) notFound();
  const budgets = await api<Budget[]>(`/projects/${id}/budgets`);
  const canWrite = may("budget.write");
  return (
    <div className="grid gap-6 xl:grid-cols-3">
      <Card title="Verzie rozpočtu" className="xl:col-span-2">
        {budgets.length === 0 ? (
          <EmptyState title="Projekt zatiaľ nemá rozpočet" text="Vytvorte prvú verziu a pridajte položky ručne alebo importom z Excelu. Alebo nahrajte všetky podklady naraz cez Dokumentácia → Príprava stavby z podkladov." />
        ) : (
          <div className="overflow-x-auto">
            <table {...cardTable("t2 w-full text-sm", "Verzia", "Názov", "!Stav", "Položiek", "Náklady", "!Predajná cena", "Zmenené")}>
              <thead><tr className="text-left text-xs uppercase text-slate-500">
                <th className="py-2 pr-3">Verzia</th><th className="py-2 pr-3">Názov</th><th className="py-2 pr-3">Stav</th>
                <th className="py-2 pr-3 text-right">Položiek</th><th className="py-2 pr-3 text-right">Náklady</th>
                <th className="py-2 pr-3 text-right">Predajná cena</th><th className="py-2">Zmenené</th>
              </tr></thead>
              <Rows className="divide-y divide-slate-100">
                {budgets.map((b) => (
                  <tr key={b.id} className="hover:bg-slate-50">
                    <td className="py-2 pr-3 font-medium"><Link className="text-accent-700 hover:underline" href={`/projects/${id}/budget/${b.id}`}>v{b.version_no}</Link></td>
                    <td className="py-2 pr-3">{b.name}</td>
                    <td className="py-2 pr-3"><Badge tone={b.status === "approved" ? "ok" : b.status === "draft" ? "info" : "neutral"}>{BUDGET_STATUS_LABEL[b.status]}</Badge></td>
                    <td className="py-2 pr-3 text-right tabular-nums">{b.item_count}</td>
                    <td className="py-2 pr-3 text-right tabular-nums">{formatMoney(b.total_cost, project.currency)}</td>
                    <td className="py-2 pr-3 text-right tabular-nums">{formatMoney(b.total_price, project.currency)}</td>
                    <td className="py-2 text-slate-500">{formatDateTime(b.updated_at)}</td>
                  </tr>
                ))}
              </Rows>
            </table>
          </div>
        )}
      </Card>
      {canWrite && (
        <ActionCard title="Nová verzia">
          <NewBudgetForm projectId={id} versions={budgets.map((b) => ({ id: b.id, label: `v${b.version_no} – ${b.name}` }))} />
        </ActionCard>
      )}
    </div>
  );
}
