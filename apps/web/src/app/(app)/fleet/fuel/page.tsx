import type { Metadata } from "next";
import { api } from "@/lib/api";
import type { Fuel } from "@/lib/types-fleet";
import { Card } from "@/components/ui";
import { ActionCard } from "@/components/action-card";
import { fleetAccess, period, projectOptions, vehicleOptions } from "../data";
import { Filters, FPeriod, FSelect } from "../filters";
import { FuelForm } from "../forms";
import { FuelTable } from "../lists";

export const metadata: Metadata = { title: "Palivo" };

export default async function FuelPage({ searchParams }: { searchParams: Promise<Record<string, string | undefined>> }) {
  const { orgId, manage } = await fleetAccess("fleet.manage", "fleet.costs.read.all", "fleet.costs.read.assigned");
  const sp = await searchParams;
  const { from, to } = period(sp, 90);
  const [rows, vehicles, projects] = await Promise.all([api<Fuel[]>(`/organizations/${orgId}/fleet/fuel`, { query: { date_from: from, date_to: to, vehicle_id: sp.vehicle } }), vehicleOptions(orgId), projectOptions(orgId)]);
  return (
    <>
      <Filters><FPeriod from={from} to={to} /><FSelect name="vehicle" label="Vozidlo" value={sp.vehicle} options={vehicles} all="všetky" /></Filters>
      <div className="grid gap-6 xl:grid-cols-3">
        <Card title="Tankovania" className="xl:col-span-2"><FuelTable rows={rows} manage={manage} upload={manage} /></Card>
        {manage && <ActionCard title="Zapísať tankovanie"><FuelForm vehicles={vehicles} projects={projects} /></ActionCard>}
      </div>
    </>
  );
}
