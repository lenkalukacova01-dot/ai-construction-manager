import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import { UUID } from "@/lib/form-data";
import { formatDate, formatMoney, formatNumber } from "@/lib/i18n";
import type { Supplier } from "@/lib/types-procurement";
import { ITEM_TYPE, type Catalog, type Holder, type Material, type Movement, type Place, type StockFile } from "@/lib/types-stock";
import { ActionButton } from "@/components/action-button";
import { Dl, Table, Td } from "@/components/data-table";
import { Badge, Card, EmptyState } from "@/components/ui";
import { ActionCard } from "@/components/action-card";
import { archiveStockFile } from "../../actions";
import { locations, projOptions, stockAccess, stockOptions } from "../../data";
import { MaterialForm, StockFileUpload, WebOperation } from "../../forms";
import { MovesTable } from "../../moves-table";

export const metadata: Metadata = { title: "Karta položky" };

export default async function ItemPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!UUID.test(id)) notFound();
  const { orgId, manage } = await stockAccess();
  const m = await api<Material>(`/materials/${id}`).catch((e) => { if (e instanceof ApiError && e.status === 404) notFound(); throw e; });
  const [where, moves, files, catalog, opts, label, locs, suppliers] = await Promise.all([
    api<{ places: Place[]; holders: Holder[] }>(`/materials/${id}/places`), api<Movement[]>(`/organizations/${orgId}/stock-movements`, { query: { material_id: id, limit: "100" } }), api<StockFile[]>(`/materials/${id}/files`),
    api<Catalog>(`/organizations/${orgId}/stock/catalog`), stockOptions(orgId), api<{ items: { qr: string | null }[] }>(`/organizations/${orgId}/stock/labels`, { method: "POST", body: { ids: [id] } }),
    manage ? locations(orgId) : [], manage ? api<Supplier[]>(`/organizations/${orgId}/suppliers`).catch(() => []) : [],
  ]);
  const project = opts.projects.find((p) => p.id === m.project_id);
  const entry = catalog.materials.find((x) => x.id === id);
  const qr = label.items[0]?.qr;
  return (
    <div className="grid gap-6 xl:grid-cols-3">
      <div className="flex min-w-0 flex-col gap-6 xl:col-span-2">
        <Card title={<>{m.name} {!m.is_active && <Badge>vyradené</Badge>} {m.below_minimum && <Badge tone="warn">pod minimom</Badge>}</>} actions={<span className="text-lg font-bold tabular-nums">{formatNumber(m.total_quantity)} {m.unit}</span>}>
          <div className="flex flex-col gap-5 sm:flex-row">
            {m.photo_id && (
              // eslint-disable-next-line @next/next/no-img-element -- podpísaný odkaz cez overenú trasu
              <img src={`/stock/files/${m.photo_id}`} alt={`Fotografia: ${m.name}`} className="h-44 w-44 shrink-0 rounded-lg object-cover" />
            )}
            <div className="flex-1"><Dl items={[
              ["Kód", m.code], ["Katalógové číslo", m.catalog_number], ["Druh", ITEM_TYPE[m.item_type]], ["Kategória", m.category], ["Výrobca", m.manufacturer], ["Výrobné číslo", m.serial_number], ["Minimum", `${formatNumber(m.min_quantity)} ${m.unit}`],
              ["Hodnota zásoby", formatMoney(m.total_value)], ["Nákupná cena", m.purchase_price && formatMoney(m.purchase_price)], ["Dodávateľ", m.supplier_name], ["Určené pre stavbu", project && `${project.project_number} · ${project.name}`],
              ["Posledný pohyb", moves[0] && formatDate(moves[0].movement_date)], ["Schvaľovanie", m.requires_approval ? "vždy" : "podľa pravidiel"],
            ]} /></div>
          </div>
          {m.technical_params && <p className="mt-4 whitespace-pre-line text-sm"><strong>Technické parametre: </strong>{m.technical_params}</p>}
          {m.note && <p className="mt-2 text-sm text-slate-600">{m.note}</p>}
        </Card>
        <Card title="Kde sa nachádza">
          {where.places.length + where.holders.length === 0 ? <EmptyState title="Nikde nie je na sklade" text="Položka sa tu objaví po prvom príjme." /> : (
            <Table head={["Sklad", "Pozícia", ">Množstvo"]} min={340}>
              {where.places.filter((p) => p.warehouse_kind !== "custody").map((p) => <tr key={p.warehouse_id + p.location_id}><Td>{p.warehouse_code} · {p.warehouse_name}</Td><Td>{p.location_code ?? <span className="text-warn-600">bez pozície</span>}</Td><Td r>{formatNumber(p.quantity)} {m.unit}</Td></tr>)}
              {where.holders.map((h) => <tr key={h.employee_id}><Td>Vypožičané</Td><Td>{h.name ?? "—"}, od {formatDate(h.since)}</Td><Td r>{formatNumber(h.quantity)} {m.unit}</Td></tr>)}
            </Table>
          )}
        </Card>
        <Card title="História pohybov"><MovesTable moves={moves} item={false} /></Card>
      </div>
      <div className="flex flex-col gap-6">
        {entry && catalog.warehouses.length > 0 && <ActionCard title="Zapísať pohyb"><WebOperation catalog={catalog} material={entry} /></ActionCard>}
        {qr && <Card title="QR kód" actions={<Link className="text-sm font-semibold text-accent-700" href={`/stock/labels?ids=${id}`}>Tlačiť etiketu</Link>}>
          {/* eslint-disable-next-line @next/next/no-img-element -- vygenerovaný SVG obrázok */}
          <img src={qr} alt={`QR kód položky ${m.code}`} className="mx-auto h-44 w-44 bg-white" />
          <p className="mt-2 text-center text-xs text-slate-500">Kód obsahuje iba náhodný identifikátor. Pri premenovaní ani presune sa nemení.</p>
        </Card>}
        <Card title="Fotografie a dokumenty" actions={manage && <span className="flex gap-3"><StockFileUpload materialId={id} kind="photo" label="+ Fotka" /><StockFileUpload materialId={id} kind="document" label="+ Dokument" /></span>}>
          {files.length === 0 ? <p className="text-sm text-slate-500">Zatiaľ bez súborov.</p> : <ul className="divide-y divide-slate-100 text-sm">{files.map((f) => (
            <li key={f.id} className="flex items-center gap-3 py-2"><a className="min-w-0 flex-1 truncate text-accent-700" href={`/stock/files/${f.id}`} target="_blank" rel="noreferrer">{f.title ?? f.file_name}</a>
              {manage && <ActionButton action={archiveStockFile} fields={{ file_id: f.id }} variant="ghost" confirm="Odstrániť súbor z karty?">Odstrániť</ActionButton>}</li>))}</ul>}
        </Card>
        {manage && <Card title="Upraviť kartu"><MaterialForm key={m.version} material={m} categories={opts.categories} projects={projOptions(opts)} suppliers={suppliers.filter((s) => s.is_active || s.id === m.supplier_id).map((s) => ({ id: s.id, label: s.name }))}
          locations={locs.map((l) => ({ id: l.id, label: `${l.warehouse_code} / ${l.code}` }))} /></Card>}
      </div>
    </div>
  );
}
