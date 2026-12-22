"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { cx } from "@/components/ui";

export function FleetTabs({ tabs, label = "Časti vozového parku" }: { tabs: { href: string; label: string }[]; label?: string }) {
  const path = usePathname();
  // Najdlhšia zhoda, aby „/fleet“ nesvietilo na podstránkach.
  const detail = /^\/fleet\/[0-9a-f-]{36}$/.test(path) ? "/fleet/vehicles" : null;
  const active = detail ?? tabs.filter((t) => path === t.href || path.startsWith(t.href + "/")).sort((a, b) => b.href.length - a.href.length)[0]?.href;
  return (
    <nav aria-label={label} className="-mt-2 mb-6 flex gap-1 overflow-x-auto border-b border-slate-200">
      {tabs.map((t) => (
        <Link key={t.href} href={t.href} aria-current={t.href === active ? "page" : undefined}
          className={cx("whitespace-nowrap border-b-2 px-4 py-2.5 text-sm font-medium", t.href === active ? "border-accent-600 text-accent-700" : "border-transparent text-slate-600 hover:text-slate-900")}>{t.label}</Link>
      ))}
    </nav>
  );
}
