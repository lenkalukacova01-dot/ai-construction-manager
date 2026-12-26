import Link from "next/link";
import type { NavItem } from "@/lib/nav";
import { ModuleIcon } from "./module-icon";

/** Rýchle akcie na telefóne. `big` je hlavná práca roly (skladník skenuje, robotník zapisuje dochádzku). */
export function QuickActions({ big, items }: { big: NavItem | null; items: NavItem[] }) {
  if (!big && items.length === 0) return null;
  return (
    <nav aria-label="Rýchle akcie" className="mb-5 flex flex-col gap-3 lg:hidden">
      {big && (
        <Link href={big.href} className="flex min-h-24 items-center gap-4 rounded-xl bg-accent-600 px-4 text-xl font-semibold text-on-accent shadow-sm active:scale-[0.98]">
          <ModuleIcon name={big.icon} size={76} />{big.label}
        </Link>
      )}
      {items.length > 0 && (
        <ul className="grid gap-2" style={{ gridTemplateColumns: `repeat(${items.length}, minmax(0, 1fr))` }}>
          {items.map((i) => (
            <li key={i.href}><Link href={i.href} className="flex h-full min-h-24 flex-col items-center gap-1 rounded-xl border border-slate-200/70 bg-surface px-1 py-2 text-center text-xs font-medium leading-tight text-slate-800 shadow-sm active:scale-[0.97]"><ModuleIcon name={i.icon} size={48} />{i.label}</Link></li>
          ))}
        </ul>
      )}
    </nav>
  );
}
