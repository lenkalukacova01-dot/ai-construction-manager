"use client";
import { useActionState, useEffect, useRef, useState } from "react";
import { addAddendum, correctDiaryEntry, createDiaryEntry, updateDiaryEntry } from "@/app/(app)/diary-actions";
import { WEATHER, WEATHER_LABEL, type DiaryEntry } from "@/lib/types-diary";
import { Field, Input, Select, Textarea } from "./ui";
import { SignaturePad } from "./signature-pad";
import { SubmitButton } from "./submit-button";
import { FormMessage } from "./form-message";

/** Denný záznam: nový (bez `entry`), úprava nepodpísaného alebo oprava podpísaného (`correction`, s dôvodom a novým podpisom). */
export function DiaryForm({ projectId, entry, correction = false }: { projectId: string; entry?: DiaryEntry; correction?: boolean }) {
  const [state, action] = useActionState(correction ? correctDiaryEntry : entry ? updateDiaryEntry : createDiaryEntry, undefined);
  const [signed, setSigned] = useState(false);
  const e = state?.errors ?? {};
  const today = new Date().toISOString().slice(0, 10);
  const dec = (v: string | null | undefined) => v?.replace(".", ",") ?? "";
  // React po odoslaní formulár vynuluje; pri chybe by sa stratili upravené údaje.
  return (
    <form onReset={(ev) => ev.preventDefault()} action={action} className="flex flex-col gap-3">
      <input type="hidden" name="project_id" value={projectId} />
      {entry && <><input type="hidden" name="entry_id" value={entry.id} /><input type="hidden" name="version" value={entry.version} /></>}
      <FormMessage state={state} />
      <div className="grid gap-3 sm:grid-cols-4">
        <Field label="Dátum" name="entry_date" error={e.entry_date}><Input name="entry_date" type="date" required max={today} defaultValue={entry?.entry_date ?? today} /></Field>
        <Field label="Počasie" name="weather" error={e.weather}>
          <Select name="weather" defaultValue={entry?.weather ?? ""}>
            <option value="">—</option>{WEATHER.map((w) => <option key={w} value={w}>{WEATHER_LABEL[w]}</option>)}
          </Select>
        </Field>
        <Field label="Teplota min / max °C" name="temperature_min" error={e.temperature_min ?? e.temperature_max ?? e._}>
          <div className="flex gap-2">
            <Input name="temperature_min" inputMode="decimal" placeholder="min" defaultValue={dec(entry?.temperature_min)} aria-label="Minimálna teplota" />
            <Input name="temperature_max" id="temperature_max" inputMode="decimal" placeholder="max" defaultValue={dec(entry?.temperature_max)} aria-label="Maximálna teplota" />
          </div>
        </Field>
        <Field label="Počet pracovníkov" name="workers_count" error={e.workers_count}>
          <Input name="workers_count" type="number" min={0} max={10000} defaultValue={entry?.workers_count ?? ""} />
        </Field>
      </div>
      <Field label="Vykonané práce" name="work_description" error={e.work_description}>
        <Textarea name="work_description" required maxLength={10000} rows={5} defaultValue={entry?.work_description} placeholder="Čo sa v daný deň na stavbe urobilo" />
      </Field>
      <div className="grid gap-3 md:grid-cols-2">
        <Field label="Materiál a dodávky" name="materials" error={e.materials}><Textarea name="materials" maxLength={5000} defaultValue={entry?.materials ?? ""} /></Field>
        <Field label="Mechanizmy" name="machinery" error={e.machinery}><Textarea name="machinery" maxLength={5000} defaultValue={entry?.machinery ?? ""} /></Field>
        <Field label="Kontroly a zápisy dozoru" name="inspections" error={e.inspections}><Textarea name="inspections" maxLength={5000} defaultValue={entry?.inspections ?? ""} /></Field>
        <Field label="Udalosti, prekážky, úrazy" name="events" error={e.events}><Textarea name="events" maxLength={5000} defaultValue={entry?.events ?? ""} /></Field>
      </div>
      {correction && (
        <div className="flex max-w-xl flex-col gap-3">
          <Field label="Dôvod opravy" name="reason" error={e.reason}><Input name="reason" required minLength={3} maxLength={500} placeholder="napr. nesprávny počet pracovníkov" /></Field>
          <SignaturePad name="signature" onChange={setSigned} />
        </div>
      )}
      <div>{correction ? <SubmitButton disabled={!signed} pendingText="Podpisujem…">Podpísať opravu</SubmitButton>
        : <SubmitButton>{entry ? "Uložiť zmeny" : "Vytvoriť záznam"}</SubmitButton>}</div>
    </form>
  );
}

export function AddendumForm({ projectId, entryId }: { projectId: string; entryId: string }) {
  const [state, action] = useActionState(addAddendum, undefined);
  const ref = useRef<HTMLFormElement>(null);
  useEffect(() => { if (state?.ok) ref.current?.reset(); }, [state]);
  return (
    <form ref={ref} action={action} className="flex flex-col gap-3">
      <input type="hidden" name="project_id" value={projectId} />
      <input type="hidden" name="entry_id" value={entryId} />
      <FormMessage state={state} />
      <Field label="Doplnok alebo oprava" name="text" error={state?.errors?.text} hint="Doplnok sa už nedá zmeniť ani zmazať.">
        <Textarea name="text" required minLength={3} maxLength={5000} />
      </Field>
      <div><SubmitButton variant="secondary">Zapísať doplnok</SubmitButton></div>
    </form>
  );
}
