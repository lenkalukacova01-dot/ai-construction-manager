import type { Metadata } from "next";
import Link from "next/link";
import { redirect } from "next/navigation";
import { api } from "@/lib/api";
import { canAny } from "@/lib/permissions";
import { formatDate, formatMoney, formatNumber } from "@/lib/i18n";
import { CATEGORY, STATE, STATE_COLOR, type FleetDashboard, type VehicleState } from "@/lib/types-fleet";
import { Stat } from "@/components/data-table";
import { Badge, Card, EmptyState } from "@/components/ui";
import { fleetAccess, period, projectOptions } from "./data";
import { Filters, FPeriod, FSelect } from "./filters";

export const metadata: Metadata = { title: "Vozový park" };

export default async function FleetPage({ searchParams }: { searchParams: Promise<Record<string, string | undefined>> }) {
  const { membership, orgId } = await fleetAccess("fleet.read.all", "fleet.read.assigned", "fleet.own");
  if (!canAny(membership, "fleet.read.all", "fleet.read.assigned")) redirect("/fleet/my");
  const sp = await searchParams;
  const { from, to } = period(sp);
  const [d, projects] = await Promise.all([
    api<FleetDashboard>(`/organizations/${orgId}/fleet/dashboard`, { query: { date_from: from, date_to: to, project_id: sp.project, category: sp.category } }),
    projectOptions(orgId),
  ]);
  const locate = canAny(membership, "fleet.location.read.all", "fleet.location.read.assigned");
  return (
    <>
      <Filters><FPeriod from={from} to={to} /><FSelect name="project" label="Stavba" value={sp.project} options={projects} all="všetky" /><FSelect name="category" label="Kategória" value={sp.category} options={CATEGORY} all="všetky" /></Filters>
      {d.vehicle_count === 0 && <Card className="mb-6"><EmptyState title="Žiadne vozidlá" text="Pridajte prvé vozidlo alebo stroj na karte Vozidlá a stroje." /></Card>}
      <div className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Stat label="Vozidlá a stroje" value={d.vehicle_count} />
        <Stat label="Km dnes / týždeň" value={`${formatNumber(d.km.day, 0)} / ${formatNumber(d.km.week, 0)}`} note={`mesiac ${formatNumber(d.km.month, 0)} km`} />
        <Stat label="Km za obdobie" value={formatNumber(d.km.period, 0)} />
        <Stat label="Zmeškaný servis" value={d.maintenance_overdue} tone={d.maintenance_overdue ? "crit" : "ok"} note={<Link className="text-accent-700" href="/fleet/service">servisný kalendár</Link>} />
        {d.costs && <>
          <Stat label="Náklady za obdobie" value={formatMoney(d.costs.total, d.costs.currency)} note={d.costs.cost_per_km ? `${formatMoney(d.costs.cost_per_km, d.costs.currency)} / km` : "bez kilometrov"} />
          <Stat label="Palivo" value={formatMoney(d.costs.fuel, d.costs.currency)} note={`${formatNumber(d.costs.liters, 0)} l`} />
          <Stat label="Servis a opravy" value={formatMoney(d.costs.service, d.costs.currency)} />
          <Stat label="Využitie" value={d.costs.utilization_pct ? `${formatNumber(d.costs.utilization_pct, 1)} %` : "—"} note="dni v prevádzke z pracovných dní" />
        </>}
        <Stat label="Otvorené poruchy" value={d.open_faults} tone={d.open_faults ? "warn" : undefined} />
        {d.open_alerts !== null && <Stat label="Na preverenie" value={d.open_alerts} tone={d.open_alerts ? "warn" : undefined} note={<Link className="text-accent-700" href="/fleet/alerts">zobraziť</Link>} />}
      </div>
      <div className="grid gap-6 xl:grid-cols-2">
        {locate && <Card title="Stav práve teraz" actions={<Link className="text-sm font-semibold text-accent-700" href="/fleet/map">Otvoriť mapu</Link>}>
          <ul className="grid grid-cols-2 gap-3">
            {(Object.keys(STATE) as VehicleState[]).map((s) => (
              <li key={s} className="flex items-center gap-3"><span aria-hidden className="h-3 w-3 rounded-full" style={{ background: STATE_COLOR[s] }} /><span className="flex-1 text-sm">{s === "offline" ? "Offline GPS" : STATE[s]}</span><strong className="tabular-nums">{d.states[s]}</strong></li>
            ))}
          </ul>
        </Card>}
        <Card title="Najbližšie servisy a kontroly">
          {d.maintenance_due.length === 0 ? <p className="text-sm text-slate-500">V najbližšom období nič nie je potrebné.</p> : (
            <ul className="divide-y divide-slate-100 text-sm">
              {d.maintenance_due.map((m) => (
                <li key={m.id} className="flex items-center gap-3 py-2"><Link className="flex-1 font-medium text-accent-700" href={`/fleet/${m.vehicle_id}?tab=service`}>{m.vehicle_code} · {m.title}</Link>
                  <span className="text-slate-500">{m.due_date ? formatDate(m.due_date) : m.due_km ? `${formatNumber(m.due_km)} km` : `${formatNumber(m.due_hours)} mth`}</span>
                  <Badge tone={m.due_state === "overdue" ? "crit" : "warn"}>{m.due_state === "overdue" ? "zmeškané" : "blíži sa"}</Badge></li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </>
  );
}
