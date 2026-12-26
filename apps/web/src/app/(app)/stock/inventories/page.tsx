import type { Metadata } from "next";
import Link from "next/link";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/i18n";
import { INVENTORY_SCOPE, INVENTORY_STATUS, type Inventory, type Material, type Zone } from "@/lib/types-stock";
import { Table, Td } from "@/components/data-table";
import { Badge, Card, EmptyState } from "@/components/ui";
import { ActionCard } from "@/components/action-card";
import { period } from "../../fleet/data";
import { Filters, FSelect } from "../../fleet/filters";
import { locations, peopleOptions, stockAccess, stockOptions, warehouses, whOptions } from "../data";
import { InventoryForm } from "../forms";

export const metadata: Metadata = { title: "Inventúry" };

export default async function InventoriesPage({ searchParams }: { searchParams: Promise<Record<string, string | undefined>> }) {
  const { orgId, manage } = await stockAccess();
  const sp = await searchParams;
  const [rows, whs] = await Promise.all([api<Inventory[]>(`/organizations/${orgId}/stock/inventories`, { query: { status: sp.status, warehouse_id: sp.wh } }), warehouses(orgId)]);
  const form = manage ? await Promise.all([api<Zone[]>(`/organizations/${orgId}/stock/zones`), locations(orgId), api<Material[]>(`/organizations/${orgId}/materials`), stockOptions(orgId)]) : null;
  return (
    <>
      <Filters><FSelect name="status" label="Stav" value={sp.status} options={INVENTORY_STATUS} all="všetky" /><FSelect name="wh" label="Sklad" value={sp.wh} options={whOptions(whs)} all="všetky" /></Filters>
      <div className="grid gap-6 xl:grid-cols-3">
        <Card className="min-w-0 xl:col-span-2" title="Inventúry">
          {rows.length === 0 ? <EmptyState title="Žiadne inventúry" text={manage ? "Skúste zmeniť filter alebo založte novú inventúru." : "Skúste zmeniť filter."} /> : <Table head={["Názov", "!Sklad", "Rozsah", "!Termín", "!Stav"]} min={560}>{rows.map((i) => (
            <tr key={i.id}><Td><Link className="font-medium text-accent-700" href={`/stock/inventories/${i.id}`}>{i.name}</Link><span className="block text-xs text-slate-500">{i.kind === "regular" ? "riadna" : "mimoriadna"}{i.repeat_months && `, každých ${i.repeat_months} mes.`}</span></Td><Td>{i.warehouse_code}</Td>
              <Td>{INVENTORY_SCOPE[i.scope]}{i.scope_category && `: ${i.scope_category}`}</Td><Td className="whitespace-nowrap">{formatDate(i.starts_on)} – {formatDate(i.deadline)}{i.overdue && <span className="block text-xs text-crit-600">po termíne</span>}</Td>
              <Td><Badge tone={i.status === "approved" ? "ok" : i.status === "review" ? "warn" : i.status === "counting" ? "info" : "neutral"}>{INVENTORY_STATUS[i.status]}</Badge></Td></tr>))}</Table>}
        </Card>
        {form && whs.some((w) => w.kind !== "custody") && <ActionCard title="Nová inventúra"><InventoryForm today={period({}).to} warehouses={whOptions(whs)} zones={form[0]} locations={form[1]} materials={form[2].map((m) => ({ id: m.id, label: `${m.code} · ${m.name}` }))} people={peopleOptions(form[3])} categories={form[3].categories} /></ActionCard>}
      </div>
    </>
  );
}
