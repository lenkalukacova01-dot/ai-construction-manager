"use client";
import { usePathname } from "next/navigation";
import { SectionTabs } from "@/components/section-tabs";

export function FleetTabs({ tabs, label = "Časti vozového parku" }: { tabs: { href: string; label: string }[]; label?: string }) {
  const path = usePathname();
  // Najdlhšia zhoda, aby „/fleet“ nesvietilo na podstránkach.
  const detail = /^\/fleet\/[0-9a-f-]{36}$/.test(path) ? "/fleet/vehicles" : null;
  const active = detail ?? tabs.filter((t) => path === t.href || path.startsWith(t.href + "/")).sort((a, b) => b.href.length - a.href.length)[0]?.href;
  return <SectionTabs label={label} tabs={tabs} active={active} />;
}
