import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { api } from "@/lib/api";
import { formatMoney } from "@/lib/i18n";
import { can } from "@/lib/permissions";
import type { ProjectProcurement, Supplier } from "@/lib/types-procurement";
import { Card, EmptyState } from "@/components/ui";
import { ActionCard } from "@/components/action-card";
import { OrderTable } from "@/components/order-table";
import { NewOrderForm } from "@/components/procurement-forms";
import { loadProject } from "../context";

export const metadata: Metadata = { title: "Objednávky stavby" };

export default async function ProjectOrdersPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const { project, may, membership } = await loadProject(id);
  if (!may("purchase.read")) notFound();
  const write = may("purchase.write") && project.status !== "archived";
  const [data, suppliers] = await Promise.all([
    api<ProjectProcurement>(`/projects/${id}/procurement`),
    write && can(membership, "supplier.read") ? api<Supplier[]>(`/organizations/${project.organization_id}/suppliers`) : Promise.resolve([]),
  ]);
  const cur = data.currency;
  const tiles: [string, string, string][] = [
    ["Objednané (schválené)", data.ordered_net, "bez DPH, bez storna"],
    ["Vyfakturované", data.invoiced_net, "schválené faktúry k objednávkam"],
    ["Zaviazané náklady", data.committed_net, "objednané, ešte nevyfakturované"],
  ];
  return (
    <div className="grid gap-6 xl:grid-cols-3">
      <div className="flex flex-col gap-6 xl:col-span-2">
        <div className="grid grid-cols-2 gap-3 sm:gap-4 sm:grid-cols-3">
          {tiles.map(([label, v, hint]) => (
            <div key={label} className="rounded-xl bg-surface p-4 shadow-sm ring-1 ring-slate-200">
              <div className="text-xs text-slate-500">{label}</div>
              <div className="mt-1 text-base font-semibold tabular-nums sm:text-xl">{formatMoney(v, cur)}</div>
              <div className="text-xs text-slate-500">{hint}</div>
            </div>
          ))}
        </div>
        <Card title={`Objednávky stavby (${data.orders.length})`}
          actions={data.waiting_approval > 0 ? <span className="text-sm text-slate-600">Čaká na schválenie: <strong>{data.waiting_approval}</strong></span> : undefined}>
          {data.orders.length === 0 ? <EmptyState title="Zatiaľ žiadne objednávky" text="Schválená objednávka sa započíta do zaviazaných nákladov stavby." />
            : <OrderTable orders={data.orders} showProject={false} />}
        </Card>
      </div>
      {write && (
        <ActionCard title="Nová objednávka">
          {suppliers.length > 0 ? <NewOrderForm projectId={id} suppliers={suppliers.map((s) => ({ id: s.id, label: s.ico ? `${s.name} (${s.ico})` : s.name }))} />
            : <p className="text-sm text-slate-500">V registri nie je žiadny aktívny dodávateľ. Pridajte ho v časti Dodávatelia.</p>}
        </ActionCard>
      )}
    </div>
  );
}
