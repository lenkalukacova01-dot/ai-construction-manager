import type { Metadata } from "next";
import Link from "next/link";
import { api } from "@/lib/api";
import { formatDateTime } from "@/lib/i18n";
import { ALERT_KIND, type FleetAlert } from "@/lib/types-fleet";
import { Badge, Card, EmptyState } from "@/components/ui";
import { fleetAccess } from "../data";
import { ReasonForm } from "../forms";

export const metadata: Metadata = { title: "Údaje na preverenie" };

export default async function AlertsPage({ searchParams }: { searchParams: Promise<{ s?: string }> }) {
  const { orgId, manage } = await fleetAccess("fleet.read.all");
  const done = (await searchParams).s === "resolved";
  const rows = await api<FleetAlert[]>(`/organizations/${orgId}/fleet/alerts`, { query: { status: done ? "resolved" : "open" } });
  return (
    <Card title={done ? "Preverené" : `Na preverenie (${rows.length})`} actions={<Link className="text-sm font-semibold text-accent-700" href={done ? "/fleet/alerts" : "?s=resolved"}>{done ? "Otvorené" : "Preverené"}</Link>}>
      <p className="mb-4 text-sm text-slate-500">Systém upozorňuje na nezrovnalosti v údajoch. Nie je to dôkaz o konaní konkrétnej osoby; príčinou býva aj chyba senzora, výpadok signálu alebo preklep v doklade.</p>
      {rows.length === 0 ? <EmptyState title="Nič na preverenie" text="Nezrovnalosti v jazdách a tankovaní sa ukážu tu." /> : (
        <ul className="divide-y divide-slate-100 text-sm">
          {rows.map((x) => (
            <li key={x.id} className="flex flex-wrap items-start gap-3 py-3"><Badge tone={done ? "neutral" : "warn"}>{ALERT_KIND[x.kind] ?? x.kind}</Badge>
              <div className="min-w-60 flex-1"><p>{x.message}</p><p className="mt-1 text-xs text-slate-500">{formatDateTime(x.created_at)} · <Link className="text-accent-700" href={x.trip_id ? `/fleet/trips/${x.trip_id}` : `/fleet/${x.vehicle_id}?tab=fuel`}>{x.trip_id ? "jazda" : x.vehicle_code}</Link>{done && ` · ${x.resolved_by ?? "používateľ"}: ${x.resolution}`}</p></div>
              {manage && !done && <ReasonForm kind="alert" fields={{ alert_id: x.id }} label="Uzavrieť" submit="Uzavrieť" />}</li>
          ))}
        </ul>
      )}
    </Card>
  );
}
