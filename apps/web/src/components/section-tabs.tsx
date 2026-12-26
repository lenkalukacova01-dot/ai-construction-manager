"use client";
import Link from "next/link";
import { useEffect, useRef } from "react";
import { PageActions } from "./action-card";
import { cx } from "./ui";

export type Tab = { href: string; label: string; count?: number };

/** Podstránky modulu alebo projektu v jednom posuvnom riadku. Aktívna položka je po načítaní vždy vidieť. */
export function SectionTabs({ label, tabs, active }: { label: string; tabs: Tab[]; active?: string }) {
  const ref = useRef<HTMLElement>(null);
  useEffect(() => {
    const box = ref.current, on = box?.querySelector<HTMLElement>("[aria-current]");
    if (box && on) box.scrollLeft = on.offsetLeft - (box.clientWidth - on.offsetWidth) / 2;   // nie scrollIntoView, to by pohlo aj stránkou
  }, [active]);
  return (
    <>
    <nav ref={ref} aria-label={label} className="relative -mx-4 mb-5 flex gap-1.5 overflow-x-auto px-4 py-1 [scrollbar-width:none] sm:mx-0 sm:px-0 lg:flex-wrap print:hidden">
      {tabs.map((t) => (
        <Link key={t.href} href={t.href} aria-current={t.href === active ? "page" : undefined}
          className={cx("inline-flex min-h-11 shrink-0 items-center gap-2 whitespace-nowrap rounded-full px-4 text-sm font-medium transition-colors lg:min-h-10",
            t.href === active ? "bg-slate-900 text-slate-50" : "border border-slate-200 bg-surface text-slate-700 hover:border-slate-300 hover:text-slate-900")}>
          {t.label}{!!t.count && <span className="rounded-full bg-amber-100 px-2 text-xs font-semibold text-warn-600">{t.count}</span>}
        </Link>
      ))}
    </nav>
    <PageActions />
    </>
  );
}
