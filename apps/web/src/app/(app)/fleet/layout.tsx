import { PageHeader } from "@/components/ui";
import { can, canAny } from "@/lib/permissions";
import { FleetTabs } from "./tabs";
import { fleetAccess } from "./data";

export default async function FleetLayout({ children }: { children: React.ReactNode }) {
  const { membership: m, manage } = await fleetAccess("fleet.read.all", "fleet.read.assigned", "fleet.own");
  const read = canAny(m, "fleet.read.all", "fleet.read.assigned");
  const locate = canAny(m, "fleet.location.read.all", "fleet.location.read.assigned");
  const tabs = [
    ...(read ? [{ href: "/fleet", label: "Prehľad" }, { href: "/fleet/vehicles", label: "Vozidlá a stroje" }] : []),
    ...(locate ? [{ href: "/fleet/map", label: "Mapa" }, { href: "/fleet/trips", label: "Jazdy" }] : []),
    ...(manage || canAny(m, "fleet.costs.read.all", "fleet.costs.read.assigned") ? [{ href: "/fleet/fuel", label: "Palivo" }] : []),
    ...(read ? [{ href: "/fleet/service", label: "Servis" }] : []),
    ...(canAny(m, "fleet.costs.read.all", "fleet.costs.read.assigned") ? [{ href: "/fleet/economics", label: "Ekonomika" }] : []),
    ...(can(m, "fleet.read.all") ? [{ href: "/fleet/alerts", label: "Na preverenie" }] : []),
    ...(manage ? [{ href: "/fleet/devices", label: "GPS zariadenia" }] : []),
    ...(can(m, "fleet.settings.manage") ? [{ href: "/fleet/settings", label: "Pravidlá GPS" }] : []),
    ...(can(m, "fleet.own") ? [{ href: "/fleet/my", label: "Moje vozidlo" }] : []),
  ];
  return <><PageHeader title="Vozový park" subtitle="Vozidlá, stroje, jazdy, palivo, servis a ich náklady na stavbách" />{tabs.length > 1 && <FleetTabs tabs={tabs} />}{children}</>;
}
