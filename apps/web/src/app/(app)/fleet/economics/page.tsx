import type { Metadata } from "next";
import Link from "next/link";
import { api } from "@/lib/api";
import { can } from "@/lib/permissions";
import { formatMoney, formatNumber } from "@/lib/i18n";
import type { Economy, FleetCost } from "@/lib/types-fleet";
import { MonthlyBars } from "@/components/monthly-bars";
import { Table, Td } from "@/components/data-table";
import { Card } from "@/components/ui";
import { ActionCard } from "@/components/action-card";
import { fleetAccess, period, projectOptions, vehicleOptions } from "../data";
import { Filters, FPeriod, FSelect } from "../filters";
import { CostForm } from "../forms";
import { CostTable } from "../lists";

export const metadata: Metadata = { title: "Ekonomika vozového parku" };

export default async function EconomicsPage({ searchParams }: { searchParams: Promise<Record<string, string | undefined>> }) {
  const { membership, orgId, manage } = await fleetAccess("fleet.costs.read.all", "fleet.costs.read.assigned");
  const all = can(membership, "fleet.costs.read.all");
  const sp = await searchParams;
  const { from, to } = period(sp, 365);
  const q = { date_from: from, date_to: to, vehicle_id: sp.vehicle };
  const [eco, costs, vehicles, projects] = await Promise.all([
    all ? api<Economy>(`/organizations/${orgId}/fleet/economics`, { query: q }) : null, api<FleetCost[]>(`/organizations/${orgId}/fleet/costs`, { query: { ...q, unallocated: sp.un === "1" ? "true" : undefined } }),
    vehicleOptions(orgId), projectOptions(orgId),
  ]);
  const cur = eco?.vehicles[0]?.currency ?? "EUR";
  return (
    <>
      <Filters><FPeriod from={from} to={to} /><FSelect name="vehicle" label="Vozidlo" value={sp.vehicle} options={vehicles} all="všetky" /><FSelect name="un" label="Zápisy nákladov" value={sp.un} options={{ "1": "iba nerozdelené" }} all="všetky" /></Filters>
      <div className="flex flex-col gap-6">
        {eco && <>
          <Card title="Vozidlá a stroje">
            {eco.vehicles.length === 0 ? <p className="text-sm text-slate-500">Žiadne vozidlá.</p> : (
              <Table head={["Vozidlo", "+>Spolu", ">Palivo", ">Servis", ">Opravy", ">Pneu", ">Poplatky", ">Km", "+>€/km", ">Mth", ">€/mth", ">Prestoje (h)", ">Využitie"]} min={1050}>
                {eco.vehicles.map((v) => (
                  <tr key={v.vehicle_id}><Td><Link className="font-semibold text-accent-700" href={`/fleet/${v.vehicle_id}?tab=costs`}>{v.code} · {v.name}</Link></Td><Td r className="font-semibold">{formatMoney(v.total, v.currency)}</Td><Td r>{formatMoney(v.fuel, v.currency)}</Td><Td r>{formatMoney(v.service, v.currency)}</Td><Td r>{formatMoney(v.repair, v.currency)}</Td><Td r>{formatMoney(v.tires, v.currency)}</Td><Td r>{formatMoney(v.fees, v.currency)}</Td>
                    <Td r>{formatNumber(v.km, 0)}</Td><Td r>{formatNumber(v.cost_per_km, 2)}</Td><Td r>{formatNumber(v.hours, 1)}</Td><Td r>{formatNumber(v.cost_per_hour, 2)}</Td><Td r>{formatNumber(v.idle_hours, 1)}</Td><Td r>{v.utilization_pct ? `${formatNumber(v.utilization_pct, 0)} %` : "—"}</Td></tr>
                ))}
              </Table>
            )}
            <p className="mt-3 text-xs text-slate-500">Využitie = pracovné dni s jazdou alebo zápisom motohodín z {eco.available_days} pracovných dní obdobia. Prestoje = zapísané prestoje a státie s naštartovaným motorom podľa GPS.</p>
          </Card>
          {eco.months.length > 0 && <Card title="Náklady po mesiacoch"><MonthlyBars currency={cur} data={eco.months.filter((m) => m.currency === cur).map((m) => ({ month: m.month, amount: m.total }))} /></Card>}
        </>}
        <Card title="Zápisy nákladov"><CostTable rows={costs} manage={manage} projects={projects} /></Card>
        {manage && <ActionCard title="Nový náklad" className="max-w-2xl"><CostForm vehicles={vehicles} projects={projects} /></ActionCard>}
      </div>
    </>
  );
}
