"use client";
import { Pencil, Plus, X } from "lucide-react";
import { useId, useSyncExternalStore, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { cx } from "./ui";

const never = () => () => {};
/** Posledné miesto na stránke: pod záložkami, ak ich stránka má, inak pod nadpisom. */
const findSlot = () => [...document.querySelectorAll("[data-page-actions]")].at(-1) ?? null;

/** Formulár hlavnej akcie. Na veľkej obrazovke je to karta v stĺpci, inak tlačidlo pod nadpisom stránky (PageActions), ktoré ho vysunie zdola.
 *  Je to stále ten istý prvok (popover), takže rozpísané údaje sa zatvorením nestratia. */
export function ActionCard({ title, children, className, inline }: { title: string; children: ReactNode; className?: string;
  /** Zriedkavá úprava: tlačidlo ostane na svojom mieste a formulár sa vysunie na každej obrazovke. */ inline?: "edit" | "add" }) {
  const id = useId();
  const slot = useSyncExternalStore(never, findSlot, () => null);
  const button = (
    <button type="button" popoverTarget={id} className="action-open inline-flex min-h-12 flex-1 items-center justify-center gap-2 whitespace-nowrap rounded-lg px-4 text-sm font-semibold sm:flex-none xl:hidden print:hidden">
      <Plus size={18} aria-hidden /> {title}
    </button>
  );
  const Icon = inline === "edit" ? Pencil : Plus;
  return (
    <>
      {inline
        ? <button type="button" popoverTarget={id} className="inline-flex min-h-11 items-center gap-2 rounded-lg border border-slate-300 bg-surface px-3.5 text-sm font-semibold text-slate-800 hover:bg-slate-50 lg:min-h-9 print:hidden"><Icon size={16} aria-hidden /> {title}</button>
        : slot && createPortal(button, slot)}
      <section id={id} popover="auto" aria-labelledby={`${id}-h`} className={cx("action-sheet min-w-0", inline ? "drawer" : "xl:rounded-xl", "border border-slate-200/70 bg-surface text-slate-900 shadow-sm", className)}>
        <header className={cx("sticky top-0 z-10 flex min-h-13 items-center justify-between gap-3 rounded-t-[inherit] border-b border-slate-100 bg-surface px-5 py-2", !inline && "xl:static xl:py-3")}>
          <h2 id={`${id}-h`} className="text-lg font-semibold xl:text-base">{title}</h2>
          <button type="button" popoverTarget={id} popoverTargetAction="hide" aria-label="Zavrieť" className={cx("-mr-3 grid h-12 w-12 shrink-0 place-items-center rounded-full text-slate-600 hover:bg-slate-100", !inline && "xl:hidden")}><X size={22} aria-hidden /></button>
        </header>
        <div className="p-5">{children}</div>
      </section>
    </>
  );
}

/** Miesto pre tlačidlá hlavných akcií. Bez akcie nezaberá nič. */
export function PageActions() {
  return <div data-page-actions className="mb-5 flex flex-wrap gap-2 empty:hidden xl:hidden" />;
}
