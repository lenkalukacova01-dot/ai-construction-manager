import type { Metadata } from "next";
import Link from "next/link";
import { api } from "@/lib/api";
import { formatMoney } from "@/lib/i18n";
import { WAREHOUSE_KIND, type Zone } from "@/lib/types-stock";
import { ActionButton } from "@/components/action-button";
import { Dl, Table, Td } from "@/components/data-table";
import { Badge, Card, EmptyState, cx } from "@/components/ui";
import { ActionCard } from "@/components/action-card";
import { archiveLocation } from "../actions";
import { locations, peopleOptions, projOptions, stockAccess, stockOptions, warehouses } from "../data";
import { LocationForm, WarehouseForm, ZoneForm } from "../forms";

export const metadata: Metadata = { title: "Sklady a pozície" };

export default async function LocationsPage({ searchParams }: { searchParams: Promise<{ wh?: string; loc?: string }> }) {
  const { orgId, manage } = await stockAccess();
  const sp = await searchParams;
  const [all, zones, locs, opts] = await Promise.all([warehouses(orgId), api<Zone[]>(`/organizations/${orgId}/stock/zones`), locations(orgId), stockOptions(orgId)]);
  const whs = all.filter((w) => w.kind !== "custody");
  const wh = whs.find((w) => w.id === (sp.wh ?? locs.find((l) => l.id === sp.loc)?.warehouse_id)) ?? whs[0];
  const mine = locs.filter((l) => l.warehouse_id === wh?.id);
  const people = peopleOptions(opts), projects = projOptions(opts);
  return (
    <>
      {whs.length > 0 && <nav aria-label="Sklady" className="mb-5 flex flex-wrap gap-2">{whs.map((w) => (
        <Link key={w.id} href={`?wh=${w.id}`} aria-current={w.id === wh?.id ? "page" : undefined} className={cx("rounded-full px-3 py-2 text-sm", w.id === wh?.id ? "bg-accent-600 text-on-accent" : "bg-slate-100 text-slate-700 hover:bg-slate-200")}>{w.code} · {w.name}</Link>))}</nav>}
      <div className="grid gap-6 xl:grid-cols-3">
        <div className="flex min-w-0 flex-col gap-6 xl:col-span-2">
          {!wh ? <Card><EmptyState title="Zatiaľ žiadny sklad" text={manage ? "Založte prvý sklad." : "Sklad zakladá skladník alebo vlastník firmy."} /></Card> : <>
            <Card title={wh.name} actions={<Badge tone="info">{WAREHOUSE_KIND[wh.kind]}</Badge>}>
              <Dl items={[["Adresa", wh.address], ["GPS", wh.gps_lat !== null && <a key="g" className="text-accent-700" target="_blank" rel="noreferrer" href={`https://www.openstreetmap.org/?mlat=${wh.gps_lat}&mlon=${wh.gps_lng}#map=17/${wh.gps_lat}/${wh.gps_lng}`}>{wh.gps_lat}, {wh.gps_lng}</a>],
                ["Zodpovedný skladník", wh.keeper_name], ["Položky", wh.item_count], ["Hodnota zásob", formatMoney(wh.stock_value, wh.currency)]]} />
              {manage && <details className="mt-4"><summary className="cursor-pointer text-sm font-semibold text-accent-700">Upraviť sklad</summary><div className="mt-3"><WarehouseForm key={wh.id + wh.version} warehouse={wh} people={people} projects={projects} /></div></details>}
            </Card>
            <Card title={`Pozície (${mine.length})`} actions={mine.length > 0 && <Link className="text-sm font-semibold text-accent-700" href={`/stock/labels?target=locations&wh=${wh.id}`}>Tlačiť QR pozícií</Link>}>
              {mine.length === 0 ? <EmptyState title="Žiadne pozície" text="Pozícia je napríklad regál a polica. Každá dostane vlastný QR kód." /> : (
                <Table head={["Pozícia", "!Zóna", "Regál", "+>Položky", ""]} min={520}>{mine.map((l) => (
                  <tr key={l.id} className={l.id === sp.loc ? "bg-accent-50" : undefined}><Td className="font-medium">{l.code}{l.note && <span className="block text-xs font-normal text-slate-500">{l.note}</span>}</Td><Td>{l.zone_name ?? "—"}</Td><Td>{l.rack ?? "—"}</Td><Td r>{l.item_count}</Td>
                    <Td>{manage && <details className="text-sm" ><summary className="cursor-pointer text-accent-700">Upraviť</summary><div className="mt-2 flex flex-col gap-3"><LocationForm key={l.version} warehouseId={wh.id} zones={zones} location={l} />
                      {l.item_count === 0 && <ActionButton action={archiveLocation} fields={{ location_id: l.id, version: l.version }} variant="ghost" confirm="Zrušiť pozíciu?">Zrušiť pozíciu</ActionButton>}</div></details>}</Td></tr>))}</Table>
              )}
            </Card>
          </>}
        </div>
        {manage && <div className="flex flex-col gap-6">
          {wh && <><ActionCard title="Nová pozícia"><LocationForm warehouseId={wh.id} zones={zones} /></ActionCard>
            <Card title="Zóny"><ul className="mb-4 text-sm">{zones.filter((z) => z.warehouse_id === wh.id).map((z) => <li key={z.id} className="py-1"><strong>{z.code}</strong> · {z.name}</li>)}</ul><ZoneForm warehouseId={wh.id} /></Card></>}
          <ActionCard title="Nový sklad"><WarehouseForm people={people} projects={projects} /></ActionCard>
        </div>}
      </div>
    </>
  );
}
