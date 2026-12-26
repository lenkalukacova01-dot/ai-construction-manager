"use client";
import { ChevronDown } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { GROUP_LABEL, isActive, type ModuleItem, type NavGroup, type NavItem } from "@/lib/nav";
import { ModuleIcon } from "./module-icon";
import { cx } from "./ui";

const pill = (on: boolean) => cx("inline-flex min-h-10 items-center gap-1 whitespace-nowrap rounded-full px-3.5 text-sm font-medium transition-colors",
  on ? "bg-slate-900 text-slate-50" : "text-slate-600 hover:bg-slate-100 hover:text-slate-900");

/** Počítač: vodorovné menu, moduly sú v skupinách. Skupina s jedinou položkou je priamy odkaz. */
export function TopNav({ main, modules }: { main: NavItem[]; modules: ModuleItem[] }) {
  const path = usePathname();
  const [open, setOpen] = useState<NavGroup | null>(null);
  const ref = useRef<HTMLElement>(null);
  useEffect(() => {
    if (!open) return;
    const away = (e: Event) => { if (!ref.current?.contains(e.target as Node)) setOpen(null); };
    const esc = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      ref.current?.querySelector<HTMLElement>(`[aria-controls="menu-${open}"]`)?.focus();
      setOpen(null);
    };
    document.addEventListener("pointerdown", away);
    document.addEventListener("focusin", away);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("pointerdown", away); document.removeEventListener("focusin", away); document.removeEventListener("keydown", esc); };
  }, [open]);
  return (
    <nav ref={ref} aria-label="Hlavné menu" className="hidden items-center gap-0.5 lg:flex">
      {main.map((i) => <Link key={i.href} href={i.href} aria-current={isActive(path, i.href) ? "page" : undefined} className={pill(isActive(path, i.href))}>{i.label}</Link>)}
      {(Object.keys(GROUP_LABEL) as NavGroup[]).map((g) => {
        const items = modules.filter((m) => m.group === g);
        if (items.length === 0) return null;
        const on = items.some((i) => isActive(path, i.href));
        if (items.length === 1) return <Link key={g} href={items[0].href} aria-current={on ? "page" : undefined} className={pill(on)}>{items[0].label}</Link>;
        return (
          <div key={g} className="relative">
            <button type="button" aria-expanded={open === g} aria-controls={`menu-${g}`} onClick={() => setOpen(open === g ? null : g)} className={pill(on)}>
              {GROUP_LABEL[g]}<ChevronDown size={15} aria-hidden className={cx("transition-transform", open === g && "rotate-180")} />
            </button>
            {open === g && (
              <ul id={`menu-${g}`} className={cx("absolute top-full z-30 mt-2 grid w-max gap-1 rounded-xl border border-slate-200 bg-surface p-2 shadow-xl", g === "more" ? "right-0 grid-cols-2" : "left-0")}>
                {items.map((i) => (
                  <li key={i.href}>
                    <Link href={i.href} onClick={() => setOpen(null)} aria-current={isActive(path, i.href) ? "page" : undefined}
                      className={cx("flex min-h-14 items-center gap-3 rounded-lg py-1 pl-2 pr-5 text-sm font-medium text-slate-800 hover:bg-slate-100", isActive(path, i.href) && "bg-accent-50")}>
                      <ModuleIcon name={i.icon} size={44} />{i.label}
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </div>
        );
      })}
    </nav>
  );
}
