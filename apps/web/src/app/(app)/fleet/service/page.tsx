import type { Metadata } from "next";
import { api } from "@/lib/api";
import type { Fault, Maintenance } from "@/lib/types-fleet";
import { Card } from "@/components/ui";
import { ActionCard } from "@/components/action-card";
import { fleetAccess, projectOptions, vehicleOptions } from "../data";
import { Filters, FSelect } from "../filters";
import { FaultForm, MaintenanceForm } from "../forms";
import { FaultList, MaintenanceTable } from "../lists";

export const metadata: Metadata = { title: "Servisný kalendár" };

export default async function ServicePage({ searchParams }: { searchParams: Promise<Record<string, string | undefined>> }) {
  const { orgId, manage } = await fleetAccess("fleet.read.all", "fleet.read.assigned");
  const sp = await searchParams;
  const status = sp.status === "done" ? "done" : "planned";
  const [rows, faults, vehicles, projects] = await Promise.all([
    api<Maintenance[]>(`/organizations/${orgId}/fleet/maintenance`, { query: { status, vehicle_id: sp.vehicle } }),
    api<Fault[]>(`/organizations/${orgId}/fleet/faults`, { query: { open_only: "true", vehicle_id: sp.vehicle } }), vehicleOptions(orgId), projectOptions(orgId),
  ]);
  const order: Record<string, number> = { overdue: 0, soon: 1 };
  if (status === "planned") rows.sort((a, b) => (order[a.due_state] ?? 2) - (order[b.due_state] ?? 2));
  return (
    <>
      <Filters><FSelect name="status" label="Záznamy" value={status} options={{ planned: "naplánované", done: "vykonané" }} /><FSelect name="vehicle" label="Vozidlo" value={sp.vehicle} options={vehicles} all="všetky" /></Filters>
      <div className="grid gap-6 xl:grid-cols-3">
        <div className="flex flex-col gap-6 xl:col-span-2"><Card title={status === "planned" ? "Naplánované servisy, kontroly a zmluvy" : "Servisná história"}><MaintenanceTable rows={rows} manage={manage} projects={projects} /></Card><Card title="Otvorené poruchy"><FaultList rows={faults} manage={manage} /></Card></div>
        <div className="flex flex-col gap-6">{manage && <ActionCard title="Naplánovať termín"><MaintenanceForm vehicles={vehicles} /></ActionCard>}<ActionCard title="Nahlásiť poruchu"><FaultForm vehicles={vehicles} /></ActionCard></div>
      </div>
    </>
  );
}
