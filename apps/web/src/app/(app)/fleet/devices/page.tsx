import type { Metadata } from "next";
import { headers } from "next/headers";
import { api } from "@/lib/api";
import { formatDateTime, formatNumber } from "@/lib/i18n";
import type { Device, Gateway } from "@/lib/types-fleet";
import { ActionButton } from "@/components/action-button";
import { Table, Td } from "@/components/data-table";
import { Badge, Card, EmptyState } from "@/components/ui";
import { ActionCard } from "@/components/action-card";
import { fleetAccess, vehicleOptions } from "../data";
import { setGatewayActive } from "../actions";
import { DeviceForm, DeviceTokenForm, GatewayForm, ImportForm } from "../forms";

export const metadata: Metadata = { title: "GPS zariadenia" };

export default async function DevicesPage() {
  const { orgId } = await fleetAccess("fleet.manage");
  const [{ devices, rejections }, gateways, vehicles] = await Promise.all([
    api<{ devices: Device[]; rejections: { external_id: string; reason: string; count: number; last_at: string }[] }>(`/organizations/${orgId}/fleet/devices`), api<Gateway[]>(`/organizations/${orgId}/fleet/gateways`), vehicleOptions(orgId),
  ]);
  const host = (await headers()).get("host") ?? "vasa-aplikacia";
  return (
    <div className="grid gap-6 xl:grid-cols-3">
      <div className="flex flex-col gap-6 xl:col-span-2">
        <Card title={`Zariadenia (${devices.length})`}>
          {devices.length === 0 ? <EmptyState title="Zatiaľ žiadne zariadenie" text="Pridajte zariadenie podľa IMEI a priraďte ho k vozidlu." /> : (
            <ul className="divide-y divide-slate-100 text-sm">{devices.map((d) => (
              <li key={d.id} className="py-3">
                <div className="flex flex-wrap items-center gap-2"><strong className="font-mono">{d.external_id}</strong><span className="text-slate-500">{d.name}</span><Badge tone={d.vehicle_id ? "info" : "warn"}>{d.vehicle_code ? `${d.vehicle_code} · ${d.vehicle_name}` : "bez vozidla"}</Badge>{!d.is_active && <Badge>vypnuté</Badge>}</div>
                <p className="mt-1 text-xs text-slate-500">Posledný údaj: {formatDateTime(d.last_recorded_at)} · prijaté {formatNumber(d.accepted_count)}, duplicity {formatNumber(d.duplicate_count)}, odmietnuté {formatNumber(d.rejected_count)}, mimo prevádzkového času {formatNumber(d.suppressed_count)}</p>
                <details className="mt-1"><summary className="cursor-pointer text-xs font-semibold text-accent-700">Upraviť a token</summary><div className="mt-2 grid gap-4 rounded-lg bg-slate-50 p-3 md:grid-cols-2"><DeviceForm vehicles={vehicles} d={d} /><DeviceTokenForm deviceId={d.id} has={!!d.token_hint} /></div></details>
              </li>
            ))}</ul>
          )}
        </Card>
        <Card title="Odmietnuté údaje za 7 dní">{rejections.length === 0 ? <p className="text-sm text-slate-500">Žiadne chybné údaje.</p> : <Table head={["Zariadenie", "!Dôvod", "+>Počet", "Naposledy"]} min={480}>{rejections.map((r) => <tr key={r.external_id + r.reason}><Td className="font-mono text-xs">{r.external_id}</Td><Td>{r.reason}</Td><Td r>{r.count}</Td><Td>{formatDateTime(r.last_at)}</Td></tr>)}</Table>}</Card>
        <Card title="Ako pripojiť zariadenie">
          <div className="flex flex-col gap-3 text-sm">
            <p>Adresa pre príjem polôh (HTTPS, metóda POST, telo JSON):</p><code className="break-all rounded bg-slate-100 p-2 text-xs">https://{host}/api/gps/ingest</code>
            <p>Hlavička: <code className="rounded bg-slate-100 px-1">Authorization: Bearer gps_…</code> s tokenom zariadenia alebo brány.</p>
            <pre className="overflow-x-auto rounded max-sm:whitespace-pre-wrap max-sm:break-words bg-slate-100 p-2 text-xs">{`{"device_id": "350000000000011", "positions": [
  {"recorded_at": "2026-12-22T08:15:00Z", "lat": 48.1486, "lng": 17.1077,
   "speed_kmh": 52, "heading": 90, "ignition": true, "odometer_km": 125430.2, "fuel_liters": 41}
]}`}</pre>
            <p>Traccar posiela údaje priamo na túto adresu (forward.type=json). Zariadenia Teltonika s protokolom TCP a zdroje MQTT pripája samostatný most, ktorý beží na vlastnom serveri.</p>
          </div>
        </Card>
      </div>
      <div className="flex flex-col gap-6">
        <ActionCard title="Nové zariadenie"><DeviceForm vehicles={vehicles} /></ActionCard>
        <Card title="Brány (viac zariadení naraz)"><GatewayForm />
          <ul className="mt-4 divide-y divide-slate-100 text-sm">{gateways.map((g) => <li key={g.id} className="flex items-center gap-2 py-2"><span className="flex-1"><strong>{g.name}</strong> <span className="text-slate-500">{g.kind} · {g.last_seen_at ? formatDateTime(g.last_seen_at) : "zatiaľ bez údajov"}</span></span>
            <ActionButton action={setGatewayActive} variant="ghost" fields={{ gateway_id: g.id, version: g.version, active: String(!g.is_active) }}>{g.is_active ? "Vypnúť" : "Zapnúť"}</ActionButton></li>)}</ul></Card>
        {devices.length > 0 && <Card title="Import histórie z CSV"><ImportForm devices={devices.map((d) => ({ id: d.id, label: d.external_id + (d.vehicle_code ? ` · ${d.vehicle_code}` : "") }))} /></Card>}
      </div>
    </div>
  );
}
