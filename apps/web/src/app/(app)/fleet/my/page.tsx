import type { Metadata } from "next";
import { api } from "@/lib/api";
import { formatNumber } from "@/lib/i18n";
import { TECH, TECH_TONE, type Fuel, type FleetSettings, type Trip, type Vehicle } from "@/lib/types-fleet";
import { Badge, Card, EmptyState } from "@/components/ui";
import { fleetAccess, projectOptions } from "../data";
import { AckButton, FaultForm, FuelForm, TripForm } from "../forms";
import { FuelTable } from "../lists";
import { TripTable } from "../trip-table";

export const metadata: Metadata = { title: "Moje vozidlo" };
const DAYS = ["", "po", "ut", "st", "št", "pi", "so", "ne"];

export default async function MyVehiclePage() {
  const { orgId } = await fleetAccess("fleet.own");
  const [vehicles, s, trips, fuel, projects] = await Promise.all([
    api<Vehicle[]>(`/organizations/${orgId}/fleet/vehicles`, { query: { own: "true" } }), api<FleetSettings>(`/organizations/${orgId}/fleet/settings`),
    api<Trip[]>(`/organizations/${orgId}/fleet/trips`, { query: { own: "true", limit: "50" } }), api<Fuel[]>(`/organizations/${orgId}/fleet/fuel`, { query: { own: "true", limit: "20" } }), projectOptions(orgId),
  ]);
  const opts = vehicles.map((v) => ({ id: v.id, label: `${v.code} · ${v.name}` }));
  const one = opts.length === 1 ? opts[0].id : undefined;
  return (
    <div className="flex flex-col gap-6">
      {s.tracking_enabled && (
        <Card title="Ako firma spracúva polohu vozidla">
          <div className="flex flex-col gap-2 text-sm">
            <p><strong>Účel:</strong> {s.purpose}</p><p><strong>Právny základ:</strong> {s.legal_basis}</p>
            <p><strong>Kedy:</strong> {s.work_days.map((d) => DAYS[d]).join(", ")} od {s.work_from.slice(0, 5)} do {s.work_to.slice(0, 5)}. Mimo tohto času sa poloha neukladá{vehicles.some((v) => v.track_outside_hours) ? ", okrem strojov s ochranou proti krádeži" : ""}.</p>
            <p><strong>Uchovávanie:</strong> podrobné polohy {s.retention_days} dní, miesta jázd {s.trip_location_days} dní. Vidíte svoje jazdy, môžete ich doplniť a vaše údaje si stiahnete v časti Zabezpečenie účtu.</p>
            {s.acknowledged ? <p className="text-ok-600">Informáciu ste potvrdili.</p> : <AckButton />}
          </div>
        </Card>
      )}
      <Card title="Pridelené vozidlá">
        {vehicles.length === 0 ? <EmptyState title="Nemáte pridelené vozidlo" text="Vozidlo prideľuje správca vozového parku." /> : (
          <ul className="grid gap-3 sm:grid-cols-2">{vehicles.map((v) => <li key={v.id} className="rounded-lg border border-slate-200 p-3 text-sm"><div className="flex justify-between gap-2"><strong>{v.code} · {v.name}</strong><Badge tone={TECH_TONE[v.tech_state]}>{TECH[v.tech_state]}</Badge></div><p className="text-slate-500">{[v.plate, `${formatNumber(v.odometer_km, 0)} km`, v.project_number].filter(Boolean).join(" · ")}</p></li>)}</ul>
        )}
      </Card>
      {vehicles.length > 0 && <div className="grid gap-6 lg:grid-cols-3">
        <Card title="Tankovanie"><FuelForm vehicleId={one} vehicles={opts} projects={projects} /></Card><Card title="Jazda"><TripForm vehicleId={one} vehicles={opts} projects={projects} /></Card><Card title="Porucha"><FaultForm vehicleId={one} vehicles={opts} /></Card>
      </div>}
      <Card title="Moje jazdy za 30 dní"><TripTable trips={trips} /></Card>
      <Card title="Moje tankovania"><FuelTable rows={fuel} manage={false} upload /></Card>
    </div>
  );
}
