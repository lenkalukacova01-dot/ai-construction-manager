"use client";
import { useActionState, useEffect, useState, useTransition } from "react";
import {
  addTablet, correctEvent, createTransfer, decideTransfer, issuePin, newTabletCode, revealPin, savePanelSettings, updateTablet, type SecretState,
} from "@/app/(app)/panel-actions";
import { KIND_LABEL, type Device, type EventKind, type PanelSettings } from "@/lib/types-panel";
import { FormMessage } from "./form-message";
import { PlainForm } from "./plain-form";
import { Alert, Button, Field, Input, Select, Textarea } from "./ui";

type Opt = { id: string; label: string };
const Options = ({ items, empty }: { items: Opt[]; empty?: string }) => <>{empty !== undefined && <option value="">{empty}</option>}{items.map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}</>;
const localNow = (iso: string) => new Date(iso).toLocaleString("sv-SE", { timeZone: "Europe/Bratislava" }).slice(0, 16).replace(" ", "T");
const Reason = ({ error, id }: { error?: string; id: string }) => (
  <Field label="Dôvod opravy" name={id} error={error} hint="Uloží sa do histórie. Pôvodný záznam sa nezmaže."><Input id={id} name="reason" required minLength={3} maxLength={500} /></Field>
);

export function AddEventForm({ employees, projects, employeeId, projectId, at }: { employees: Opt[]; projects: Opt[]; employeeId?: string; projectId?: string; at?: string | null }) {
  const [kind, setKind] = useState<EventKind>("out");
  return (
    <PlainForm action={correctEvent} hidden={{ action: "add", ...(employeeId ? { employee_id: employeeId } : {}) }} submit="Doplniť záznam" reset>
      {(e) => <>
        {!employeeId && <Field label="Pracovník" name="employee_id" error={e.employee_id}><Select name="employee_id" required defaultValue=""><Options items={employees} empty="— vyberte —" /></Select></Field>}
        <Field label="Záznam" name="kind" error={e.kind}><Select name="kind" value={kind} onChange={(x) => setKind(x.target.value as EventKind)}>
          {(Object.keys(KIND_LABEL) as EventKind[]).map((k) => <option key={k} value={k}>{KIND_LABEL[k]}</option>)}</Select></Field>
        <Field label="Stavba" name="project_id" error={e.project_id}><Select name="project_id" required defaultValue={projectId ?? ""}><Options items={projects} empty="— vyberte —" /></Select></Field>
        {kind === "transfer" && <Field label="Cieľová stavba" name="to_project_id" error={e.to_project_id}><Select name="to_project_id" required defaultValue=""><Options items={projects} empty="— vyberte —" /></Select></Field>}
        <Field label="Kedy" name="occurred_at" error={e.occurred_at}><Input type="datetime-local" name="occurred_at" required defaultValue={at ? localNow(at) : undefined} /></Field>
        <Reason id="reason-add" error={e.reason} />
      </>}
    </PlainForm>
  );
}

/** Oprava jedného záznamu: iný čas, zneplatnenie, alebo potvrdenie sporného záznamu. */
export function EventFix({ eventId, at, review }: { eventId: string; at: string; review: boolean }) {
  const [open, setOpen] = useState<"move" | "void" | "confirm" | null>(null);
  if (!open) return (
    <div className="flex flex-wrap gap-1">
      {review && <Button variant="secondary" onClick={() => setOpen("confirm")}>Potvrdiť…</Button>}
      <Button variant="ghost" onClick={() => setOpen("move")}>Zmeniť čas…</Button>
      <Button variant="ghost" onClick={() => setOpen("void")}>Zneplatniť…</Button>
    </div>
  );
  return (
    <div className="w-full max-w-sm rounded-lg border border-slate-200 p-3 text-left">
      <PlainForm action={correctEvent} hidden={{ action: open, event_id: eventId }} submit={open === "move" ? "Uložiť čas" : open === "void" ? "Zneplatniť" : "Potvrdiť záznam"}>
        {(e) => <>
          {open === "move" && <Field label="Správny čas" name={`at-${eventId}`} error={e.occurred_at}><Input id={`at-${eventId}`} type="datetime-local" name="occurred_at" required defaultValue={localNow(at)} /></Field>}
          <Reason id={`reason-${eventId}`} error={e.reason} />
        </>}
      </PlainForm>
      <Button variant="ghost" className="mt-1" onClick={() => setOpen(null)}>Zrušiť</Button>
    </div>
  );
}

export function TransferForm({ orgId, employees, projects, today }: { orgId: string; employees: Opt[]; projects: Opt[]; today: string }) {
  return (
    <PlainForm action={createTransfer} hidden={{ org_id: orgId }} submit="Preložiť" reset>
      {(e) => <>
        <Field label="Pracovník" name="employee_id" error={e.employee_id}><Select name="employee_id" required defaultValue=""><Options items={employees} empty="— vyberte —" /></Select></Field>
        <Field label="Na stavbu" name="to_project_id" error={e.to_project_id}><Select name="to_project_id" required defaultValue=""><Options items={projects} empty="— vyberte —" /></Select></Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Od" name="starts_on" error={e.starts_on}><Input type="date" name="starts_on" required defaultValue={today} /></Field>
          <Field label="Do" name="ends_on" error={e.ends_on} hint="Prázdne = natrvalo"><Input type="date" name="ends_on" /></Field>
        </div>
        <Field label="Dôvod" name="reason" error={e.reason}><Input name="reason" maxLength={500} /></Field>
      </>}
    </PlainForm>
  );
}
export function TransferDecide({ id }: { id: string }) {
  const [state, action, pending] = useActionState(decideTransfer, undefined);
  const [rejecting, setRejecting] = useState(false);
  return (
    <form action={action} className="flex flex-wrap items-center gap-2">
      <input type="hidden" name="transfer_id" value={id} />
      {!rejecting ? <>
        <Button name="approve" value="true" disabled={pending}>Schváliť</Button>
        <Button type="button" variant="ghost" onClick={() => setRejecting(true)}>Zamietnuť…</Button>
      </> : <>
        <Input id={`rej-${id}`} name="reason" required minLength={3} maxLength={500} placeholder="Dôvod zamietnutia" aria-label="Dôvod zamietnutia" className="w-56" />
        <Button name="approve" value="false" variant="secondary" disabled={pending}>Zamietnuť</Button>
        <Button type="button" variant="ghost" onClick={() => setRejecting(false)}>Späť</Button>
      </>}
      {state && !state.ok && <div className="basis-full"><FormMessage state={state} /></div>}
    </form>
  );
}

function Secret({ s, label }: { s: SecretState; label: string }) {
  return s.secret ? <p className="rounded-lg bg-navy-950 px-4 py-3 text-center text-white"><span className="block text-xs text-slate-300">{label}</span><span className="text-2xl font-bold tracking-widest">{s.secret}</span></p> : null;
}
export function AddTabletForm({ orgId, projects }: { orgId: string; projects: Opt[] }) {
  return (
    <PlainForm action={addTablet} hidden={{ org_id: orgId }} submit="Pridať tablet" reset result={(s) => <Secret s={s} label="Párovací kód pre tablet" />}>
      {(e) => <>
        <Field label="Názov tabletu" name="name" error={e.name}><Input name="name" required minLength={2} maxLength={100} placeholder="napr. Tablet pri vstupe" /></Field>
        <Field label="Stavba" name="project_id" error={e.project_id}><Select name="project_id" required defaultValue=""><Options items={projects} empty="— vyberte —" /></Select></Field>
      </>}
    </PlainForm>
  );
}
function SecretButton({ action, fields, label, secretLabel, confirm }: {
  action: (s: SecretState | undefined, fd: FormData) => Promise<SecretState>; fields: Record<string, string>; label: string; secretLabel: string; confirm?: string;
}) {
  const [state, formAction, pending] = useActionState(action, undefined);
  return (
    <form action={formAction} className="flex flex-col gap-2" onSubmit={(e) => { if (confirm && !window.confirm(confirm)) e.preventDefault(); }}>
      {Object.entries(fields).map(([k, v]) => <input key={k} type="hidden" name={k} value={v} />)}
      {state?.ok && <Secret s={state} label={secretLabel} />}
      {state && <FormMessage state={state} />}
      <div><Button variant="secondary" disabled={pending}>{pending ? "Pracujem…" : label}</Button></div>
    </form>
  );
}
export const PinButton = ({ employeeId, has }: { employeeId: string; has: boolean }) => (
  <SecretButton action={issuePin} fields={{ employee_id: employeeId }} label={has ? "Vydať nový PIN" : "Vydať PIN"} secretLabel="PIN pracovníka"
    confirm={has ? "Doterajší PIN prestane platiť. Vydať nový?" : undefined} />
);
/** Odkrytie PIN kódu pre vlastníka. Po 30 sekundách sa sám skryje. */
export function RevealPin({ employeeId }: { employeeId: string }) {
  const [shown, setShown] = useState<{ pin?: string; message?: string }>({});
  const [pending, start] = useTransition();
  useEffect(() => { if (!shown.pin) return; const t = window.setTimeout(() => setShown({}), 30_000); return () => clearTimeout(t); }, [shown]);
  return (
    <div className="flex flex-wrap items-center gap-2">
      {shown.pin && <span role="status" aria-label="PIN pracovníka" className="rounded-lg bg-navy-950 px-3 py-1.5 text-lg font-bold tracking-widest text-white">{shown.pin}</span>}
      <Button type="button" variant="ghost" disabled={pending} onClick={() => (shown.pin ? setShown({}) : start(async () => setShown(await revealPin(employeeId))))}>
        {pending ? "Pracujem…" : shown.pin ? "Skryť" : "Zobraziť PIN"}</Button>
      {shown.message && <p role="alert" className="basis-full text-sm text-crit-600">{shown.message}</p>}
    </div>
  );
}
export function TabletRow({ d, projects }: { d: Device; projects: Opt[] }) {
  const [edit, setEdit] = useState(false);
  if (!edit) return <Button variant="ghost" onClick={() => setEdit(true)}>Upraviť…</Button>;
  return (
    <div className="flex w-72 flex-col gap-4 whitespace-normal rounded-lg border border-slate-200 p-3">
      <PlainForm action={updateTablet} hidden={{ device_id: d.id }} submit="Uložiť">
        {(e) => <>
          <Field label="Názov" name={`n-${d.id}`} error={e.name}><Input id={`n-${d.id}`} name="name" required minLength={2} maxLength={100} defaultValue={d.name} /></Field>
          <Field label="Stavba" name={`p-${d.id}`} error={e.project_id}><Select id={`p-${d.id}`} name="project_id" defaultValue={d.project_id}>
            <Options items={projects.some((p) => p.id === d.project_id) ? projects : [{ id: d.project_id, label: d.project_name }, ...projects]} /></Select></Field>
        </>}
      </PlainForm>
      <SecretButton action={newTabletCode} fields={{ device_id: d.id }} label="Nový párovací kód" secretLabel="Párovací kód" />
      <Button variant="ghost" onClick={() => setEdit(false)}>Zavrieť</Button>
    </div>
  );
}

export function PanelSettingsForm({ orgId, s }: { orgId: string; s: PanelSettings }) {
  const [photo, setPhoto] = useState(s.photo_enabled);
  const hours = (v: string | null) => (v === null ? "" : String(Number(v)).replace(".", ","));
  return (
    <PlainForm action={savePanelSettings} hidden={{ org_id: orgId }} submit="Uložiť nastavenie">
      {(e) => <>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          <Field label="Koho tablet ukazuje" name="roster_scope" error={e.roster_scope}><Select name="roster_scope" defaultValue={s.roster_scope}>
            <option value="all">Celú firmu, stavbu navrchu</option><option value="assigned">Iba pridelených na stavbu</option></Select></Field>
          <Field label="Zaokrúhlenie hodín" name="rounding_minutes" error={e.rounding_minutes}><Select name="rounding_minutes" defaultValue={s.rounding_minutes}>
            <option value={0}>Na minútu</option><option value={5}>Na 5 minút</option><option value={10}>Na 10 minút</option><option value={15}>Na 15 minút</option></Select></Field>
          <Field label="Upozorniť na chýbajúci odchod po (h)" name="max_shift_hours" error={e.max_shift_hours}><Input type="number" name="max_shift_hours" min={8} max={24} required defaultValue={s.max_shift_hours} /></Field>
          <Field label="Automatická prestávka (min)" name="auto_break_minutes" error={e.auto_break_minutes} hint="0 = vypnuté. Odpočíta sa, ak pracovník prestávku nezapísal."><Input type="number" name="auto_break_minutes" min={0} max={120} required defaultValue={s.auto_break_minutes} /></Field>
          <Field label="Prestávka až po (h)" name="auto_break_after_hours" error={e.auto_break_after_hours}><Input name="auto_break_after_hours" inputMode="decimal" defaultValue={hours(s.auto_break_after_hours)} /></Field>
          <Field label="Nadčas po (h za deň)" name="overtime_after_hours" error={e.overtime_after_hours} hint="Prázdne = nadčas sa sám neoddeľuje"><Input name="overtime_after_hours" inputMode="decimal" defaultValue={hours(s.overtime_after_hours)} /></Field>
        </div>
        <Field label="Informácia o spracúvaní údajov na tablete" name="privacy_notice" error={e.privacy_notice} hint="Napr. kontakt na zodpovednú osobu a práva zamestnanca.">
          <Textarea name="privacy_notice" maxLength={4000} defaultValue={s.privacy_notice ?? ""} /></Field>
        <fieldset className="flex flex-col gap-3 rounded-lg border border-slate-200 p-4">
          <legend className="px-1 text-sm font-semibold text-slate-900">Fotografia pri príchode a odchode</legend>
          <label className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" name="photo_enabled" checked={photo} onChange={(x) => setPhoto(x.target.checked)} /> Fotiť prednou kamerou tabletu</label>
          {photo ? <>
            <Alert tone="warn">Pred zapnutím si nechajte právne posúdiť, či je fotografovanie nevyhnutné a na akom právnom základe stojí. Aplikácia tvár nerozpoznáva a fotky po uplynutí lehoty maže.</Alert>
            <Field label="Účel" name="photo_purpose" error={e.photo_purpose}><Input name="photo_purpose" required maxLength={1000} defaultValue={s.photo_purpose ?? ""} placeholder="napr. overenie, že príchod zapísal samotný pracovník" /></Field>
            <Field label="Právny základ" name="photo_legal_basis" error={e.photo_legal_basis}><Input name="photo_legal_basis" required maxLength={1000} defaultValue={s.photo_legal_basis ?? ""} /></Field>
            <Field label="Zmazať po (dni)" name="photo_retention_days" error={e.photo_retention_days}><Input type="number" name="photo_retention_days" min={1} max={365} required defaultValue={s.photo_retention_days} className="sm:w-40" /></Field>
            <label className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" name="photo_on_transfer" defaultChecked={s.photo_on_transfer} /> Fotiť aj pri presune na inú stavbu</label>
            {s.photo_enabled && s.photo_confirmed_by_name && <p className="text-xs text-slate-500">Právne posúdenie potvrdil(a): {s.photo_confirmed_by_name}</p>}
            {!s.photo_enabled && <label className="flex min-h-11 items-center gap-2 text-sm font-medium"><input type="checkbox" name="photo_confirm" required /> Potvrdzujem, že fotografovanie bolo právne posúdené a zamestnanci boli informovaní</label>}
          </> : <input type="hidden" name="photo_retention_days" value={s.photo_retention_days} />}
        </fieldset>
      </>}
    </PlainForm>
  );
}
