import type { Metadata } from "next";
import { api } from "@/lib/api";
import type { FleetSettings } from "@/lib/types-fleet";
import { Alert, Card } from "@/components/ui";
import { fleetAccess } from "../data";
import { SettingsForm } from "../forms";

export const metadata: Metadata = { title: "Pravidlá GPS" };

export default async function FleetSettingsPage() {
  const { orgId } = await fleetAccess("fleet.settings.manage");
  const s = await api<FleetSettings>(`/organizations/${orgId}/fleet/settings`);
  return (
    <div className="max-w-3xl">
      <div className="mb-4"><Alert tone={s.tracking_enabled ? "ok" : "info"}>{s.tracking_enabled ? "Príjem GPS polôh je zapnutý." : "Príjem GPS polôh je vypnutý, žiadna poloha sa neukladá."} Vodiči potvrdzujú informáciu vo verzii {s.notice_version}; po zmene účelu, času alebo doby uchovávania ju potvrdia znova.</Alert></div>
      <Card title="Pravidlá sledovania a upozornení"><SettingsForm s={s} /></Card>
      <p className="mt-3 text-xs text-slate-500">Aplikácia pomáha pravidlá dodržať, posúdenie právneho základu a povinnosti voči zamestnancom si overte s osobou zodpovednou za ochranu údajov.</p>
    </div>
  );
}
