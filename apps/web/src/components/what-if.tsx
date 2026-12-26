"use client";
import { useEffect, useState, type ReactNode } from "react";
import { formatDate, formatMoney, formatNumber, wholeMoney } from "@/lib/i18n";
import { SCENARIO_KEYS, type Scenario, type ScenarioKey, type WhatIf } from "@/lib/types-what-if";
import { Alert, Button, Card, cx, Field, Input, Select } from "./ui";
import { WhatIfCashChart } from "./what-if-chart";

function dayWord(n: number): string {
  const a = Math.abs(n);
  return a === 1 ? "deň" : a >= 2 && a <= 4 ? "dni" : "dní";
}
const signedDays = (n: number) => `${n > 0 ? "+" : "−"}${Math.abs(n)} ${dayWord(n)}`;
function signedMoney(v: string, currency: string): string {
  const n = Number(v);
  return `${n > 0 ? "+" : ""}${formatMoney(v, currency)}`;
}
const signedWhole = (v: string, currency: string) => `${Number(v) > 0 ? "+" : ""}${wholeMoney(v, currency)}`;
const isZero = (v: string | null) => v === null || Number(v) === 0;

/** Jeden výsledok: čo sa zmení, na čo a z čoho. */
function Result({ label, delta, good, value, base, note }: { label: string; delta: string | null; good: boolean; value: string; base: string; note?: ReactNode }) {
  return (
    <div className="min-w-0 rounded-xl border border-slate-200 bg-surface p-3 shadow-sm sm:p-4">
      <p className="text-xs font-medium text-slate-500">{label}</p>
      <p className={cx("mt-1 text-sm font-bold sm:text-2xl", !delta ? "text-slate-900" : good ? "text-ok-600" : "text-crit-600")}>{delta ?? "bez zmeny"}</p>
      <p className="mt-1 text-xs text-slate-900 sm:text-sm">{value}</p>
      {delta && <p className="hidden text-xs text-slate-500 sm:block">bez zmeny {base}</p>}
      {note && <p className="mt-1 hidden text-xs text-slate-500 sm:block">{note}</p>}
    </div>
  );
}
function Missing({ label, reason }: { label: string; reason: string | null }) {
  return (
    <div className="min-w-0 rounded-xl border border-slate-200 bg-surface p-3 shadow-sm sm:p-4">
      <p className="text-xs font-medium text-slate-500">{label}</p>
      <p className="mt-1 text-xs text-slate-600 sm:text-sm">{reason}</p>
    </div>
  );
}

function Lever({ name, label, value, min, max, step = 1, display, disabled, onChange, children }: {
  name: string; label: string; value: number; min: number; max: number; step?: number; display: string; disabled?: boolean;
  onChange: (v: number) => void; children?: ReactNode;
}) {
  return (
    <div className="flex flex-col gap-2">
      <div className="flex items-baseline justify-between gap-3">
        <label htmlFor={name} className="text-sm font-semibold text-slate-900">{label}</label>
        <output htmlFor={name} className="whitespace-nowrap text-sm font-semibold text-accent-700">{display}</output>
      </div>
      <input id={name} type="range" min={min} max={max} step={step} value={value} disabled={disabled} aria-valuetext={display}
        onChange={(e) => onChange(Number(e.target.value))} className="h-11 w-full cursor-pointer accent-accent-600 disabled:cursor-not-allowed disabled:opacity-50" />
      {children}
    </div>
  );
}

const DEFAULTS: Scenario = { shift_days: "0", material_pct: "0", efficiency: "100", overhead_day: "0", penalty_day: "0" };

/** Iba nastavenia, ktoré niečo menia; tie idú do API aj do adresy stránky. */
function toQuery(s: Scenario): string {
  const q = new URLSearchParams();
  for (const k of SCENARIO_KEYS) {
    const v = s[k]?.trim().replace(",", ".");
    if (v && v !== DEFAULTS[k]) q.set(k, v);
  }
  if (!q.has("shift_days")) q.delete("shift_activity");
  if (!q.has("people_to")) { q.delete("people_from"); q.delete("efficiency"); }
  return q.toString();
}

export function WhatIfSimulator({ projectId, initial, initialScenario }: { projectId: string; initial: WhatIf; initialScenario: Scenario }) {
  const [scenario, setScenario] = useState<Scenario>(initialScenario);
  // Výsledok aj chyba si pamätajú, ku ktorému nastaveniu patria; čo sa práve počíta, z toho vyplýva.
  const [result, setResult] = useState({ query: toQuery(initialScenario), data: initial });
  const [failure, setFailure] = useState<{ query: string; message: string } | null>(null);
  const [copied, setCopied] = useState(false);
  const query = toQuery(scenario);
  const { data } = result;
  const loaded = result.query;
  const error = failure?.query === query ? failure.message : null;
  const busy = query !== loaded && !error;

  useEffect(() => {
    if (query === loaded) return;
    const ctrl = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const r = await fetch(`/projects/${projectId}/what-if/data?${query}`, { signal: ctrl.signal, cache: "no-store" });
        const body = await r.json().catch(() => null);
        if (ctrl.signal.aborted) return;
        if (!r.ok || !body) {
          setFailure({ query, message: body?.errors?.length ? "Skontrolujte zadané čísla, niektoré je mimo povoleného rozsahu." : body?.detail ?? "Prepočet sa nepodaril. Skúste to znova." });
          return;
        }
        setFailure(null);
        setResult({ query, data: body as WhatIf });
        window.history.replaceState(null, "", query ? `?${query}` : window.location.pathname);
      } catch {
        if (!ctrl.signal.aborted) setFailure({ query, message: "Prepočet sa nepodaril. Skontrolujte pripojenie a skúste to znova." });
      }
    }, 200);
    return () => { clearTimeout(timer); ctrl.abort(); };
  }, [query, loaded, projectId]);

  const set = (k: ScenarioKey, v: string) => { setCopied(false); setScenario((s) => ({ ...s, [k]: v })); };
  const { finish, profit, cash, currency } = data;
  if (!finish.available) return <Alert tone="info">{finish.reason} Pridajte činnosti v záložke Harmonogram.</Alert>;

  const shift = Number(scenario.shift_days ?? 0);
  const material = Number(scenario.material_pct ?? 0);
  const peopleNow = Number(scenario.people_from || data.people_now || 0);
  const peopleTo = Number(scenario.people_to || peopleNow);
  const deadline = finish.scenario!.days_after_deadline;
  const peopleMax = Math.max(10, peopleNow * 3, peopleTo);

  return (
    <div className="flex flex-col gap-6">
      <p className="text-sm text-slate-600">Vyskúšajte si zmenu skôr, než ju urobíte. Simulácia nič nemení v harmonograme, rozpočte ani vo faktúrach.</p>

      <div aria-live="polite" aria-busy={busy} className={cx("sticky top-14 z-[5] -mx-1 grid grid-cols-3 gap-2 bg-slate-50 px-1 py-2 transition-opacity sm:gap-4", busy && "opacity-60")}>
        <Result label="Dokončenie" delta={finish.delta_days ? signedDays(finish.delta_days) : null} good={(finish.delta_days ?? 0) < 0}
          value={formatDate(finish.scenario!.finish)} base={formatDate(finish.base!.finish)}
          note={deadline === null ? "zmluvný termín nie je zadaný" : deadline > 0 ? `${deadline} ${dayWord(deadline)} po zmluvnom termíne` : deadline === 0 ? "presne v zmluvnom termíne" : `${-deadline} ${dayWord(deadline)} pred zmluvným termínom`} />
        {profit.available ? (
          <Result label="Zisk" delta={isZero(profit.delta) ? null : signedWhole(profit.delta!, currency)} good={Number(profit.delta) > 0}
            value={profit.scenario!.profit !== null ? wholeMoney(profit.scenario!.profit, currency) : "výška neznáma"}
            base={profit.base!.profit !== null ? wholeMoney(profit.base!.profit, currency) : "neznámy"}
            note={profit.scenario!.profit_pct !== null ? `${formatNumber(profit.scenario!.profit_pct, 1)} % z ceny diela` : undefined} />
        ) : <Missing label="Zisk" reason={profit.reason} />}
        {cash.available ? (
          <Result label="Najnižšia hotovosť" delta={isZero(cash.delta_low) ? null : signedWhole(cash.delta_low!, currency)} good={Number(cash.delta_low) > 0}
            value={wholeMoney(cash.scenario!.low, currency)} base={wholeMoney(cash.base!.low, currency)} note={`${formatDate(cash.scenario!.low_date)}, iba z tejto stavby`} />
        ) : <Missing label="Hotovosť" reason={cash.reason} />}
      </div>

      {error && <Alert>{error}</Alert>}
      {data.warnings.map((w) => <Alert key={w} tone="warn">{w}</Alert>)}

      <Card title="Čo chcete zmeniť" actions={query ? (
        <div className="flex gap-2">
          <Button variant="ghost" type="button" onClick={async () => {
            try { await navigator.clipboard.writeText(window.location.href); setCopied(true); } catch { setFailure({ query, message: "Odkaz sa nepodarilo skopírovať. Skopírujte ho z adresy stránky." }); }
          }}>{copied ? "Skopírované" : "Kopírovať odkaz"}</Button>
          <Button variant="secondary" type="button" onClick={() => { setCopied(false); setScenario({}); }}>Vynulovať</Button>
        </div>
      ) : undefined}>
        <div className="grid gap-8 lg:grid-cols-3">
          <Lever name="shift_days" label="Termín" min={-60} max={120} value={shift} display={shift ? signedDays(shift) : "bez posunu"} onChange={(v) => set("shift_days", String(v))}>
            <Field label="Čo sa posunie" name="shift_activity">
              <Select name="shift_activity" value={scenario.shift_activity ?? ""} onChange={(e) => set("shift_activity", e.target.value)}>
                <option value="">Všetky nezačaté práce</option>
                {finish.activities.map((a) => <option key={a.id} value={a.id}>{a.code ? `${a.code} ` : ""}{a.name}{a.running ? " (prebieha)" : ""}</option>)}
              </Select>
            </Field>
          </Lever>
          <Lever name="people_to" label="Ľudia na stavbe" min={1} max={peopleMax} value={peopleTo || 1} disabled={!peopleNow}
            display={!peopleNow ? "zadajte počet" : peopleTo === peopleNow ? `${peopleNow}, bez zmeny` : `${peopleNow} → ${peopleTo}`}
            onChange={(v) => setScenario((s) => ({ ...s, people_from: String(peopleNow), people_to: v === peopleNow ? "" : String(v) }))}>
            <Field label="Teraz pracuje" name="people_from" hint={data.people_now ? `Z dochádzky za 4 týždne: priemerne ${data.people_now} denne` : "Dochádzka stavby je prázdna, zadajte počet ručne"}>
              <Input name="people_from" type="number" inputMode="numeric" min={1} max={1000} value={scenario.people_from ?? (data.people_now ? String(data.people_now) : "")}
                onChange={(e) => set("people_from", e.target.value)} />
            </Field>
          </Lever>
          <Lever name="material_pct" label="Cena materiálu" min={-30} max={50} value={material} display={material ? `${material > 0 ? "+" : "−"}${Math.abs(material)} %` : "bez zmeny"} onChange={(v) => set("material_pct", String(v))}>
            {profit.available && <p className="text-xs text-slate-500">Týka sa materiálu, ktorý ešte nie je kúpený ani objednaný: {formatMoney(profit.material_open, currency)}.</p>}
          </Lever>
        </div>
        <details className="mt-6 border-t border-slate-100 pt-4" open={["overhead_day", "penalty_day", "supplier_days", "customer_days", "efficiency"].some((k) => initialScenario[k as ScenarioKey])}>
          <summary className="cursor-pointer text-sm font-semibold text-accent-700">Spresniť výpočet (réžia, pokuta, splatnosť)</summary>
          <div className="mt-4 grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
            {num({ k: "overhead_day", label: `Réžia stavby za deň (${currency})`, hint: "Prenájom, vedenie, energie" })}
            {num({ k: "penalty_day", label: `Pokuta za deň omeškania (${currency})`, hint: "Zo zmluvy o dielo" })}
            {num({ k: "efficiency", label: "Výkon pridaných ľudí (%)", hint: "100 = rovnaký ako doterajší" })}
            {num({ k: "customer_days", label: "Odberateľ platí do (dní)", placeholder: String(data.customer_days) })}
            {num({ k: "supplier_days", label: "Dodávateľom platíte do (dní)", placeholder: String(data.supplier_days) })}
          </div>
        </details>
      </Card>

      {profit.available && !isZero(profit.delta) && (
        <Card title="Z čoho je zmena zisku">
          <dl className="divide-y divide-slate-100 text-sm">
            {([["Cena materiálu", profit.material], ["Mzdy (nižší výkon pridaných ľudí)", profit.labor], ["Réžia za dni navyše alebo ušetrené dni", profit.overhead], ["Pokuta za omeškanie", profit.penalty]] as const)
              .filter(([, v]) => !isZero(v)).map(([name, v]) => (
                <div key={name} className="flex justify-between gap-3 py-2"><dt>{name}</dt><dd className="whitespace-nowrap font-medium tabular-nums">{signedMoney(String(-Number(v)), currency)}</dd></div>
              ))}
          </dl>
        </Card>
      )}
      {profit.available && !!finish.delta_days && !Number(scenario.overhead_day || 0) && (
        <Alert tone="info">Zmena termínu zatiaľ nemá vplyv na zisk, lebo nie je zadaná réžia stavby za deň. Doplňte ju v časti Spresniť výpočet.</Alert>
      )}

      {cash.available && (
        <Card title="Hotovosť stavby">
          <WhatIfCashChart months={cash.months} currency={currency} />
          <p className="mt-3 text-sm text-slate-600">Dnes {formatMoney(cash.balance, currency)}, po zaplatení všetkého {formatMoney(cash.scenario!.end, currency)}. Je to rozdiel príjmov a výdavkov tejto stavby, nie stav na účte firmy.</p>
        </Card>
      )}

      {finish.moved.length > 0 && (
        <Card title="Ktoré činnosti sa posunú">
          <ul className="divide-y divide-slate-100 text-sm">
            {finish.moved.map((m) => (
              <li key={m.id} className="flex justify-between gap-3 py-2">
                <span className="min-w-0 font-medium">{m.name}</span>
                <span className="text-right">{signedDays(m.days)}<span className="block text-xs text-slate-500">koniec {formatDate(m.base_finish)} → {formatDate(m.scenario_finish)}</span></span>
              </li>
            ))}
          </ul>
        </Card>
      )}

      <Card title="Ako sa to počíta">
        <ul className="list-disc space-y-1 pl-5 text-sm text-slate-700">
          <li>Východiskom je Predikcia stavby k {formatDate(data.as_of)}, vrátane schválených zmenových listov. Hotové práce a minulé náklady sa nemenia.</li>
          <li>Dvojnásobok ľudí skráti zostávajúce práce na polovicu, ak je ich výkon 100 %. Technologické prestávky (napr. zretie betónu) zadajte ako odstup v nadväznostiach, tie sa neskracujú.</li>
          <li>Ďalšie práce sa posunú podľa nadväzností v harmonograme.</li>
          <li>Zvyšné náklady a príjmy sa rozložia podľa prác v harmonograme. Fakturuje sa mesačne a platí v zadanej splatnosti. Budúce sumy sú bez DPH a bez zádržného.</li>
        </ul>
      </Card>
    </div>
  );

  function num({ k, label, hint, placeholder }: { k: ScenarioKey; label: string; hint?: string; placeholder?: string }) {
    return (
      <Field label={label} name={k} hint={hint}>
        <Input name={k} inputMode="decimal" value={scenario[k] ?? ""} placeholder={placeholder ?? DEFAULTS[k]} onChange={(e) => set(k, e.target.value)} />
      </Field>
    );
  }
}
