"use client";
import { useState } from "react";
import { formatMoney, wholeMoney } from "@/lib/i18n";
import type { CashMonth } from "@/lib/types-what-if";

const MONTHS = ["jan", "feb", "mar", "apr", "máj", "jún", "júl", "aug", "sep", "okt", "nov", "dec"];
const label = (ym: string) => `${MONTHS[Number(ym.slice(5, 7)) - 1]} ${ym.slice(2, 4)}`;
// Základ je kontext (sivá, prerušovaná), scenár je to, na čo sa pozeráme (modrá, plná). Rozlíšenie nie je iba farbou.
const BASE = "#64748b";
const SCENARIO = "var(--color-chart-1)";

/** Hotovosť stavby na konci mesiaca: teraz a po zmene. Čísla slúžia iba na polohu bodov, sumy sa zobrazujú z API. */
export function WhatIfCashChart({ months, currency }: { months: CashMonth[]; currency: string }) {
  const [active, setActive] = useState<number | null>(null);
  const values = months.flatMap((m) => [Number(m.base), Number(m.scenario)]);
  const max = Math.max(0, ...values);
  const min = Math.min(0, ...values);
  const span = max - min || 1;
  const x = (i: number) => ((i + 0.5) / months.length) * 100;
  const y = (v: number) => ((max - v) / span) * 100;
  const line = (key: "base" | "scenario") => months.map((m, i) => `${x(i)},${y(Number(m[key]))}`).join(" ");
  const every = Math.ceil(months.length / 8);
  const everyMobile = Math.ceil(months.length / 4);
  const m = active !== null ? months[active] : null;
  return (
    <figure>
      <div className="mb-3 flex flex-wrap gap-4 text-xs text-slate-600">
        <span className="flex items-center gap-1.5"><span className="w-5 border-t-2 border-dashed" style={{ borderColor: BASE }} />Bez zmeny</span>
        <span className="flex items-center gap-1.5"><span className="w-5 border-t-2" style={{ borderColor: SCENARIO }} />Po zmene</span>
      </div>
      <div className="flex gap-2">
        <div aria-hidden className="relative w-20 shrink-0 text-right text-[11px] text-slate-500 sm:w-24">
          {max > 0 && <span className="absolute right-0 top-0 -translate-y-1/2">{wholeMoney(max, currency)}</span>}
          <span className="absolute right-0 -translate-y-1/2" style={{ top: `${y(0)}%` }}>0</span>
          {min < 0 && <span className="absolute bottom-0 right-0 translate-y-1/2">{wholeMoney(min, currency)}</span>}
        </div>
        <div className="relative h-56 min-w-0 flex-1" onMouseLeave={() => setActive(null)}>
          <svg viewBox="0 0 100 100" preserveAspectRatio="none" className="absolute inset-0 h-full w-full overflow-visible" role="img"
            aria-label={`Hotovosť stavby po mesiacoch v ${currency}, bez zmeny a po zmene. Hodnoty sú v tabuľke pod grafom.`}>
            <line x1="0" x2="100" y1={y(0)} y2={y(0)} stroke="var(--color-slate-400)" strokeWidth="1" vectorEffect="non-scaling-stroke" />
            {active !== null && <line x1={x(active)} x2={x(active)} y1="0" y2="100" stroke="var(--color-slate-300)" strokeWidth="1" vectorEffect="non-scaling-stroke" />}
            <polyline points={line("scenario")} fill="none" stroke={SCENARIO} strokeWidth="2" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
            <polyline points={line("base")} fill="none" stroke={BASE} strokeWidth="2" strokeDasharray="5 4" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
          </svg>
          {months.map((r, i) => (i === active || months.length === 1) && (["base", "scenario"] as const).map((k) => (
            <span key={`${r.month}${k}`} aria-hidden className="absolute h-2.5 w-2.5 -translate-x-1/2 -translate-y-1/2 rounded-full ring-2 ring-white"
              style={{ left: `${x(i)}%`, top: `${y(Number(r[k]))}%`, background: k === "base" ? BASE : SCENARIO }} />
          )))}
          <div className="absolute inset-0 flex">
            {months.map((r, i) => <div key={r.month} className="flex-1" onMouseEnter={() => setActive(i)} onClick={() => setActive(i)} />)}
          </div>
          {m && active !== null && (
            <div role="tooltip" className="pointer-events-none absolute top-0 z-10 whitespace-nowrap rounded-md bg-navy-900 px-2 py-1 text-xs text-white shadow"
              style={x(active) > 50 ? { right: `${100 - x(active) + 2}%` } : { left: `${x(active) + 2}%` }}>
              <div className="font-semibold">koniec mesiaca {label(m.month)}</div>
              <div>Bez zmeny: {formatMoney(m.base, currency)}</div>
              <div>Po zmene: {formatMoney(m.scenario, currency)}</div>
            </div>
          )}
        </div>
      </div>
      <div aria-hidden className="ml-22 mt-2 flex text-[11px] text-slate-500 sm:ml-26">
        {months.map((r, i) => (
          <span key={r.month} className="flex min-w-0 flex-1 justify-center whitespace-nowrap">
            <span className="sm:hidden">{i % everyMobile === 0 ? label(r.month) : ""}</span>
            <span className="hidden sm:inline">{i % every === 0 ? label(r.month) : ""}</span>
          </span>
        ))}
      </div>
      <details className="mt-3 text-sm">
        <summary className="cursor-pointer text-accent-700">Zobraziť ako tabuľku</summary>
        <div className="mt-2 overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-left text-xs text-slate-500"><tr><th className="py-1 pr-3">Koniec mesiaca</th><th className="pr-3 text-right">Bez zmeny</th><th className="text-right">Po zmene</th></tr></thead>
            <tbody className="divide-y divide-slate-100 tabular-nums">
              {months.map((r) => <tr key={r.month}><td className="py-1.5 pr-3">{label(r.month)}</td><td className="pr-3 text-right">{formatMoney(r.base, currency)}</td><td className="text-right">{formatMoney(r.scenario, currency)}</td></tr>)}
            </tbody>
          </table>
        </div>
      </details>
    </figure>
  );
}
