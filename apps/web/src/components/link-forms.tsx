"use client";
import { useActionState, useState } from "react";
import { changeToInvoice, changeToSchedule, createCalendarLink, deleteCalendarLink, orderFromSuggestions } from "@/app/(app)/links-actions";
import { formatDateTime, formatMoney, formatNumber } from "@/lib/i18n";
import type { CalendarLink } from "@/lib/types-links";
import type { Suggestion } from "@/lib/types-stock";
import { ActionButton } from "./action-button";
import { FormMessage } from "./form-message";
import { SubmitButton } from "./submit-button";
import { Button, Field, Input, Select } from "./ui";

/** Návrh nákupu jedného dodávateľa, z ktorého sa jedným klikom stane návrh objednávky. */
export function SuggestionOrderForm({ supplierId, supplierName, items, projects }: {
  supplierId: string; supplierName: string; items: Suggestion[]; projects: { id: string; label: string }[];
}) {
  const [state, action] = useActionState(orderFromSuggestions, undefined);
  const p = `s-${supplierId}`;
  return (
    <form action={action} className="rounded-lg border border-slate-200 p-4">
      <input type="hidden" name="supplier_id" value={supplierId} />
      <h3 className="mb-2 font-semibold text-slate-900">{supplierName}</h3>
      <ul className="mb-3 divide-y divide-slate-100 text-sm">
        {items.map((s) => (
          <li key={s.material_id} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-2">
            <label className="flex min-h-11 min-w-48 flex-1 items-center gap-2">
              <input type="checkbox" name="material_id" value={s.material_id} defaultChecked className="size-4" />
              <span>{s.code} · {s.name}{!s.unit_price && <span className="block text-xs text-warn-600">Bez ceny, doplňte ju v objednávke</span>}</span>
            </label>
            <span className="flex items-center gap-2">
              <Input name={`qty_${s.material_id}`} aria-label={`Množstvo: ${s.name}`} inputMode="decimal" defaultValue={formatNumber(s.suggested, 4)} className="w-28 text-right" />
              <span className="w-10 text-slate-500">{s.unit}</span>
              <span className="w-24 text-right tabular-nums">{s.unit_price ? formatMoney(Number(s.unit_price) * Number(s.suggested)) : "—"}</span>
            </span>
          </li>
        ))}
      </ul>
      <div className="flex flex-wrap items-end gap-3">
        <div className="min-w-56 flex-1">
          <Field label="Objednať na stavbu" name={`${p}-project`} error={state?.errors?.project_id}>
            <Select id={`${p}-project`} name="project_id" required defaultValue={projects.length === 1 ? projects[0].id : ""}>
              <option value="" disabled>— vyberte stavbu —</option>
              {projects.map((x) => <option key={x.id} value={x.id}>{x.label}</option>)}
            </Select>
          </Field>
        </div>
        <Field label="Termín dodania" name={`${p}-date`}><Input id={`${p}-date`} name="delivery_date" type="date" /></Field>
        <SubmitButton pendingText="Pripravujem…">Vytvoriť návrh objednávky</SubmitButton>
      </div>
      {state && !state.ok && <div className="mt-3"><FormMessage state={state} /></div>}
    </form>
  );
}

export function ChangeScheduleForm({ coId, start, end }: { coId: string; start: string; end: string }) {
  const [state, action] = useActionState(changeToSchedule, undefined);
  return (
    <form action={action} className="flex flex-col gap-3">
      <input type="hidden" name="co_id" value={coId} />
      <div className="grid grid-cols-2 gap-3">
        <Field label="Začiatok prác" name="start_date"><Input name="start_date" type="date" required defaultValue={start} /></Field>
        <Field label="Koniec prác" name="end_date"><Input name="end_date" type="date" required defaultValue={end} /></Field>
      </div>
      <SubmitButton variant="secondary" pendingText="Pridávam…">Pridať do harmonogramu</SubmitButton>
      {state && !state.ok && <FormMessage state={state} />}
    </form>
  );
}

export function ChangeInvoiceForm({ coId }: { coId: string }) {
  const [state, action] = useActionState(changeToInvoice, undefined);
  return (
    <form action={action} className="flex flex-col gap-3">
      <input type="hidden" name="co_id" value={coId} />
      <Field label="Sadzba DPH" name="vat_rate" hint="Platí pre všetky položky, v návrhu sa dá upraviť.">
        <Select name="vat_rate" defaultValue="23">{[23, 19, 5, 0].map((r) => <option key={r} value={r}>{r} %</option>)}</Select>
      </Field>
      <SubmitButton variant="secondary" pendingText="Pripravujem…">Vytvoriť návrh faktúry</SubmitButton>
      {state && !state.ok && <FormMessage state={state} />}
    </form>
  );
}

/** Osobný odkaz na odber harmonogramu. Celý odkaz sa zobrazí iba hneď po vytvorení. */
export function CalendarSubscription({ projectId, link }: { projectId: string; link: CalendarLink }) {
  const [state, action] = useActionState(createCalendarLink, undefined);
  const [copied, setCopied] = useState(false);
  const url = state?.token && typeof window !== "undefined" ? `${window.location.origin}/share/cal/${state.token}` : null;
  if (url) {
    return (
      <div className="flex flex-col gap-3 text-sm">
        <p>Odkaz je pripravený. Skopírujte si ho teraz, neskôr sa už nezobrazí.</p>
        <div className="flex flex-wrap gap-2">
          <Input readOnly value={url} aria-label="Odkaz na odber" className="min-w-0 flex-1" onFocus={(e) => e.target.select()} />
          <Button type="button" variant="secondary" onClick={() => navigator.clipboard.writeText(url).then(() => setCopied(true), () => setCopied(false))}>{copied ? "Skopírované" : "Kopírovať"}</Button>
        </div>
        <ul className="list-disc space-y-1 pl-5 text-slate-600">
          <li>Google (Android): na počítači otvorte calendar.google.com, vľavo „Ďalšie kalendáre“, „+“, „Z webovej adresy“ a vložte odkaz. V telefóne sa zobrazí sám.</li>
          <li>Outlook: „Pridať kalendár“, „Prihlásiť sa na odber z webu“.</li>
          <li>iPhone alebo Mac: <a className="font-semibold text-accent-700 underline" href={url.replace(/^https?:/, "webcal:")}>pridať priamo</a>.</li>
        </ul>
        <p className="text-slate-500">Zmeny si kalendár načíta sám, Google najneskôr približne do jedného dňa. Odkaz neposielajte ďalej, harmonogram cez neho vidí každý, kto ho má.</p>
      </div>
    );
  }
  return (
    <div className="flex flex-col gap-3 text-sm">
      <p className="text-slate-600">Harmonogram sa vám zobrazí v kalendári telefónu alebo Outlooku a po zmene termínov sa sám aktualizuje.</p>
      {link.active && <p>Odber máte zapnutý. {link.last_accessed_at ? `Kalendár ho naposledy načítal ${formatDateTime(link.last_accessed_at)}.` : "Kalendár ho zatiaľ nenačítal."}</p>}
      <div className="flex flex-wrap gap-2">
        <form action={action} onSubmit={(e) => { if (link.active && !window.confirm("Vytvoriť nový odkaz? Doterajší prestane fungovať.")) e.preventDefault(); }}>
          <input type="hidden" name="project_id" value={projectId} />
          <SubmitButton variant="secondary" pendingText="Vytváram…">{link.active ? "Vytvoriť nový odkaz" : "Vytvoriť odkaz na odber"}</SubmitButton>
        </form>
        {link.active && <ActionButton action={deleteCalendarLink} fields={{ project_id: projectId }} variant="ghost" confirm="Zrušiť odber? Kalendár sa prestane aktualizovať.">Zrušiť odber</ActionButton>}
      </div>
      {state && !state.ok && <FormMessage state={state} />}
    </div>
  );
}
