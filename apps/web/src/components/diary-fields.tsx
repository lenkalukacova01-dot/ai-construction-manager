import { WEATHER, WEATHER_LABEL, type DiaryEntry } from "@/lib/types-diary";
import { Field, Input, Select, Textarea } from "./ui";

type Values = Partial<Pick<DiaryEntry, "weather" | "temperature_min" | "temperature_max" | "workers_count" | "work_description" | "materials" | "machinery" | "inspections" | "events">> & { entry_date?: string | null };
const dec = (v: string | null | undefined) => v?.replace(".", ",") ?? "";
export const today = () => new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Bratislava" }).format(new Date());

/** Kolónky denného záznamu; spoločné pre denník stavby aj pre zápis bez signálu. */
export function DiaryFields({ values: v = {}, errors: e = {} }: { values?: Values; errors?: Record<string, string> }) {
  return (
    <>
      <div className="grid gap-3 sm:grid-cols-4">
        <Field label="Dátum" name="entry_date" error={e.entry_date}><Input name="entry_date" type="date" required max={today()} defaultValue={v.entry_date ?? today()} /></Field>
        <Field label="Počasie" name="weather" error={e.weather}>
          <Select name="weather" defaultValue={v.weather ?? ""}>
            <option value="">—</option>{WEATHER.map((w) => <option key={w} value={w}>{WEATHER_LABEL[w]}</option>)}
          </Select>
        </Field>
        <Field label="Teplota min / max °C" name="temperature_min" error={e.temperature_min ?? e.temperature_max ?? e._}>
          <div className="flex gap-2">
            <Input name="temperature_min" inputMode="decimal" placeholder="min" defaultValue={dec(v.temperature_min)} aria-label="Minimálna teplota" />
            <Input name="temperature_max" id="temperature_max" inputMode="decimal" placeholder="max" defaultValue={dec(v.temperature_max)} aria-label="Maximálna teplota" />
          </div>
        </Field>
        <Field label="Počet pracovníkov" name="workers_count" error={e.workers_count}>
          <Input name="workers_count" type="number" min={0} max={10000} defaultValue={v.workers_count ?? ""} />
        </Field>
      </div>
      <Field label="Vykonané práce" name="work_description" error={e.work_description}>
        <Textarea name="work_description" required maxLength={10000} rows={5} defaultValue={v.work_description} placeholder="Čo sa v daný deň na stavbe urobilo" />
      </Field>
      <div className="grid gap-3 md:grid-cols-2">
        <Field label="Materiál a dodávky" name="materials" error={e.materials}><Textarea name="materials" maxLength={5000} defaultValue={v.materials ?? ""} /></Field>
        <Field label="Mechanizmy" name="machinery" error={e.machinery}><Textarea name="machinery" maxLength={5000} defaultValue={v.machinery ?? ""} /></Field>
        <Field label="Kontroly a zápisy dozoru" name="inspections" error={e.inspections}><Textarea name="inspections" maxLength={5000} defaultValue={v.inspections ?? ""} /></Field>
        <Field label="Udalosti, prekážky, úrazy" name="events" error={e.events}><Textarea name="events" maxLength={5000} defaultValue={v.events ?? ""} /></Field>
      </div>
    </>
  );
}
