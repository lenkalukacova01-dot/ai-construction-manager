import type { Metadata } from "next";
import Link from "next/link";
import { api } from "@/lib/api";
import { formatDate, formatMoney, formatNumber } from "@/lib/i18n";
import { sumMoney } from "@/lib/money";
import { KIND_LABEL, type Movement, type MovementKind } from "@/lib/types-stock";
import type { Vehicle } from "@/lib/types-fleet";
import { Stat, Table, Td } from "@/components/data-table";
import { Card, EmptyState } from "@/components/ui";
import { period } from "../fleet/data";
import { Filters, FPeriod, FSelect } from "../fleet/filters";
import { peopleOptions, projOptions, stockAccess, stockOptions, warehouses, whOptions } from "./data";
import { MovesTable } from "./moves-table";

export const metadata: Metadata = { title: "Sklad" };

type Dashboard = {
  warehouses: { id: string; code: string; name: string; kind: string; currency: string; value: string; items: number }[];
  flows: { kind: MovementKind; currency: string; count: number; value_in: string | null; value_out: string | null }[];
  months: { month: string; currency: string; received: string | null; issued: string | null }[];
  projects: { project_id: string; project: string | null; currency: string; value: string }[];
  inventory: { shortage_value: string; surplus_value: string; differences: number };
  item_count: number; warehouse_count: number; below_minimum: number; inventories_waiting: number; requests_waiting: number;
};

export default async function StockPage({ searchParams }: { searchParams: Promise<Record<string, string | undefined>> }) {
  const { orgId } = await stockAccess();
  const sp = await searchParams;
  const { from, to } = period(sp);
  const common = { date_from: from, date_to: to, warehouse_id: sp.wh, project_id: sp.project, person_id: sp.person, vehicle_id: sp.vehicle };
  const [d, moves, whs, opts, vehicles] = await Promise.all([
    api<Dashboard>(`/organizations/${orgId}/stock/dashboard`, { query: { ...common, category: sp.category } }),
    api<Movement[]>(`/organizations/${orgId}/stock-movements`, { query: { ...common, limit: "10" } }),
    warehouses(orgId), stockOptions(orgId), api<Vehicle[]>(`/organizations/${orgId}/fleet/vehicles`).catch(() => []),
  ]);
  const cur = d.warehouses[0]?.currency ?? "EUR";
  const main = d.warehouses.filter((w) => w.currency === cur);
  const flow = (kinds: MovementKind[], dir: "value_in" | "value_out") => sumMoney(d.flows.filter((f) => kinds.includes(f.kind) && f.currency === cur).map((f) => f[dir] ?? "0"));
  const count = (k: MovementKind) => d.flows.filter((f) => f.kind === k).reduce((s, f) => s + f.count, 0);
  return (
    <>
      <Filters><FPeriod from={from} to={to} /><FSelect name="wh" label="Sklad" value={sp.wh} options={whOptions(whs)} all="všetky" /><FSelect name="project" label="Stavba" value={sp.project} options={projOptions(opts)} all="všetky" />
        <FSelect name="category" label="Kategória" value={sp.category} options={opts.categories.map((c) => ({ id: c, label: c }))} all="všetky" /><FSelect name="person" label="Osoba" value={sp.person} options={peopleOptions(opts)} all="všetky" />
        {vehicles.length > 0 && <FSelect name="vehicle" label="Vozidlo" value={sp.vehicle} options={vehicles.map((v) => ({ id: v.id, label: `${v.code} · ${v.name}` }))} all="všetky" />}</Filters>
      <div className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="Hodnota zásob" value={formatMoney(sumMoney(main.map((w) => w.value)), cur)} note="aktuálny stav" />
        <Stat label="Položky v katalógu" value={d.item_count} note={`${d.warehouse_count} skladov`} />
        <Stat label="Pod minimom" value={d.below_minimum} tone={d.below_minimum ? "warn" : "ok"} note={<Link className="text-accent-700" href="/stock/alerts">upozornenia a nákup</Link>} />
        <Stat label="Čaká na schválenie" value={d.requests_waiting + d.inventories_waiting} tone={d.requests_waiting + d.inventories_waiting ? "warn" : undefined} note={<><Link className="text-accent-700" href="/stock/approvals">pohyby {d.requests_waiting}</Link> · <Link className="text-accent-700" href="/stock/inventories">inventúry {d.inventories_waiting}</Link></>} />
        <Stat label="Príjem za obdobie" value={formatMoney(flow(["receipt"], "value_in"), cur)} note={`${count("receipt")} príjemiek`} />
        <Stat label="Výdaj na stavby" value={formatMoney(flow(["issue"], "value_out"), cur)} note={`vrátené ${formatMoney(flow(["return"], "value_in"), cur)}`} />
        <Stat label="Manko z inventúr" value={formatMoney(d.inventory.shortage_value, cur)} tone={Number(d.inventory.shortage_value) ? "crit" : undefined} note={`${d.inventory.differences} rozdielov`} />
        <Stat label="Prebytok z inventúr" value={formatMoney(d.inventory.surplus_value, cur)} />
      </div>
      <div className="mb-6 grid gap-6 xl:grid-cols-2">
        <Card title="Sklady">{d.warehouses.length === 0 ? <EmptyState title="Zatiaľ žiadny sklad" text="Sklad sa zakladá v časti Sklady a pozície." /> :
          <Table head={["Sklad", ">Položky", ">Hodnota"]} min={360}>{d.warehouses.map((w) => <tr key={w.id}><Td><Link className="font-medium text-accent-700" href={`/stock/items?wh=${w.id}`}>{w.code} · {w.name}</Link></Td><Td r>{w.items}</Td><Td r>{formatMoney(w.value, w.currency)}</Td></tr>)}</Table>}</Card>
        <Card title="Materiál podľa stavieb">{d.projects.length === 0 ? <p className="text-sm text-slate-500">V období sa na stavby nič nevydalo.</p> :
          <Table head={["Stavba", ">Náklad"]} min={320}>{d.projects.map((p) => <tr key={p.project_id + p.currency}><Td>{p.project}</Td><Td r>{formatMoney(p.value, p.currency)}</Td></tr>)}</Table>}</Card>
        {d.months.length > 1 && <Card title="Príjem a výdaj po mesiacoch"><Table head={["Mesiac", ">Príjem", ">Výdaj"]} min={320}>{d.months.map((m) => <tr key={m.month + m.currency}><Td>{formatDate(m.month).replace(/^\d+\.\s*/, "")}</Td><Td r>{formatMoney(m.received ?? "0", m.currency)}</Td><Td r>{formatMoney(m.issued ?? "0", m.currency)}</Td></tr>)}</Table></Card>}
      </div>
      <Card title="Posledné pohyby" actions={<Link className="text-sm font-semibold text-accent-700" href="/stock/movements">Všetky pohyby ({formatNumber(d.flows.reduce((s, f) => s + f.count, 0))} za obdobie)</Link>}><MovesTable moves={moves} /></Card>
      <p className="mt-3 text-xs text-slate-500">Druhy pohybov: {Object.values(KIND_LABEL).join(", ")}. Hodnota zásob je v obstarávacích cenách váženým priemerom.</p>
    </>
  );
}
