import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { api } from "@/lib/api";
import { can } from "@/lib/permissions";
import { formatDate, formatMoney, formatNumber, formatPct } from "@/lib/i18n";
import type { Catalog } from "@/lib/types-stock";
import { ActionButton } from "@/components/action-button";
import { Stat, Table, Td } from "@/components/data-table";
import { Card } from "@/components/ui";
import { ActionCard } from "@/components/action-card";
import { archiveNeed, confirmReceipt } from "../../../stock/actions";
import { NeedForm } from "../../../stock/forms";
import { loadProject } from "../context";

export const metadata: Metadata = { title: "Doprava a materiál" };
type Logistics = {
  currency: string; transport_cost: string; machinery_cost: string; material_cost: string; total_cost: string;
  vehicles: { id: string; code: string; name: string; machine: boolean; amount: string | null; km: string; trips: number; hours: string }[];
  materials: { material_id: string; code: string; name: string; unit: string; issued: string | null; returned: string; amount: string }[];
  waiting: { id: string; doc_no: string; movement_date: string; name: string; unit: string; quantity: string; can_confirm: boolean }[];
};
type Need = { id: string; material_id: string; code: string; name: string; unit: string; activity_name: string | null; quantity: string; needed_on: string | null; note: string | null; version: number; issued: string; on_stock: string };

export default async function LogisticsPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const { may, membership } = await loadProject(id);
  if (!may("cost.read")) notFound();
  const stock = can(membership, "stock.read"), plan = stock && may("stock.issue");
  const [d, needs, catalog, schedule] = await Promise.all([
    api<Logistics>(`/projects/${id}/logistics`), stock ? api<Need[]>(`/projects/${id}/material-needs`) : [], plan ? api<Catalog>(`/organizations/${membership.organization_id}/stock/catalog`) : null,
    plan ? api<{ activities: { id: string; code: string | null; name: string }[] }>(`/projects/${id}/schedule`).catch(() => ({ activities: [] })) : null,
  ]);
  const share = (v: string) => (Number(d.total_cost) > 0 ? `${formatPct((Number(v) / Number(d.total_cost)) * 100)} nákladov stavby` : undefined);
  return (
    <div className="flex flex-col gap-6">
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4"><Stat label="Doprava" value={formatMoney(d.transport_cost, d.currency)} note={share(d.transport_cost)} /><Stat label="Mechanizácia" value={formatMoney(d.machinery_cost, d.currency)} note={share(d.machinery_cost)} />
        <Stat label="Materiál zo skladu" value={formatMoney(d.material_cost, d.currency)} note={share(d.material_cost)} /><Stat label="Všetky náklady stavby" value={formatMoney(d.total_cost, d.currency)} note={<Link className="text-accent-700" href={`/projects/${id}/costs`}>zobraziť náklady</Link>} /></div>
      {d.waiting.length > 0 && <Card title={`Materiál čaká na potvrdenie prevzatia (${d.waiting.length})`}><ul className="divide-y divide-slate-100 text-sm">{d.waiting.map((w) => <li key={w.id} className="flex flex-wrap items-center gap-3 py-2"><span className="flex-1">{w.name}, {formatNumber(w.quantity)} {w.unit} <span className="text-slate-500">({w.doc_no}, {formatDate(w.movement_date)})</span></span>{w.can_confirm && <ActionButton action={confirmReceipt} fields={{ movement_id: w.id }}>Potvrdiť prevzatie</ActionButton>}</li>)}</ul></Card>}
      <div className="grid gap-6 xl:grid-cols-2">
        <Card className="min-w-0" title="Vozidlá a stroje">{d.vehicles.length === 0 ? <p className="text-sm text-slate-500">Na stavbe zatiaľ nie sú jazdy ani práca strojov.</p> : <Table head={["Vozidlo", ">Jazdy", "+>Km", ">Hodiny", "!>Náklad"]} min={420}>{d.vehicles.map((v) => <tr key={v.id}><Td>{v.code} · {v.name}</Td><Td r>{v.trips}</Td><Td r>{formatNumber(v.km, 1)}</Td><Td r>{formatNumber(v.hours, 1)}</Td><Td r>{formatMoney(v.amount ?? "0", d.currency)}</Td></tr>)}</Table>}</Card>
        <Card className="min-w-0" title="Materiál zo skladu">{d.materials.length === 0 ? <p className="text-sm text-slate-500">Na stavbu sa zatiaľ nič nevydalo.</p> : <Table head={["Položka", ">Vydané", ">Vrátené", "!>Náklad"]} min={420}>{d.materials.map((m) => <tr key={m.material_id}><Td>{stock ? <Link className="text-accent-700" href={`/stock/items/${m.material_id}`}>{m.code} · {m.name}</Link> : `${m.code ?? ""} ${m.name ?? "Materiál"}`}</Td><Td r>{formatNumber(m.issued ?? 0)} {m.unit}</Td><Td r>{formatNumber(m.returned)}</Td><Td r>{formatMoney(m.amount, d.currency)}</Td></tr>)}</Table>}</Card>
      </div>
      {stock && <div className="grid gap-6 xl:grid-cols-3">
        <Card className="min-w-0 xl:col-span-2" title="Plánovaná potreba materiálu">{needs.length === 0 ? <p className="text-sm text-slate-500">Bez plánu. Potreba podľa harmonogramu vstupuje do návrhu nákupu.</p> : <Table head={["Položka", "+Potrebné", "Činnosť", "+>Plán", ">Vydané", ">Na sklade", ""]} min={620}>{needs.map((n) => (
          <tr key={n.id}><Td>{n.code} · {n.name}</Td><Td className="whitespace-nowrap">{n.needed_on ? formatDate(n.needed_on) : "—"}</Td><Td>{n.activity_name ?? "—"}</Td><Td r>{formatNumber(n.quantity)} {n.unit}</Td><Td r>{formatNumber(n.issued)}</Td><Td r className={Number(n.on_stock) < Number(n.quantity) - Number(n.issued) ? "text-crit-600" : undefined}>{formatNumber(n.on_stock)}</Td><Td>{plan && <ActionButton action={archiveNeed} fields={{ need_id: n.id, version: n.version }} variant="ghost">Zrušiť</ActionButton>}</Td></tr>))}</Table>}</Card>
        {plan && catalog && <ActionCard title="Naplánovať potrebu"><NeedForm projectId={id} materials={catalog.materials.map((m) => ({ id: m.id, label: `${m.code} · ${m.name}` }))} activities={(schedule?.activities ?? []).map((a) => ({ id: a.id, label: `${a.code ? a.code + " " : ""}${a.name}` }))} /></ActionCard>}
      </div>}
    </div>
  );
}
