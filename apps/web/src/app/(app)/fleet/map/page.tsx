import type { Metadata } from "next";
import { api } from "@/lib/api";
import type { FleetSettings, LiveVehicle } from "@/lib/types-fleet";
import { Alert } from "@/components/ui";
import { fleetAccess } from "../data";
import { LiveMap } from "./live-map";

export const metadata: Metadata = { title: "Mapa vozidiel" };

export default async function MapPage({ searchParams }: { searchParams: Promise<{ v?: string }> }) {
  const { orgId } = await fleetAccess("fleet.location.read.all", "fleet.location.read.assigned");
  const [live, settings] = await Promise.all([api<LiveVehicle[]>(`/organizations/${orgId}/fleet/live`), api<FleetSettings>(`/organizations/${orgId}/fleet/settings`)]);
  return (
    <>
      {!settings.tracking_enabled && <div className="mb-4"><Alert tone="warn">Príjem GPS polôh je vypnutý. Zapína ho vedenie v časti Pravidlá GPS po vyplnení účelu a informovaní pracovníkov.</Alert></div>}
      <LiveMap initial={live} selectedId={(await searchParams).v ?? null} />
      <p className="mt-3 text-xs text-slate-500">Zobrazenie polohy sa zapisuje do auditu. Polohy sa prijímajú iba v prevádzkovom čase {settings.work_from.slice(0, 5)}–{settings.work_to.slice(0, 5)} a uchovávajú {settings.retention_days} dní.</p>
    </>
  );
}
