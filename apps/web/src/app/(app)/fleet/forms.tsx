"use client";
import { useActionState, useState, useTransition } from "react";
import { CATEGORY, COST_KIND, FAULT_STATUS, FUEL, MAINT, OWNERSHIP, SEVERITY, TECH, type Device, type Fault, type FleetCost, type FleetSettings, type Maintenance, type Option, type Trip, type VehicleDetail } from "@/lib/types-fleet";
import { Alert, Button, Field, Input, Select, Textarea } from "@/components/ui";
import { FormMessage } from "@/components/form-message";
import { ResettingForm } from "@/components/resetting-form";
import { SubmitButton } from "@/components/submit-button";
import * as a from "./actions";

const today = () => new Date().toISOString().slice(0, 10);
type E = Record<string, string>;
/** Textové pole s popisom; f = názov poľa v API. */
function F({ e, f, label, hint, ...p }: { e: E; f: string; label: string; hint?: string } & React.ComponentProps<"input">) {
  return <Field label={label} name={f} error={e[f]} hint={hint}><Input name={f} {...p} /></Field>;
}
function N(p: { e: E; f: string; label: string; hint?: string } & React.ComponentProps<"input">) {
  return <F inputMode="decimal" {...p} />;
}
function Pick({ e, f, label, options, empty, hint, ...p }: { e: E; f: string; label: string; options: Option[] | Record<string, string>; empty?: string; hint?: string } & React.ComponentProps<"select">) {
  const list = Array.isArray(options) ? options : Object.entries(options).map(([id, l]) => ({ id, label: l }));
  return (
    <Field label={label} name={f} error={e[f]} hint={hint}>
      {/* kľúč: po uložení sa výber obnoví na novú uloženú hodnotu */}
      <Select key={String(p.defaultValue ?? "")} name={f} defaultValue="" {...p}>
        {empty !== undefined && <option value="" disabled={p.required}>{empty}</option>}
        {list.map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}
      </Select>
    </Field>
  );
}
function Check({ name, label, ...p }: { name: string; label: string } & React.ComponentProps<"input">) {
  return <label className="flex items-start gap-2 text-sm"><input key={String(p.defaultChecked)} type="checkbox" name={name} className="mt-0.5 h-5 w-5 shrink-0" {...p} />{label}</label>;
}
const Two = ({ children }: { children: React.ReactNode }) => <div className="grid grid-cols-2 gap-3">{children}</div>;

/** Výber vozidla, ak formulár nepatrí ku konkrétnemu vozidlu. */
function VehiclePick({ e, vehicles, vehicleId }: { e: E; vehicles?: Option[]; vehicleId?: string }) {
  return vehicleId ? <input type="hidden" name="vehicle_id" value={vehicleId} />
    : <Pick e={e} f="vehicle_id" label="Vozidlo alebo stroj" options={vehicles ?? []} empty="— vyberte —" required />;
}

export function VehicleForm({ employees, v }: { employees: Option[]; v?: VehicleDetail }) {
  const d = (x: string | number | null | undefined) => (x === null || x === undefined ? undefined : String(x));
  return (
    <ResettingForm action={a.saveVehicle} hidden={v ? { vehicle_id: v.id, version: v.version } : undefined} submit={v ? "Uložiť kartu" : "Pridať vozidlo"} keep={!!v}>
      {(e) => <>
        <div className="grid gap-3 sm:grid-cols-3">
          <F e={e} f="code" label="Interné číslo" required maxLength={30} defaultValue={v?.code} placeholder="V-01" />
          <F e={e} f="name" label="Názov" required minLength={2} maxLength={200} defaultValue={v?.name} />
          <Pick e={e} f="category" label="Kategória" options={CATEGORY} empty="— vyberte —" required defaultValue={v?.category ?? ""} />
          <F e={e} f="manufacturer" label="Výrobca" maxLength={100} defaultValue={d(v?.manufacturer)} />
          <F e={e} f="model" label="Model" maxLength={100} defaultValue={d(v?.model)} />
          <N e={e} f="year" label="Rok výroby" maxLength={4} defaultValue={d(v?.year)} />
          <F e={e} f="plate" label="EČV" maxLength={15} defaultValue={d(v?.plate)} />
          <F e={e} f="serial_number" label="Výrobné číslo" maxLength={100} defaultValue={d(v?.serial_number)} />
          <F e={e} f="vin" label="VIN" maxLength={17} defaultValue={d(v?.vin)} />
          <Pick e={e} f="fuel_type" label="Palivo / pohon" options={FUEL} defaultValue={v?.fuel_type ?? "diesel"} />
          <N e={e} f="tank_liters" label="Objem nádrže (l)" defaultValue={d(v?.tank_liters)} />
          <Pick e={e} f="ownership" label="Vlastníctvo" options={OWNERSHIP} defaultValue={v?.ownership ?? "own"} />
          <N e={e} f="avg_consumption_km" label="Bežná spotreba l/100 km" defaultValue={d(v?.avg_consumption_km)} />
          <N e={e} f="avg_consumption_hour" label="Bežná spotreba l/mth" defaultValue={d(v?.avg_consumption_hour)} />
          <Pick e={e} f="tech_state" label="Technický stav" options={TECH} defaultValue={v?.tech_state ?? "ok"} />
          <N e={e} f="odometer_km" label="Stav km" defaultValue={v?.odometer_km ?? "0"} />
          <N e={e} f="engine_hours" label="Stav motohodín" defaultValue={v?.engine_hours ?? "0"} />
          <Pick e={e} f="responsible_employee_id" label="Zodpovedná osoba" options={employees} empty="— nikto —" defaultValue={v?.responsible_employee_id ?? ""} />
          <N e={e} f="purchase_price" label="Obstarávacia cena" defaultValue={d(v?.purchase_price)} />
          <F e={e} f="purchase_date" label="Dátum obstarania" type="date" defaultValue={d(v?.purchase_date)} />
          <F e={e} f="location_text" label="Stanovisko" maxLength={300} defaultValue={d(v?.location_text)} />
        </div>
        <Field label="Poznámka" name="note" error={e.note}><Textarea name="note" maxLength={2000} defaultValue={d(v?.note)} /></Field>
        <Check name="tracking_enabled" label="Prijímať GPS polohu tohto vozidla (iba ak je sledovanie zapnuté v pravidlách firmy)" defaultChecked={v?.tracking_enabled ?? true} />
        <Check name="track_outside_hours" label="Ochrana stroja aj mimo prevádzkového času (nie pre osobné autá)" defaultChecked={v?.track_outside_hours ?? false} />
      </>}
    </ResettingForm>
  );
}

export function AssignForm({ vehicleId, projects, employees, projectId, driverId }: { vehicleId: string; projects: Option[]; employees: Option[]; projectId: string | null; driverId: string | null }) {
  return (
    <ResettingForm action={a.assignVehicle} hidden={{ vehicle_id: vehicleId }} submit="Uložiť pridelenie" keep>
      {(e) => <>
        <Pick e={e} f="project_id" label="Stavba" options={projects} empty="— bez stavby —" defaultValue={projectId ?? ""} />
        <Pick e={e} f="driver_employee_id" label="Vodič / obsluha" options={employees} empty="— bez vodiča —" defaultValue={driverId ?? ""} />
        <F e={e} f="note" label="Poznámka" maxLength={500} />
      </>}
    </ResettingForm>
  );
}

export function TripForm({ vehicleId, vehicles, projects }: { vehicleId?: string; vehicles?: Option[]; projects: Option[] }) {
  return (
    <ResettingForm action={a.createTrip} submit="Zapísať jazdu">
      {(e) => <>
        <VehiclePick e={e} vehicles={vehicles} vehicleId={vehicleId} />
        <Two><F e={e} f="started_at" label="Začiatok" type="datetime-local" required /><F e={e} f="ended_at" label="Koniec" type="datetime-local" required /></Two>
        <Two><F e={e} f="start_place" label="Odkiaľ" maxLength={300} /><F e={e} f="end_place" label="Kam" maxLength={300} /></Two>
        <Two><N e={e} f="odometer_start" label="Km na začiatku" /><N e={e} f="odometer_end" label="Km na konci" /></Two>
        <N e={e} f="reported_km" label="Najazdené km podľa vodiča" hint="Stačí toto alebo oba stavy tachometra" />
        <Pick e={e} f="project_id" label="Stavba" options={projects} empty="podľa pridelenia vozidla" />
        <F e={e} f="purpose" label="Účel jazdy" maxLength={500} />
        <Check name="is_private" label="Súkromná jazda" />
      </>}
    </ResettingForm>
  );
}

export function TripEditForm({ trip, projects, employees, manager }: { trip: Trip; projects: Option[]; employees: Option[]; manager: boolean }) {
  const known = projects.some((p) => p.id === trip.project_id);
  const opts = trip.project_id && !known ? [{ id: trip.project_id, label: `${trip.project_number ?? ""} ${trip.project_name ?? ""}` }, ...projects] : projects;
  return (
    <ResettingForm action={a.updateTrip} hidden={{ trip_id: trip.id, version: trip.version, manager: String(manager) }} submit="Uložiť jazdu" keep>
      {(e) => <>
        <F e={e} f="purpose" label="Účel jazdy" maxLength={500} defaultValue={trip.purpose ?? ""} />
        <Pick e={e} f="project_id" label="Stavba" options={opts} empty="— bez stavby —" defaultValue={trip.project_id ?? ""} />
        <Two><F e={e} f="start_place" label="Odkiaľ" defaultValue={trip.start_place ?? ""} /><F e={e} f="end_place" label="Kam" defaultValue={trip.end_place ?? ""} /></Two>
        <Two>
          <N e={e} f="reported_km" label="Km podľa vodiča" defaultValue={trip.reported_km ?? ""} />
          {manager && <N e={e} f="corrected_km" label="Opravené km" defaultValue={trip.corrected_km ?? ""} hint="Prázdne = automatický výpočet" />}
        </Two>
        {manager && <Pick e={e} f="driver_employee_id" label="Vodič" options={employees} empty="— neurčený —" defaultValue={trip.driver_employee_id ?? ""} />}
        <Check name="is_private" label="Súkromná jazda" defaultChecked={trip.is_private} />
        <F e={e} f="reason" label="Dôvod opravy" maxLength={1000} hint="Povinný pri zmene už vyplneného údaja; ostane v histórii" />
      </>}
    </ResettingForm>
  );
}

export function FuelForm({ vehicleId, vehicles, projects }: { vehicleId?: string; vehicles?: Option[]; projects: Option[] }) {
  // Rovnaké číslo pri opakovanom odoslaní (slabý signál) = jedno tankovanie; po uložení sa vygeneruje nové.
  const [clientId, setClientId] = useState(() => (typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID() : ""));
  const action: typeof a.addFuel = async (s, fd) => {
    const r = await a.addFuel(s, fd);
    if (r.ok) setClientId(crypto.randomUUID());
    return r;
  };
  return (
    <ResettingForm action={action} submit="Zapísať tankovanie">
      {(e) => <>
        <input type="hidden" name="client_id" value={clientId} suppressHydrationWarning />
        <VehiclePick e={e} vehicles={vehicles} vehicleId={vehicleId} />
        <F e={e} f="fueled_at" label="Dátum a čas" type="datetime-local" required />
        <Two><N e={e} f="liters" label="Litre" required /><N e={e} f="price_per_liter" label="Cena za liter bez DPH" /></Two>
        <Two><N e={e} f="total_net" label="Spolu bez DPH" hint="Ak zadáte cenu za liter, dopočíta sa" /><F e={e} f="station" label="Čerpacia stanica" maxLength={200} /></Two>
        <Two><N e={e} f="odometer_km" label="Stav km" /><N e={e} f="engine_hours" label="Motohodiny" /></Two>
        <Two><F e={e} f="document_number" label="Číslo bločku / faktúry" maxLength={100} /><Pick e={e} f="fuel_type" label="Druh paliva" options={FUEL} empty="podľa vozidla" /></Two>
        <Field label="Stavba" name="project_id" error={e.project_id}>
          <Select name="project_id" defaultValue="auto">
            <option value="auto">podľa pridelenia vozidla</option><option value="none">bez stavby (réžia firmy)</option>
            {projects.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
          </Select>
        </Field>
        <Check name="full_tank" label="Plná nádrž (spotreba sa počíta medzi plnými nádržami)" defaultChecked />
        <Check name="on_invoice" label="Bude na prijatej faktúre (do nákladov stavby sa zapíše až z faktúry)" />
      </>}
    </ResettingForm>
  );
}

export function CostForm({ vehicleId, vehicles, projects }: { vehicleId?: string; vehicles?: Option[]; projects: Option[] }) {
  return (
    <ResettingForm action={a.addCost} submit="Zapísať náklad">
      {(e) => <>
        <VehiclePick e={e} vehicles={vehicles} vehicleId={vehicleId} />
        <Two><Pick e={e} f="kind" label="Druh" options={Object.fromEntries(Object.entries(COST_KIND).filter(([k]) => k !== "fuel"))} defaultValue="service" />
          <F e={e} f="cost_date" label="Dátum" type="date" required defaultValue={today()} max={today()} /></Two>
        <F e={e} f="description" label="Popis" required maxLength={500} />
        <Two><N e={e} f="amount" label="Suma bez DPH" required /><F e={e} f="document_number" label="Doklad" maxLength={100} /></Two>
        <F e={e} f="supplier_name" label="Dodávateľ" maxLength={300} />
        <Pick e={e} f="project_id" label="Stavba" options={projects} empty="— bez stavby (dá sa rozdeliť neskôr) —" />
        <Check name="on_invoice" label="Je na prijatej faktúre (nezapisovať do stavby druhýkrát)" />
      </>}
    </ResettingForm>
  );
}

/** Rozdelenie nákladu na stavby: ručne alebo návrhom podľa kilometrov / motohodín. */
export function AllocateForm({ cost, projects }: { cost: FleetCost; projects: Option[] }) {
  const [rows, setRows] = useState(cost.allocations.length ? cost.allocations.map((x) => ({ p: x.project_id, amount: x.amount })) : [{ p: "", amount: "" }]);
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, start] = useTransition();
  const [state, action] = useActionState(a.allocateCost, undefined);
  const suggest = (basis: "km" | "hours") => start(async () => {
    const r = await a.proposeAllocation(cost.id, basis);
    if (!r.ok) return setMsg(r.message);
    if (r.proposal.items.length === 0) return setMsg(basis === "km" ? "V mesiaci nákladu nie sú jazdy priradené stavbám." : "V mesiaci nákladu nie sú zapísané motohodiny na stavbách.");
    setRows(r.proposal.items.map((i) => ({ p: i.project_id, amount: i.amount })));
    setMsg(Number(r.proposal.unassigned) > 0 ? `Bez stavby ostáva ${r.proposal.unassigned.replace(".", ",")} ${cost.currency}.` : null);
  });
  const set = (i: number, x: Partial<{ p: string; amount: string }>) => setRows((r) => r.map((y, j) => (j === i ? { ...y, ...x } : y)));
  return (
    <form action={action} className="flex flex-col gap-2 rounded-lg bg-slate-50 p-3">
      <input type="hidden" name="cost_id" value={cost.id} /><input type="hidden" name="version" value={cost.version} />
      <div className="flex flex-wrap gap-2">
        <Button type="button" variant="secondary" className="min-h-9 text-xs" disabled={busy} onClick={() => suggest("km")}>Navrhnúť podľa km</Button>
        <Button type="button" variant="secondary" className="min-h-9 text-xs" disabled={busy} onClick={() => suggest("hours")}>Navrhnúť podľa motohodín</Button>
      </div>
      {msg && <p className="text-xs text-slate-600">{msg}</p>}
      {rows.map((r, i) => (
        <div key={i} className="flex gap-2">
          <Select id={`p-${cost.id}-${i}`} name="alloc_project" aria-label="Stavba" value={r.p} onChange={(ev) => set(i, { p: ev.target.value })}>
            <option value="">— stavba —</option>{projects.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
          </Select>
          <Input id={`s-${cost.id}-${i}`} name="alloc_amount" aria-label="Suma" className="max-w-28" inputMode="decimal" value={r.amount} onChange={(ev) => set(i, { amount: ev.target.value })} />
          <Button type="button" variant="ghost" className="px-2" aria-label="Odobrať riadok" onClick={() => setRows((x) => x.filter((_, j) => j !== i))}>✕</Button>
        </div>
      ))}
      <div className="flex flex-wrap items-center gap-2">
        <Button type="button" variant="ghost" className="min-h-9 text-xs" onClick={() => setRows((x) => [...x, { p: "", amount: "" }])}>+ Stavba</Button>
        <SubmitButton className="min-h-9 text-xs">Uložiť rozdelenie</SubmitButton>
      </div>
      <FormMessage state={state} />
    </form>
  );
}

export function MaintenanceForm({ vehicleId, vehicles, faultId, title }: { vehicleId?: string; vehicles?: Option[]; faultId?: string; title?: string }) {
  return (
    <ResettingForm action={a.planMaintenance} hidden={faultId ? { fault_id: faultId } : undefined} submit="Naplánovať">
      {(e) => <>
        <VehiclePick e={e} vehicles={vehicles} vehicleId={vehicleId} />
        <Two><Pick e={e} f="kind" label="Druh" options={MAINT} defaultValue={faultId ? "repair" : "service"} /><F e={e} f="title" label="Názov" required minLength={2} maxLength={200} defaultValue={title} /></Two>
        <div className="grid grid-cols-3 gap-3"><F e={e} f="due_date" label="Do dátumu" type="date" /><N e={e} f="due_km" label="Pri stave km" /><N e={e} f="due_hours" label="Pri motohodinách" /></div>
        <div className="grid grid-cols-3 gap-3"><N e={e} f="interval_months" label="Opakovať po (mes.)" /><N e={e} f="interval_km" label="Opakovať po km" /><N e={e} f="interval_hours" label="Opakovať po mth" /></div>
        <F e={e} f="note" label="Poznámka" maxLength={2000} />
      </>}
    </ResettingForm>
  );
}
export function CompleteForm({ m, projects }: { m: Maintenance; projects: Option[] }) {
  return (
    <ResettingForm action={a.completeMaintenance} hidden={{ maintenance_id: m.id, version: m.version }} submit="Zapísať vykonanie">
      {(e) => <>
        <div className="grid grid-cols-3 gap-3"><F e={e} f="done_date" label="Vykonané" type="date" required defaultValue={today()} max={today()} /><N e={e} f="done_km" label="Stav km" /><N e={e} f="done_hours" label="Motohodiny" /></div>
        <Two><N e={e} f="cost_net" label="Cena bez DPH" /><F e={e} f="document_number" label="Doklad" maxLength={100} /></Two>
        <F e={e} f="supplier_name" label="Dodávateľ / servis" maxLength={300} />
        <Pick e={e} f="project_id" label="Náklad na stavbu" options={projects} empty="— bez stavby —" />
        <Check name="on_invoice" label="Je na prijatej faktúre" />
      </>}
    </ResettingForm>
  );
}

export function FaultForm({ vehicleId, vehicles }: { vehicleId?: string; vehicles?: Option[] }) {
  return (
    <ResettingForm action={a.reportFault} submit="Nahlásiť poruchu" variant="danger">
      {(e) => <>
        <VehiclePick e={e} vehicles={vehicles} vehicleId={vehicleId} />
        <F e={e} f="title" label="Čo sa stalo" required minLength={3} maxLength={200} />
        <Field label="Podrobnosti" name="description" error={e.description}><Textarea name="description" maxLength={2000} /></Field>
        <Pick e={e} f="severity" label="Závažnosť" options={{ low: SEVERITY.low, medium: SEVERITY.medium, critical: "Kritická, nedá sa jazdiť" }} defaultValue="medium" />
      </>}
    </ResettingForm>
  );
}
export function FaultStatusForm({ f }: { f: Fault }) {
  return (
    <ResettingForm action={a.updateFault} hidden={{ fault_id: f.id, version: f.version }} submit="Uložiť stav" variant="secondary" keep>
      {(e) => <Two><Pick e={e} f="status" label="Stav" options={FAULT_STATUS} defaultValue={f.status} /><F e={e} f="resolution" label="Riešenie" defaultValue={f.resolution ?? ""} maxLength={2000} /></Two>}
    </ResettingForm>
  );
}
export function WorkForm({ vehicleId, vehicles, projects, employees }: { vehicleId?: string; vehicles?: Option[]; projects: Option[]; employees: Option[] }) {
  return (
    <ResettingForm action={a.addWork} submit="Zapísať motohodiny">
      {(e) => <>
        <VehiclePick e={e} vehicles={vehicles} vehicleId={vehicleId} />
        <Pick e={e} f="project_id" label="Stavba" options={projects} empty="— vyberte —" required />
        <div className="grid grid-cols-3 gap-3"><F e={e} f="work_date" label="Dátum" type="date" required defaultValue={today()} max={today()} /><N e={e} f="hours" label="Motohodiny" required /><N e={e} f="idle_hours" label="Z toho prestoje" defaultValue="0" /></div>
        {employees.length > 0 && <Pick e={e} f="operator_employee_id" label="Obsluha" options={employees} empty="— neurčená —" />}
        <F e={e} f="description" label="Práca" maxLength={500} />
      </>}
    </ResettingForm>
  );
}

/** Akcia, ktorá vyžaduje dôvod (zrušenie nákladu, jazdy, uzavretie upozornenia). */
export function ReasonForm({ kind, fields, label, submit }: { kind: "cost" | "trip" | "alert"; fields: Record<string, string | number>; label: string; submit: string }) {
  const [state, action] = useActionState({ cost: a.cancelCost, trip: a.cancelTrip, alert: a.resolveAlert }[kind], undefined);
  return (
    <details className="text-xs">
      <summary className="cursor-pointer font-semibold text-accent-700">{label}</summary>
      <form action={action} className="mt-2 flex items-start gap-2">
        {Object.entries(fields).map(([k, v]) => <input key={k} type="hidden" name={k} value={v} />)}
        <input name="reason" required minLength={3} maxLength={1000} placeholder={kind === "alert" ? "Výsledok preverenia" : "Dôvod"} aria-label={kind === "alert" ? "Výsledok preverenia" : "Dôvod"} className="min-h-9 w-44 rounded border border-slate-300 px-2" />
        <SubmitButton variant="secondary" className="min-h-9 px-2 text-xs" pendingText="…">{submit}</SubmitButton>
      </form>
      {state && !state.ok && <div className="mt-1"><FormMessage state={state} /></div>}
    </details>
  );
}

const DAYS = ["Po", "Ut", "St", "Št", "Pi", "So", "Ne"];
export function SettingsForm({ s }: { s: FleetSettings }) {
  return (
    <ResettingForm action={a.saveSettings} hidden={{ version: s.version }} submit="Uložiť pravidlá" keep>
      {(e) => <>
        <fieldset className="flex flex-col gap-3">
          <legend className="mb-1 font-semibold">Účel a informovanie pracovníkov</legend>
          <Field label="Účel sledovania" name="purpose" error={e.purpose} hint="Text uvidí vodič v aplikácii. Napr. evidencia jázd a ochrana majetku firmy."><Textarea name="purpose" maxLength={2000} defaultValue={s.purpose ?? ""} /></Field>
          <F e={e} f="legal_basis" label="Právny základ" maxLength={1000} defaultValue={s.legal_basis ?? ""} hint="Napr. oprávnený záujem po vykonaní testu proporcionality" />
          <F e={e} f="workers_informed_on" label="Pracovníci boli informovaní dňa" type="date" defaultValue={s.workers_informed_on ?? ""} />
          <Check name="tracking_enabled" label="Zapnúť príjem GPS polôh. Bez účelu, právneho základu a dátumu informovania sa nedá zapnúť." defaultChecked={s.tracking_enabled} />
        </fieldset>
        <fieldset className="flex flex-col gap-3">
          <legend className="mb-1 font-semibold">Prevádzkový čas</legend>
          <div className="flex flex-wrap gap-3">{DAYS.map((d, i) => <label key={d} className="flex items-center gap-1.5 text-sm"><input type="checkbox" name="work_days" value={i + 1} defaultChecked={s.work_days.includes(i + 1)} className="h-5 w-5" />{d}</label>)}</div>
          <Two><F e={e} f="work_from" label="Od" type="time" required defaultValue={s.work_from.slice(0, 5)} /><F e={e} f="work_to" label="Do" type="time" required defaultValue={s.work_to.slice(0, 5)} /></Two>
          <p className="text-xs text-slate-500">Polohy mimo prevádzkového času sa vôbec neukladajú.</p>
        </fieldset>
        <fieldset className="grid gap-3 sm:grid-cols-3">
          <legend className="mb-1 font-semibold">Uchovávanie a hranice upozornení</legend>
          <N e={e} f="retention_days" label="Podrobné polohy (dni)" required defaultValue={s.retention_days} />
          <N e={e} f="trip_location_days" label="Miesta jázd (dni)" required defaultValue={s.trip_location_days} />
          <N e={e} f="offline_minutes" label="Offline po (min)" required defaultValue={s.offline_minutes} />
          <N e={e} f="trip_gap_minutes" label="Koniec jazdy po státí (min)" required defaultValue={s.trip_gap_minutes} />
          <N e={e} f="min_trip_km" label="Najkratšia jazda (km)" required defaultValue={s.min_trip_km} />
          <N e={e} f="km_tolerance_pct" label="Tolerancia km (%)" required defaultValue={s.km_tolerance_pct} />
          <N e={e} f="consumption_tolerance_pct" label="Tolerancia spotreby (%)" required defaultValue={s.consumption_tolerance_pct} />
          <N e={e} f="fuel_drop_liters" label="Pokles paliva (l)" required defaultValue={s.fuel_drop_liters} />
          <N e={e} f="warn_days" label="Servis vopred (dni)" required defaultValue={s.warn_days} />
          <N e={e} f="warn_km" label="Servis vopred (km)" required defaultValue={s.warn_km} />
          <N e={e} f="warn_hours" label="Servis vopred (mth)" required defaultValue={s.warn_hours} />
        </fieldset>
      </>}
    </ResettingForm>
  );
}
export function AckButton() {
  const [state, action] = useActionState(a.acknowledgeNotice, undefined);
  return <form action={action} className="flex flex-col gap-2"><FormMessage state={state} /><SubmitButton>Prečítal/a som si informáciu</SubmitButton></form>;
}

function Token({ state }: { state: a.TokenState | undefined }) {
  if (!state) return null;
  if (!state.token) return <FormMessage state={state} />;
  return (
    <Alert tone="warn">
      <p>{state.message}</p>
      <code className="mt-2 block select-all break-all rounded bg-surface p-2 text-xs text-slate-900">{state.token}</code>
      <Button type="button" variant="secondary" className="mt-2 min-h-9 text-xs" onClick={() => navigator.clipboard.writeText(state.token ?? "")}>Kopírovať</Button>
    </Alert>
  );
}
const SOURCES = { gps: "GPS jednotka", can: "CAN zbernica", obd: "OBD", external: "Externý senzor", api: "Telematika (API)" };
export function DeviceForm({ vehicles, d }: { vehicles: Option[]; d?: Device }) {
  return (
    <ResettingForm action={a.saveDevice} hidden={d ? { device_id: d.id, version: d.version } : undefined} submit={d ? "Uložiť" : "Pridať zariadenie"} keep={!!d} variant={d ? "secondary" : "primary"}>
      {(e) => <>
        <div className="grid gap-3 sm:grid-cols-2"><F e={e} f="external_id" label="IMEI / ID zariadenia" required maxLength={64} defaultValue={d?.external_id} /><F e={e} f="name" label="Názov" maxLength={100} defaultValue={d?.name ?? ""} /></div>
        <div className="grid gap-3 sm:grid-cols-2"><Pick e={e} f="vehicle_id" label="Vozidlo" options={vehicles} empty="— nepriradené —" defaultValue={d?.vehicle_id ?? ""} /><Pick e={e} f="fuel_source" label="Zdroj údaja o palive" options={SOURCES} defaultValue={d?.fuel_source ?? "gps"} /></div>
        {d && <Check name="is_active" label="Zariadenie je aktívne" defaultChecked={d.is_active} />}
      </>}
    </ResettingForm>
  );
}
export function DeviceTokenForm({ deviceId, has }: { deviceId: string; has: boolean }) {
  const [state, action] = useActionState(a.rotateToken, undefined);
  return (
    <form action={action} className="flex flex-col gap-2" onSubmit={(e) => { if (has && !window.confirm("Starý token prestane ihneď platiť. Pokračovať?")) e.preventDefault(); }}>
      <input type="hidden" name="device_id" value={deviceId} />
      <Token state={state} /><SubmitButton variant="secondary" className="min-h-9 text-xs">{has ? "Vytvoriť nový token" : "Vytvoriť token"}</SubmitButton>
    </form>
  );
}
export function GatewayForm() {
  const [state, action] = useActionState(a.createGateway, undefined);
  return (
    <form action={action} className="flex flex-col gap-3">
      <Token state={state} />
      <Two><F e={state?.errors ?? {}} f="name" label="Názov" required minLength={2} maxLength={100} placeholder="Traccar" />
        <Pick e={{}} f="kind" label="Typ" options={{ traccar: "Traccar", webhook: "Webhook telematiky", api: "API", mqtt: "MQTT most", tcp: "TCP most (Teltonika)" }} defaultValue="traccar" /></Two>
      <SubmitButton>Vytvoriť bránu</SubmitButton>
    </form>
  );
}
export function ImportForm({ devices }: { devices: Option[] }) {
  return (
    <ResettingForm action={a.importPositions} submit="Importovať polohy" variant="secondary">
      {(e) => <>
        <Pick e={e} f="device_id" label="Zariadenie" options={devices} empty="— vyberte —" required />
        <Field label="Súbor CSV" name="file" hint="Stĺpce: čas, šírka, dĺžka; voliteľne rýchlosť, tachometer, palivo. Najviac 4 MB."><Input name="file" type="file" accept=".csv,text/csv" required className="py-2" /></Field>
      </>}
    </ResettingForm>
  );
}
