import type { Metadata } from "next";
import { api } from "@/lib/api";
import { can } from "@/lib/permissions";
import { formatDate, formatDuration, formatNumber } from "@/lib/i18n";
import type { KmRow, Trip } from "@/lib/types-fleet";
import { Table, Td } from "@/components/data-table";
import { Card } from "@/components/ui";
import { ActionCard } from "@/components/action-card";
import { employeeOptions, fleetAccess, period, projectOptions, vehicleOptions } from "../data";
import { Filters, FPeriod, FSelect } from "../filters";
import { TripForm } from "../forms";
import { TripTable } from "../trip-table";

export const metadata: Metadata = { title: "Kniha jázd" };
const GROUPS = { day: "po dňoch", week: "po týždňoch", month: "po mesiacoch" };

export default async function TripsPage({ searchParams }: { searchParams: Promise<Record<string, string | undefined>> }) {
  const { membership, orgId, manage } = await fleetAccess("fleet.location.read.all", "fleet.location.read.assigned");
  const sp = await searchParams;
  const { from, to } = period(sp);
  const group = sp.group && sp.group in GROUPS ? sp.group : "week";
  const base = { date_from: from, date_to: to, vehicle_id: sp.vehicle, project_id: sp.project };
  const [trips, km, vehicles, projects, employees] = await Promise.all([
    api<Trip[]>(`/organizations/${orgId}/fleet/trips`, { query: { ...base, driver_id: sp.driver } }),
    api<KmRow[]>(`/organizations/${orgId}/fleet/km-report`, { query: { ...base, group } }),
    vehicleOptions(orgId), projectOptions(orgId), employeeOptions(orgId, can(membership, "employees.read")),
  ]);
  const exp = new URLSearchParams(Object.entries({ ...base, group }).filter(([, v]) => v) as [string, string][]);
  return (
    <>
      <Filters><FPeriod from={from} to={to} /><FSelect name="vehicle" label="Vozidlo" value={sp.vehicle} options={vehicles} all="všetky" /><FSelect name="project" label="Stavba" value={sp.project} options={projects} all="všetky" />
        {employees.length > 0 && <FSelect name="driver" label="Vodič" value={sp.driver} options={employees} all="všetci" />}<FSelect name="group" label="Prehľad km" value={group} options={GROUPS} /></Filters>
      <div className="flex flex-col gap-6">
        <Card title={`Jazdy (${trips.length})`}><TripTable trips={trips} />{trips.length === 200 && <p className="mt-2 text-xs text-slate-500">Zobrazených je posledných 200 jázd, zúžte obdobie.</p>}</Card>
        <Card title={`Kilometre ${GROUPS[group as keyof typeof GROUPS]}`} actions={<a className="text-sm font-semibold text-accent-700" href={`/fleet/trips/export?${exp}`}>Stiahnuť CSV</a>}>
          {km.length === 0 ? <p className="text-sm text-slate-500">Bez jázd.</p> : (
            <Table head={["Od", "Vozidlo", "+>Jazdy", "+>Km", ">GPS", ">Tachometer", ">Podľa vodiča", ">Čas jazdy"]} title={1}>
              {km.map((r) => <tr key={`${r.period}-${r.vehicle_id}`}><Td>{formatDate(r.period)}</Td><Td>{r.vehicle_code} · {r.vehicle_name}</Td><Td r>{r.trips}</Td><Td r className="font-medium">{formatNumber(r.km, 1)}</Td><Td r>{formatNumber(r.gps_km, 1)}</Td><Td r>{formatNumber(r.odometer_km, 1)}</Td><Td r>{formatNumber(r.reported_km, 1)}</Td><Td r>{formatDuration(r.duration_seconds)}</Td></tr>)}
            </Table>
          )}
        </Card>
        {manage && <ActionCard title="Zapísať jazdu ručne" className="max-w-2xl"><TripForm vehicles={vehicles} projects={projects} /></ActionCard>}
      </div>
    </>
  );
}
