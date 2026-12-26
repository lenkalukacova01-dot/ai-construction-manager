import Link from "next/link";
import { ModuleIcon } from "./module-icon";
import { cx } from "./ui";

/** Ukazovateľ, ktorý vedie na podrobnosti. */
export function Kpi({ label, value, href, note, icon, pct, tone }: {
  label: string; value: string; href: string; note?: string; icon?: string; /** pás plnenia v percentách */ pct?: number | null; tone?: "warn" | "crit";
}) {
  return (
    <Link href={href} className="flex min-w-0 flex-col rounded-xl border border-slate-200/70 bg-surface p-4 shadow-sm transition hover:border-accent-600">
      <div className="flex items-start justify-between gap-2"><p className="text-sm text-slate-500">{label}</p>{icon && <span className="-mr-1 -mt-1 shrink-0"><ModuleIcon name={icon} size={52} /></span>}</div>
      <p className={cx("mt-auto pt-2 text-xl font-semibold tracking-tight tabular-nums sm:text-2xl", tone === "crit" ? "text-crit-600" : tone === "warn" ? "text-warn-600" : "text-slate-900")}>{value}</p>
      {pct !== null && pct !== undefined && <div aria-hidden className="mt-2 h-1.5 rounded-full bg-slate-100"><div className={cx("h-1.5 rounded-full", pct > 100 ? "bg-crit-solid" : "bg-accent-600")} style={{ width: `${Math.min(100, Math.max(0, pct))}%` }} /></div>}
      {note && <p className="mt-1 text-xs text-slate-500">{note}</p>}
    </Link>
  );
}
