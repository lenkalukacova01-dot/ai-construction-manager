"use client";
import { useActionState, useEffect, useRef, useState } from "react";
import { addDocument, addHoliday, answerLeave, askLeave, decideLeave, requestLeave, saveBalance, saveCard, saveHrSettings } from "@/app/(app)/hr-actions";
import type { FormState } from "@/lib/api";
import {
  DOC_TYPE_LABEL, EMPLOYMENT_STATUS_LABEL, LEAVE_TYPES, LEAVE_TYPE_LABEL, type Card, type DocType, type EmploymentStatus,
} from "@/lib/types-hr";
import { Button, Field, Input, Select, Textarea } from "./ui";
import { SubmitButton } from "./submit-button";
import { FormMessage } from "./form-message";

function useResetOnOk(state: FormState | undefined) {
  const ref = useRef<HTMLFormElement>(null);
  useEffect(() => { if (state?.ok) ref.current?.reset(); }, [state]);
  return ref;
}

export function CardForm({ employeeId, card, colleagues }: { employeeId: string; card: Card | null; colleagues: { id: string; name: string }[] }) {
  const [state, action] = useActionState(saveCard, undefined);
  const e = state?.errors ?? {};
  const pct = card ? String(Math.round(Number(card.work_fraction) * 1000) / 10).replace(".", ",") : "100";
  return (
    <form action={action} className="flex flex-col gap-3">
      <input type="hidden" name="employee_id" value={employeeId} />
      {card && <input type="hidden" name="version" value={card.version} />}
      <FormMessage state={state} />
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Organizačná jednotka" name="department" error={e.department}><Input name="department" maxLength={100} defaultValue={card?.department ?? ""} placeholder="napr. Partia murárov" /></Field>
        <Field label="Nadriadený" name="supervisor_id" error={e.supervisor_id}>
          <Select name="supervisor_id" defaultValue={card?.supervisor_id ?? ""}><option value="">— nikto —</option>
            {colleagues.filter((c) => c.id !== employeeId).map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</Select>
        </Field>
        <Field label="Dátum nástupu" name="hire_date" error={e.hire_date}><Input type="date" name="hire_date" defaultValue={card?.hire_date ?? ""} /></Field>
        <Field label="Stav pracovného pomeru" name="employment_status" error={e.employment_status}>
          <Select name="employment_status" defaultValue={card?.employment_status ?? "active"}>
            {(Object.keys(EMPLOYMENT_STATUS_LABEL) as EmploymentStatus[]).map((s) => <option key={s} value={s}>{EMPLOYMENT_STATUS_LABEL[s]}</option>)}
          </Select>
        </Field>
        <Field label="Dátum skončenia" name="termination_date" error={e.termination_date}><Input type="date" name="termination_date" defaultValue={card?.termination_date ?? ""} /></Field>
        <Field label="Druh zmluvy" name="contract_type" error={e.contract_type}><Input name="contract_type" maxLength={100} defaultValue={card?.contract_type ?? ""} placeholder="na dobu neurčitú" /></Field>
        <Field label="Úväzok %" name="work_fraction_pct" error={e.work_fraction}><Input name="work_fraction_pct" inputMode="decimal" defaultValue={pct} /></Field>
        <Field label="Týždenný pracovný čas (h)" name="weekly_hours" error={e.weekly_hours}><Input name="weekly_hours" inputMode="decimal" defaultValue={card?.weekly_hours ?? ""} placeholder="40" /></Field>
      </div>
      <Field label="Pracovný rozvrh" name="work_schedule" error={e.work_schedule}><Input name="work_schedule" maxLength={200} defaultValue={card?.work_schedule ?? ""} placeholder="Po–Pi 7:00–15:30" /></Field>
      <Field label="Odborná kvalifikácia" name="qualification" error={e.qualification}><Textarea name="qualification" maxLength={2000} defaultValue={card?.qualification ?? ""} /></Field>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Telefón" name="phone" error={e.phone}><Input name="phone" type="tel" maxLength={30} defaultValue={card?.phone ?? ""} /></Field>
        <Field label="E-mail" name="email" error={e.email}><Input name="email" type="email" maxLength={254} defaultValue={card?.email ?? ""} /></Field>
      </div>
      <Field label="Kontakt v núdzi" name="emergency_contact" error={e.emergency_contact}><Input name="emergency_contact" maxLength={200} defaultValue={card?.emergency_contact ?? ""} /></Field>
      <Field label="Poznámka" name="note" error={e.note}><Textarea name="note" maxLength={2000} defaultValue={card?.note ?? ""} /></Field>
      <SubmitButton>Uložiť kartu</SubmitButton>
    </form>
  );
}

export function DocumentForm({ employeeId }: { employeeId: string }) {
  const [state, action] = useActionState(addDocument, undefined);
  const ref = useResetOnOk(state);
  const e = state?.errors ?? {};
  return (
    <form ref={ref} action={action} className="flex flex-col gap-3">
      <input type="hidden" name="employee_id" value={employeeId} />
      <FormMessage state={state} />
      <Field label="Typ dokladu" name="doc_type" error={e.doc_type}>
        <Select name="doc_type" defaultValue="bozp_training">
          {(Object.keys(DOC_TYPE_LABEL) as DocType[]).map((t) => <option key={t} value={t}>{DOC_TYPE_LABEL[t]}</option>)}
        </Select>
      </Field>
      <Field label="Názov" name="title" error={e.title}><Input name="title" required minLength={2} maxLength={200} placeholder="napr. Školenie práce vo výškach" /></Field>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Číslo" name="doc_number" error={e.doc_number}><Input name="doc_number" maxLength={60} /></Field>
        <Field label="Vydal" name="issuer" error={e.issuer}><Input name="issuer" maxLength={200} /></Field>
        <Field label="Vydaný" name="issued_on" error={e.issued_on}><Input type="date" name="issued_on" /></Field>
        <Field label="Platný do" name="valid_until" error={e.valid_until} hint="Prázdne = bez obmedzenia"><Input type="date" name="valid_until" /></Field>
      </div>
      <Field label="Poznámka" name="note" error={e.note}><Textarea name="note" maxLength={2000} /></Field>
      <SubmitButton>Pridať doklad</SubmitButton>
    </form>
  );
}

export function BalanceForm({ employeeId, year, entitlement, carried }: { employeeId: string; year: number; entitlement: string | null; carried: string }) {
  const [state, action] = useActionState(saveBalance, undefined);
  return (
    <form action={action} className="flex flex-wrap items-end gap-2">
      <input type="hidden" name="employee_id" value={employeeId} />
      <input type="hidden" name="year" value={year} />
      <label className="text-xs text-slate-500">Nárok (dni)<Input name="entitlement_days" inputMode="decimal" required defaultValue={entitlement?.replace(".", ",") ?? ""} className="mt-0.5 w-24" /></label>
      <label className="text-xs text-slate-500">Prenesené z min. roka<Input name="carried_over_days" inputMode="decimal" defaultValue={carried.replace(".", ",")} className="mt-0.5 w-24" /></label>
      <SubmitButton variant="secondary" pendingText="Ukladám…">Uložiť nárok</SubmitButton>
      {state && <div className="basis-full"><FormMessage state={state} /></div>}
    </form>
  );
}

export function LeaveForm({ orgId, employees }: { orgId: string; employees?: { id: string; name: string }[] }) {
  const [state, action] = useActionState(requestLeave, undefined);
  const ref = useResetOnOk(state);
  const [half, setHalf] = useState(false);
  const e = state?.errors ?? {};
  return (
    <form ref={ref} action={action} className="flex flex-col gap-3" onReset={() => setHalf(false)}>
      <input type="hidden" name="org_id" value={orgId} />
      <FormMessage state={state} />
      {employees && employees.length > 0 && (
        <Field label="Za zamestnanca" name="employee_id" hint="Iba HR môže zadať žiadosť za iného.">
          <Select name="employee_id" defaultValue=""><option value="">— za seba —</option>{employees.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</Select>
        </Field>
      )}
      <Field label="Druh" name="leave_type" error={e.leave_type}>
        <Select name="leave_type" defaultValue="vacation">{LEAVE_TYPES.map((t) => <option key={t} value={t}>{LEAVE_TYPE_LABEL[t]}</option>)}</Select>
      </Field>
      <label className="flex items-center gap-2 text-sm text-slate-700">
        <input type="checkbox" name="half_day" checked={half} onChange={(ev) => setHalf(ev.target.checked)} /> Iba poldeň
      </label>
      <div className="grid grid-cols-2 gap-3">
        <Field label={half ? "Dátum" : "Od"} name="date_from" error={e.date_from}><Input type="date" name="date_from" required /></Field>
        {!half && <Field label="Do" name="date_to" error={e.date_to}><Input type="date" name="date_to" required /></Field>}
      </div>
      <Field label="Dôvod / poznámka" name="note" error={e.note} hint="Vidí ju iba HR, nie stavbyvedúci.">
        <Textarea name="note" maxLength={1000} />
      </Field>
      <SubmitButton>Odoslať žiadosť</SubmitButton>
    </form>
  );
}

/** Schválenie jedným klikom, zamietnutie s povinným dôvodom, alebo otázka žiadateľovi. */
export function DecideForm({ leaveId }: { leaveId: string }) {
  const [mode, setMode] = useState<"reject" | "ask" | null>(null);
  const [state, action, pending] = useActionState(async (s: FormState | undefined, fd: FormData) => {
    const r = await (fd.get("ask") ? askLeave(s, fd) : decideLeave(s, fd));
    if (r.ok) setMode(null);
    return r;
  }, undefined);
  const label = mode === "ask" ? "Čo má pracovník doplniť" : "Dôvod zamietnutia";
  return (
    <form action={action} className="flex flex-wrap items-center gap-2">
      <input type="hidden" name="leave_id" value={leaveId} />
      {!mode ? (
        <>
          <Button name="approve" value="true" disabled={pending}>{pending ? "Pracujem…" : "Schváliť"}</Button>
          <Button type="button" variant="ghost" onClick={() => setMode("ask")}>Vyžiadať doplnenie…</Button>
          <Button type="button" variant="ghost" onClick={() => setMode("reject")}>Zamietnuť…</Button>
        </>
      ) : (
        <>
          <Input key={mode} id={`reason-${leaveId}`} name="reason" required minLength={3} maxLength={500} placeholder={label} aria-label={label} className="w-64" />
          {mode === "ask" ? <Button name="ask" value="1" variant="secondary" disabled={pending}>Odoslať otázku</Button>
            : <Button name="approve" value="false" variant="secondary" disabled={pending}>Zamietnuť</Button>}
          <Button type="button" variant="ghost" onClick={() => setMode(null)}>Späť</Button>
        </>
      )}
      {state && !state.ok && <div className="basis-full"><FormMessage state={state} /></div>}
    </form>
  );
}
export function AnswerForm({ leaveId }: { leaveId: string }) {
  const [state, action, pending] = useActionState(answerLeave, undefined);
  return (
    <form action={action} className="mt-2 flex flex-wrap items-center gap-2">
      <input type="hidden" name="leave_id" value={leaveId} />
      <Input id={`answer-${leaveId}`} name="answer" required maxLength={1000} placeholder="Vaša odpoveď" aria-label="Vaša odpoveď" className="w-64" />
      <Button variant="secondary" disabled={pending}>Odpovedať</Button>
      {state && !state.ok && <div className="basis-full"><FormMessage state={state} /></div>}
    </form>
  );
}

export function HolidayForm({ orgId }: { orgId: string }) {
  const [state, action] = useActionState(addHoliday, undefined);
  const ref = useResetOnOk(state);
  return (
    <form ref={ref} action={action} className="flex flex-wrap items-end gap-2">
      <input type="hidden" name="org_id" value={orgId} />
      <label className="text-xs text-slate-500">Dátum<Input type="date" name="day" required className="mt-0.5" /></label>
      <label className="text-xs text-slate-500">Názov<Input name="name" required minLength={2} maxLength={100} placeholder="napr. Firemné voľno" className="mt-0.5 w-56" /></label>
      <SubmitButton variant="secondary">Pridať deň</SubmitButton>
      {state && <div className="basis-full"><FormMessage state={state} /></div>}
    </form>
  );
}

export function HrSettingsForm({ orgId, days }: { orgId: string; days: number }) {
  const [state, action] = useActionState(saveHrSettings, undefined);
  return (
    <form action={action} className="flex flex-wrap items-end gap-2">
      <input type="hidden" name="org_id" value={orgId} />
      <label className="text-xs text-slate-500">Upozorniť koľko dní pred koncom platnosti
        <Input type="number" name="expiry_warning_days" min={1} max={365} required defaultValue={days} className="mt-0.5 w-28" /></label>
      <SubmitButton variant="secondary">Uložiť</SubmitButton>
      {state && <div className="basis-full"><FormMessage state={state} /></div>}
    </form>
  );
}
