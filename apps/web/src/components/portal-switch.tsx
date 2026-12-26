import Link from "next/link";
import { cx } from "./ui";

/** Prepínač medzi portálom investora a portálmi subdodávateľov. */
export function PortalSwitch({ projectId, active }: { projectId: string; active: "investor" | "suppliers" }) {
  const items = [["investor", "Investor", `/projects/${projectId}/portal`], ["suppliers", "Subdodávatelia", `/projects/${projectId}/portal/suppliers`]] as const;
  return (
    <nav aria-label="Druh portálu" className="mb-6 flex gap-2">
      {items.map(([key, label, href]) => (
        <Link key={key} href={href} aria-current={active === key ? "page" : undefined}
          className={cx("inline-flex min-h-11 items-center rounded-lg border px-4 text-sm font-semibold", active === key ? "border-accent-600 bg-accent-50 text-accent-700" : "border-slate-300 bg-surface text-slate-700 hover:bg-slate-50")}>{label}</Link>
      ))}
    </nav>
  );
}
