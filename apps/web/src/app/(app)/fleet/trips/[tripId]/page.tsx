import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import { UUID } from "@/lib/form-data";
import { can } from "@/lib/permissions";
import { formatDateTime, formatDuration, formatNumber } from "@/lib/i18n";
import type { TripDetail } from "@/lib/types-fleet";
import { Dl } from "@/components/data-table";
import { Alert, Card } from "@/components/ui";
import { employeeOptions, fleetAccess, projectOptions } from "../../data";
import { ReasonForm, TripEditForm } from "../../forms";
import { RouteMap } from "../../route-map";

export const metadata: Metadata = { title: "Jazda" };
const FIELD: Record<string, string> = { purpose: "účel", project_id: "stavba", reported_km: "km podľa vodiča", corrected_km: "opravené km", driver_employee_id: "vodič", start_place: "odkiaľ", end_place: "kam", is_private: "súkromná", status: "stav" };

export default async function TripPage({ params }: { params: Promise<{ tripId: string }> }) {
  const { tripId } = await params;
  if (!UUID.test(tripId)) notFound();
  const { membership, orgId, manage } = await fleetAccess();
  let t: TripDetail;
  try {
    t = await api<TripDetail>(`/fleet/trips/${tripId}`);
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) notFound();
    throw e;
  }
  const [projects, employees] = await Promise.all([projectOptions(orgId), employeeOptions(orgId, manage && can(membership, "employees.read"))]);
  const km = (v: string | null) => (v === null ? "—" : `${formatNumber(v, 1)} km`);
  return (
    <>
      <p className="mb-3 text-sm"><Link className="text-accent-700" href={can(membership, "fleet.read.all") || can(membership, "fleet.read.assigned") ? `/fleet/${t.vehicle_id}?tab=trips` : "/fleet/my"}>← {t.vehicle_code} · {t.vehicle_name}</Link></p>
      {t.km_mismatch && <div className="mb-4"><Alert tone="warn">Kilometre z jednotlivých zdrojov sa výrazne líšia. Príčinou môže byť výpadok GPS, nepresný tachometer alebo preklep; overte údaje.</Alert></div>}
      <div className="grid gap-6 xl:grid-cols-3">
        <div className="flex flex-col gap-6 xl:col-span-2">
          <Card title="Trasa">{t.route.length > 1 ? <RouteMap route={t.route} /> : <p className="text-sm text-slate-500">{t.source === "manual" ? "Jazda bola zapísaná ručne, trasa nie je k dispozícii." : "Podrobná trasa už bola podľa pravidiel uchovávania zmazaná."}</p>}</Card>
          <Card title="Údaje o jazde">
            <Dl items={[["Začiatok", formatDateTime(t.started_at)], ["Koniec", formatDateTime(t.ended_at)], ["Trvanie", formatDuration(t.duration_seconds)], ["Vodič", t.driver_name], ["Km započítané", km(t.distance_km)], ["Km podľa GPS", km(t.gps_km)],
              ["Km podľa tachometra", km(t.odometer_km)], ["Km podľa vodiča", km(t.reported_km)], ["Tachometer na začiatku", km(t.odometer_start)], ["Tachometer na konci", km(t.odometer_end)],
              ["Priemerná rýchlosť", t.avg_speed_kmh ? `${formatNumber(t.avg_speed_kmh, 0)} km/h` : "—"], ["Najvyššia rýchlosť", t.max_speed_kmh ? `${formatNumber(t.max_speed_kmh, 0)} km/h` : "—"],
              ["Stavba", t.project_number ? `${t.project_number} · ${t.project_name}` : "—"], ["Účel", t.purpose]]} />
          </Card>
          <Card title="História opráv">{t.corrections.length === 0 ? <p className="text-sm text-slate-500">Jazda nebola opravovaná.</p> : (
            <ul className="divide-y divide-slate-100 text-sm">{t.corrections.map((c, i) => <li key={i} className="py-2"><strong>{c.author ?? "Používateľ"}</strong> · {formatDateTime(c.created_at)}<br />Zmena: {Object.keys(c.changes).map((k) => FIELD[k] ?? k).join(", ")}. Dôvod: {c.reason}</li>)}</ul>)}</Card>
        </div>
        <div className="flex flex-col gap-6">
          <Card title="Doplniť alebo opraviť"><TripEditForm trip={t} projects={projects} employees={employees} manager={manage} /></Card>
          {manage && <Card title="Zrušiť jazdu"><ReasonForm kind="trip" fields={{ trip_id: t.id, version: t.version }} label="Zrušiť chybný zápis" submit="Zrušiť jazdu" /></Card>}
        </div>
      </div>
    </>
  );
}
