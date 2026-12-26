"use client";
import { Building2, ReceiptText, Search, UserRound, X, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import type { NavItem } from "@/lib/nav";
import { ModuleIcon } from "./module-icon";

type Hit = { id: string; title: string; detail: string | null; link: string };
type Group = { key: string; label: string; count: number; items: Hit[] };
const ICON: Record<string, LucideIcon> = { projects: Building2, invoices: ReceiptText, people: UserRound };
const plain = (s: string) => s.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();

/** Jedno hľadanie: časti aplikácie nájde hneď, stavby, faktúry a ľudí sa opýta servera. Otvorí ho aj Ctrl+K. */
export function GlobalSearch({ modules }: { modules: NavItem[] }) {
  const ref = useRef<HTMLDialogElement>(null);
  const [q, setQ] = useState("");
  const [found, setFound] = useState<{ q: string; groups: Group[]; error?: string } | null>(null);
  const term = q.trim();
  const open = () => { if (!ref.current?.open) { ref.current?.showModal(); ref.current?.querySelector("input")?.select(); } };
  const close = () => ref.current?.close();

  useEffect(() => {
    const key = (e: globalThis.KeyboardEvent) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); open(); } };
    document.addEventListener("keydown", key);
    return () => document.removeEventListener("keydown", key);
  }, []);
  useEffect(() => {
    if (term.length < 2) return;
    const stop = new AbortController();
    const wait = setTimeout(async () => {
      try {
        const r = await fetch(`/api/search?q=${encodeURIComponent(term)}`, { signal: stop.signal });
        const d = await r.json();
        setFound({ q: term, groups: r.ok ? d.groups : [], error: r.ok ? undefined : d.detail });
      } catch {
        if (!stop.signal.aborted) setFound({ q: term, groups: [], error: "Hľadanie potrebuje signál. Skúste to znova." });
      }
    }, 220);
    return () => { clearTimeout(wait); stop.abort(); };
  }, [term]);

  const ready = term.length >= 2;
  const fits = ready ? modules.filter((m) => plain(m.label).includes(plain(term))).slice(0, 4) : [];
  const fresh = ready && found?.q === term;
  const groups = ready && found ? found.groups : [];   // kým sa načíta nové, ostane predchádzajúci výsledok
  const none = fresh && !found?.error && groups.length === 0 && fits.length === 0;

  /** Šípkami sa prechádza medzi poľom a výsledkami. */
  const arrows = (e: KeyboardEvent) => {
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
    const all = [...ref.current!.querySelectorAll<HTMLElement>("input, [data-hit]")];
    const at = all.indexOf(document.activeElement as HTMLElement);
    e.preventDefault();
    all[Math.min(all.length - 1, Math.max(0, at + (e.key === "ArrowDown" ? 1 : -1)))]?.focus();
  };
  const row = "flex min-h-14 items-center gap-3 rounded-lg px-3 py-2 hover:bg-slate-100 focus-visible:bg-slate-100";
  return (
    <>
      <button type="button" onClick={open} aria-label="Hľadať v aplikácii" title="Hľadať (Ctrl+K)" aria-haspopup="dialog" className="flex h-11 w-11 items-center justify-center rounded-full text-slate-700 hover:bg-slate-100"><Search size={20} aria-hidden /></button>
      <dialog ref={ref} aria-label="Hľadať v aplikácii" onKeyDown={arrows} onClick={(e) => { if (e.target === e.currentTarget) close(); }}
        className="search-box mx-auto mt-0 max-h-dvh w-full max-w-2xl overflow-hidden rounded-b-3xl border border-slate-200 bg-surface p-0 text-slate-900 shadow-2xl sm:mt-[10dvh] sm:max-h-[75dvh] sm:rounded-3xl">
        <div className="flex max-h-[inherit] flex-col">
          <form role="search" className="flex items-center gap-2 border-b-2 border-slate-200 px-4 py-2 focus-within:border-accent-600" onSubmit={(e) => { e.preventDefault(); ref.current?.querySelector<HTMLElement>("[data-hit]")?.click(); }}>
            <Search size={20} aria-hidden className="shrink-0 text-slate-500" />
            <input type="search" value={q} onChange={(e) => setQ(e.target.value)} autoComplete="off" enterKeyHint="search" aria-label="Čo hľadáte" placeholder="Stavba, faktúra alebo meno"
              className="min-h-12 min-w-0 flex-1 bg-transparent text-base !outline-none placeholder:text-slate-500 [&::-webkit-search-cancel-button]:hidden" />
            <button type="button" onClick={close} aria-label="Zavrieť" className="grid h-12 w-12 shrink-0 place-items-center rounded-full text-slate-600 hover:bg-slate-100"><X size={20} aria-hidden /></button>
          </form>
          <div className="min-h-0 overflow-y-auto overscroll-contain p-3" aria-busy={ready && !fresh}>
            <p role="status" className={none || found?.error || !ready ? "px-3 py-5 text-sm text-slate-600" : "sr-only"}>
              {!ready ? "Napíšte aspoň dva znaky. Dĺžne a mäkčene netreba." : !fresh ? "Hľadám…" : found?.error ?? (none ? `Pre „${term}“ sa nič nenašlo.` : `Nájdené: ${groups.reduce((s, g) => s + g.count, fits.length)}`)}
            </p>
            {fits.length > 0 && (
              <section aria-label="Časti aplikácie" className="mb-2">
                <h2 className="px-3 py-1 text-sm font-semibold text-slate-600">Časti aplikácie</h2>
                {fits.map((m) => <Link key={m.href} href={m.href} data-hit onClick={close} className={row}><ModuleIcon name={m.icon} size={36} /><span className="font-medium">{m.label}</span></Link>)}
              </section>
            )}
            {groups.map((g) => {
              const Icon = ICON[g.key] ?? Search;
              return (
                <section key={g.key} aria-label={g.label} className="mb-2">
                  <h2 className="px-3 py-1 text-sm font-semibold text-slate-600">{g.label}{g.count > g.items.length && <span className="font-normal">, prvých {g.items.length} z {g.count}</span>}</h2>
                  {g.items.map((h) => (
                    <Link key={h.id} href={h.link} data-hit onClick={close} className={row}>
                      <span className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-accent-50 text-accent-700"><Icon size={18} aria-hidden /></span>
                      <span className="min-w-0"><span className="block truncate font-medium">{h.title}</span>{h.detail && <span className="block truncate text-sm text-slate-600">{h.detail}</span>}</span>
                    </Link>
                  ))}
                </section>
              );
            })}
          </div>
        </div>
      </dialog>
    </>
  );
}
