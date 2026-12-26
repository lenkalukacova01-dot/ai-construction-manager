import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import { UUID } from "@/lib/form-data";
import { can } from "@/lib/permissions";
import { formatDate, formatDateTime, formatMoney, formatNumber } from "@/lib/i18n";
import { CATEGORY, FUEL, OWNERSHIP, TECH, TECH_TONE, type Economy, type Fault, type FleetCost, type Fuel, type FuelLevel, type Maintenance, type Trip, type VehicleDetail, type WorkLog } from "@/lib/types-fleet";
import { ActionButton } from "@/components/action-button";
import { Dl, Stat, Table, Td } from "@/components/data-table";
import { Badge, Card, cx } from "@/components/ui";
import { ActionCard } from "@/components/action-card";
import { archiveFleetFile, archiveWork, setVehicleActive } from "../actions";
import { employeeOptions, fleetAccess, projectOptions } from "../data";
import { FleetFileUpload } from "../file-upload";
import { AssignForm, CostForm, FaultForm, FuelForm, MaintenanceForm, TripForm, VehicleForm, WorkForm } from "../forms";
import { FuelChart } from "../fuel-chart";
import { CostTable, FaultList, FuelTable, MaintenanceTable } from "../lists";
import { TripTable } from "../trip-table";

export const metadata: Metadata = { title: "Karta vozidla" };

export default async function VehiclePage({ params, searchParams }: { params: Promise<{ id: string }>; searchParams: Promise<{ tab?: string }> }) {
  const { id } = await params;
  if (!UUID.test(id)) notFound();
  const { membership, orgId, manage } = await fleetAccess();
  let v: VehicleDetail;
  try {
    v = await api<VehicleDetail>(`/fleet/vehicles/${id}`);
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) notFound();
    throw e;
  }
  const write = manage || v.is_own;
  const tabs = [["card", "Karta"], ...(v.can_locate || v.is_own ? [["trips", "Jazdy"]] : []), ...(v.can_cost || v.is_own ? [["fuel", "Palivo"]] : []), ["service", "Servis a poruchy"], ["work", "Motohodiny"],
    ...(v.can_cost ? [["costs", "Náklady"]] : []), ["files", `Súbory (${v.files.length})`]] as [string, string][];
  const wanted = (await searchParams).tab;
  const tab = tabs.some(([k]) => k === wanted) ? wanted! : "card";
  const [projects, employees] = await Promise.all([projectOptions(orgId), employeeOptions(orgId, manage && can(membership, "employees.read"))]);
  const q = { vehicle_id: id };
  return (
    <>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <Link href="/fleet/vehicles" className="text-sm text-accent-700">← Vozidlá</Link><h2 className="text-xl font-bold text-slate-900">{v.code} · {v.name}</h2>
        <Badge tone={TECH_TONE[v.tech_state]}>{TECH[v.tech_state]}</Badge>{!v.is_active && <Badge>Vyradené</Badge>}{v.can_locate && <Link href={`/fleet/map?v=${id}`} className="ml-auto text-sm font-semibold text-accent-700">Na mape</Link>}
      </div>
      <nav aria-label="Časti karty vozidla" className="mb-5 flex flex-wrap gap-2">{tabs.map(([k, l]) => <Link key={k} href={`?tab=${k}`} aria-current={k === tab ? "page" : undefined} className={cx("rounded-full px-3 py-1.5 text-sm", k === tab ? "bg-accent-600 text-on-accent" : "bg-slate-100 text-slate-700 hover:bg-slate-200")}>{l}</Link>)}</nav>
      {tab === "card" && <CardTab v={v} manage={manage} projects={projects} employees={employees} />}
      {tab === "trips" && <Two main={<Card title="Jazdy za 90 dní"><TripTable vehicle={false} trips={await api<Trip[]>(`/organizations/${orgId}/fleet/trips`, { query: { ...q, date_from: ago(90) } })} /></Card>} side={write && <ActionCard title="Zapísať jazdu"><TripForm vehicleId={id} projects={projects} /></ActionCard>} />}
      {tab === "fuel" && <Two main={<><Card title="Tankovania"><FuelTable vehicle={false} rows={await api<Fuel[]>(`/organizations/${orgId}/fleet/fuel`, { query: q })} manage={manage} upload={write} /></Card>
        {v.can_locate && <Card title="Hladina paliva zo senzora (14 dní)"><FuelChart tank={v.tank_liters} level={await api<FuelLevel>(`/fleet/vehicles/${id}/fuel-level`)} /></Card>}</>} side={write && <ActionCard title="Zapísať tankovanie"><FuelForm vehicleId={id} projects={projects} /></ActionCard>} />}
      {tab === "service" && <ServiceTab id={id} orgId={orgId} manage={manage} projects={projects} />}
      {tab === "work" && <WorkTab id={id} orgId={orgId} projects={projects} employees={employees} />}
      {tab === "costs" && <CostsTab id={id} orgId={orgId} manage={manage} projects={projects} all={can(membership, "fleet.costs.read.all")} />}
      {tab === "files" && (
        <Card title="Fotografie a dokumenty" actions={write && <span className="flex gap-4"><FleetFileUpload vehicleId={id} kind="photo" label="+ Fotka" /><FleetFileUpload vehicleId={id} kind="document" label="+ Dokument" /></span>}>
          {v.files.length === 0 ? <p className="text-sm text-slate-500">Zatiaľ bez súborov.</p> : (
            <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">{v.files.map((f) => (
              <li key={f.id} className="flex flex-col gap-2 rounded-lg border border-slate-200 p-3 text-sm">
                {/* eslint-disable-next-line @next/next/no-img-element -- krátkodobý podpísaný odkaz, optimalizácia netreba */}
                {f.mime_type.startsWith("image/") && f.mime_type !== "image/heic" && <img src={`/fleet/files/${f.id}`} alt={f.title ?? f.file_name} loading="lazy" className="h-40 w-full rounded object-cover" />}
                <a href={`/fleet/files/${f.id}`} target="_blank" className="break-all font-medium text-accent-700">{f.title ?? f.file_name}</a><span className="text-xs text-slate-500">{formatDateTime(f.created_at)}</span>
                {manage && <ActionButton action={archiveFleetFile} variant="ghost" fields={{ file_id: f.id }} confirm="Odstrániť súbor z karty?">Odstrániť</ActionButton>}
              </li>))}</ul>)}
        </Card>
      )}
    </>
  );
}

const ago = (days: number) => new Date(Date.now() - days * 86_400_000).toISOString().slice(0, 10);
const Two = ({ main, side }: { main: React.ReactNode; side: React.ReactNode }) => <div className="grid gap-6 xl:grid-cols-3"><div className="flex min-w-0 flex-col gap-6 xl:col-span-2">{main}</div><div className="flex flex-col gap-6">{side}</div></div>;
type Opt = { id: string; label: string }[];

function CardTab({ v, manage, projects, employees }: { v: VehicleDetail; manage: boolean; projects: Opt; employees: Opt }) {
  return (
    <Two main={<>
      <Card title="Údaje"><Dl items={[["Kategória", CATEGORY[v.category]], ["Výrobca a model", [v.manufacturer, v.model, v.year].filter(Boolean).join(" ") || "—"], ["EČV", v.plate], ["Výrobné číslo", v.serial_number], ["VIN", v.vin], ["Palivo", FUEL[v.fuel_type]],
        ["Nádrž", v.tank_liters && `${formatNumber(v.tank_liters)} l`], ["Bežná spotreba", v.avg_consumption_km ? `${formatNumber(v.avg_consumption_km)} l/100 km` : v.avg_consumption_hour ? `${formatNumber(v.avg_consumption_hour)} l/mth` : "—"], ["Stav km", formatNumber(v.odometer_km, 1)], ["Motohodiny", formatNumber(v.engine_hours, 1)],
        ["Vlastníctvo", OWNERSHIP[v.ownership]], ["Zodpovedná osoba", v.responsible_name], ["Vodič", v.driver_name], ["Stavba", v.project_number ? `${v.project_number} · ${v.project_name}` : "—"], ["Stanovisko", v.location_text],
        ...(v.purchase_price ? [["Obstarávacia cena", formatMoney(v.purchase_price, v.currency)] as [string, string]] : []), ["Obstarané", formatDate(v.purchase_date)], ["Poznámka", v.note]]} /></Card>
      <Card title="História pridelení">{v.assignments.length === 0 ? <p className="text-sm text-slate-500">Vozidlo zatiaľ nebolo pridelené.</p> : <Table head={["Od", "Do", "!Stavba", "!Vodič", "Poznámka"]} min={560}>{v.assignments.map((x) => <tr key={x.id}><Td>{formatDateTime(x.valid_from)}</Td><Td>{x.valid_to ? formatDateTime(x.valid_to) : "trvá"}</Td><Td>{x.project_number ? `${x.project_number} · ${x.project_name}` : "—"}</Td><Td>{x.driver_name ?? "—"}</Td><Td>{x.note ?? ""}</Td></tr>)}</Table>}</Card>
      {manage && <Card title="Upraviť kartu"><details><summary className="cursor-pointer text-sm font-semibold text-accent-700">Zobraziť formulár</summary><div className="mt-4"><VehicleForm employees={employees} v={v} /></div></details></Card>}
    </>} side={manage && <>
      <ActionCard title="Prideliť stavbe a vodičovi"><AssignForm vehicleId={v.id} projects={projects} employees={employees} projectId={v.project_id} driverId={v.driver_employee_id} /></ActionCard>
      <ActionButton action={setVehicleActive} variant="secondary" fields={{ vehicle_id: v.id, version: v.version, active: String(!v.is_active) }} confirm={v.is_active ? "Vyradiť vozidlo z evidencie? História ostane zachovaná." : undefined}>{v.is_active ? "Vyradiť z evidencie" : "Vrátiť do evidencie"}</ActionButton>
    </>} />
  );
}
async function ServiceTab({ id, orgId, manage, projects }: { id: string; orgId: string; manage: boolean; projects: Opt }) {
  const [rows, faults] = await Promise.all([api<Maintenance[]>(`/organizations/${orgId}/fleet/maintenance`, { query: { vehicle_id: id } }), api<Fault[]>(`/organizations/${orgId}/fleet/faults`, { query: { vehicle_id: id } })]);
  return <Two main={<><Card title="Plán a servisná história"><MaintenanceTable vehicle={false} rows={rows} manage={manage} projects={projects} /></Card><Card title="Poruchy"><FaultList rows={faults} manage={manage} /></Card></>} side={<>{manage && <ActionCard title="Naplánovať termín"><MaintenanceForm vehicleId={id} /></ActionCard>}<ActionCard title="Nahlásiť poruchu"><FaultForm vehicleId={id} /></ActionCard></>} />;
}
async function WorkTab({ id, orgId, projects, employees }: { id: string; orgId: string; projects: Opt; employees: Opt }) {
  const rows = await api<WorkLog[]>(`/organizations/${orgId}/fleet/work-logs`, { query: { vehicle_id: id } });
  return <Two main={<Card title="Práca na stavbách">{rows.length === 0 ? <p className="text-sm text-slate-500">Zatiaľ bez zápisov.</p> : <Table head={["Dátum", "!Stavba", "Obsluha", "Práca", "+>Mth", ">Prestoje", ""]}>{rows.map((w) => <tr key={w.id}><Td>{formatDate(w.work_date)}</Td><Td>{w.project_number} · {w.project_name}</Td><Td>{w.operator_name ?? "—"}</Td><Td>{w.description ?? ""}</Td><Td r>{formatNumber(w.hours, 2)}</Td><Td r>{formatNumber(w.idle_hours, 2)}</Td>
    <Td><ActionButton action={archiveWork} variant="ghost" fields={{ log_id: w.id, version: w.version }} confirm="Zrušiť tento zápis?">Zrušiť</ActionButton></Td></tr>)}</Table>}</Card>} side={<ActionCard title="Zapísať motohodiny"><WorkForm vehicleId={id} projects={projects} employees={employees} /></ActionCard>} />;
}
async function CostsTab({ id, orgId, manage, projects, all }: { id: string; orgId: string; manage: boolean; projects: Opt; all: boolean }) {
  const q = { vehicle_id: id, date_from: ago(365) };
  const [costs, eco] = await Promise.all([api<FleetCost[]>(`/organizations/${orgId}/fleet/costs`, { query: q }), all ? api<Economy>(`/organizations/${orgId}/fleet/economics`, { query: q }) : null]);
  const e = eco?.vehicles[0];
  return <Two main={<>
    {e && <div className="grid grid-cols-2 gap-3 sm:grid-cols-4"><Stat label="Náklady za rok" value={formatMoney(e.total, e.currency)} /><Stat label="Cena za km" value={e.cost_per_km ? formatMoney(e.cost_per_km, e.currency) : "—"} note={`${formatNumber(e.km, 0)} km`} /><Stat label="Cena za motohodinu" value={e.cost_per_hour ? formatMoney(e.cost_per_hour, e.currency) : "—"} note={`${formatNumber(e.hours, 1)} mth`} /><Stat label="Využitie" value={e.utilization_pct ? `${formatNumber(e.utilization_pct, 0)} %` : "—"} /></div>}
    <Card title="Náklady za posledný rok"><CostTable vehicle={false} rows={costs} manage={manage} projects={projects} /></Card></>} side={manage && <ActionCard title="Nový náklad"><CostForm vehicleId={id} projects={projects} /></ActionCard>} />;
}
