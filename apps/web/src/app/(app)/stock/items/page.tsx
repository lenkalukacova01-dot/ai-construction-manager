import type { Metadata } from "next";
import Link from "next/link";
import { api } from "@/lib/api";
import { formatMoney, formatNumber } from "@/lib/i18n";
import type { Supplier } from "@/lib/types-procurement";
import { ITEM_TYPE, type Catalog, type Material } from "@/lib/types-stock";
import { Table, Td } from "@/components/data-table";
import { Badge, Card, EmptyState } from "@/components/ui";
import { ActionCard } from "@/components/action-card";
import { Filters, FInput, FSelect } from "../../fleet/filters";
import { locations, projOptions, stockAccess, stockOptions, warehouses, whOptions } from "../data";
import { MaterialForm, WebOperation } from "../forms";
import { ExportLink } from "@/components/export-link";

export const metadata: Metadata = { title: "Položky skladu" };

export default async function ItemsPage({ searchParams }: { searchParams: Promise<Record<string, string | undefined>> }) {
  const { orgId, manage } = await stockAccess();
  const sp = await searchParams;
  const [items, whs, opts, catalog, locs, suppliers] = await Promise.all([
    api<Material[]>(`/organizations/${orgId}/materials`, { query: { q: sp.q, item_type: sp.type, category: sp.category, warehouse_id: sp.wh, below_minimum: sp.low ? "true" : undefined, include_inactive: sp.inactive ? "true" : undefined } }),
    warehouses(orgId), stockOptions(orgId), api<Catalog>(`/organizations/${orgId}/stock/catalog`), manage ? locations(orgId) : [],
    manage ? api<Supplier[]>(`/organizations/${orgId}/suppliers`).catch(() => []) : [],
  ]);
  return (
    <>
      <Filters><FInput name="q" label="Hľadať" type="search" defaultValue={sp.q} placeholder="kód alebo názov" /><FSelect name="type" label="Druh" value={sp.type} options={ITEM_TYPE} all="všetky" />
        <FSelect name="category" label="Kategória" value={sp.category} options={opts.categories.map((c) => ({ id: c, label: c }))} all="všetky" /><FSelect name="wh" label="Sklad" value={sp.wh} options={whOptions(whs)} all="všetky" />
        <FSelect name="low" label="Stav" value={sp.low} options={{ "1": "iba pod minimom" }} all="všetky" /></Filters>
      <div className="grid gap-6 xl:grid-cols-3">
        <Card className="min-w-0 xl:col-span-2" title={`Položky (${items.length})`} actions={<ExportLink href="/exports/lists/stock">Celý sklad v Exceli</ExportLink>}>
          {items.length === 0 ? <EmptyState title="Žiadne položky" text={manage ? "Pridajte prvú položku alebo zmeňte filter." : "Zmeňte filter."} /> : (
            <Table head={["!Kód", "Názov", "Druh", "Kategória", "!>Stav", ">Minimum", "!>Hodnota"]} title={1}>
              {items.map((m) => (
                <tr key={m.id} className={m.is_active ? undefined : "text-slate-400"}>
                  <Td className="font-mono text-xs">{m.code}</Td><Td><Link className="font-medium text-accent-700" href={`/stock/items/${m.id}`}>{m.name}</Link>{m.catalog_number && <span className="block text-xs text-slate-500">{m.catalog_number}</span>}</Td>
                  <Td>{ITEM_TYPE[m.item_type]}</Td><Td>{m.category ?? "—"}</Td><Td r>{m.below_minimum && <Badge tone="warn">pod minimom</Badge>} {formatNumber(m.total_quantity)} {m.unit}</Td><Td r>{formatNumber(m.min_quantity)}</Td><Td r>{formatMoney(m.total_value)}</Td>
                </tr>
              ))}
            </Table>
          )}
        </Card>
        <div className="flex flex-col gap-6">
          {catalog.materials.length > 0 && catalog.warehouses.length > 0 && <ActionCard title="Zapísať pohyb"><WebOperation catalog={catalog} /></ActionCard>}
          {manage && <ActionCard title="Nová položka"><MaterialForm categories={opts.categories} projects={projOptions(opts)} suppliers={suppliers.filter((s) => s.is_active).map((s) => ({ id: s.id, label: s.name }))}
            locations={locs.map((l) => ({ id: l.id, label: `${l.warehouse_code} / ${l.code}` }))} /></ActionCard>}
        </div>
      </div>
    </>
  );
}
