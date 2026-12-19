"use client";
import { useActionState, useEffect, useRef } from "react";
import { logHours } from "@/app/(app)/attendance-actions";
import { WORK_TYPES, WORK_TYPE_LABEL } from "@/lib/types-workforce";
import { Field, Input, Select } from "./ui";
import { SubmitButton } from "./submit-button";
import { FormMessage } from "./form-message";

type Opt = { id: string; label: string };

/** Zápis hodín. Stavba je pevná (záložka stavby) alebo na výber (moja dochádzka). */
export function TimeEntryForm({ projects, employees, codes = [] }: { projects: Opt[]; employees: Opt[]; codes?: { code: string; name: string }[] }) {
  const [state, action] = useActionState(logHours, undefined);
  const ref = useRef<HTMLFormElement>(null);
  useEffect(() => { if (state?.ok) ref.current?.querySelector<HTMLInputElement>("input[name=hours]")?.focus(); }, [state]);
  const e = state?.errors ?? {};
  const today = new Date().toISOString().slice(0, 10);
  return (
    <form ref={ref} action={action} className="flex flex-col gap-3">
      <FormMessage state={state} />
      {projects.length === 1 ? <input type="hidden" name="project_id" value={projects[0].id} /> : (
        <Field label="Stavba" name="project_id">
          <Select name="project_id" required defaultValue="">
            <option value="" disabled>— vyberte stavbu —</option>
            {projects.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
          </Select>
        </Field>
      )}
      {employees.length === 1 ? (
        <><input type="hidden" name="employee_id" value={employees[0].id} /><p className="text-sm text-slate-600">Pracovník: <strong>{employees[0].label}</strong></p></>
      ) : (
        <Field label="Pracovník" name="employee_id" error={e.employee_id}>
          <Select name="employee_id" required defaultValue="">
            <option value="" disabled>— vyberte pracovníka —</option>
            {employees.map((x) => <option key={x.id} value={x.id}>{x.label}</option>)}
          </Select>
        </Field>
      )}
      <div className="grid grid-cols-2 gap-3">
        <Field label="Dátum" name="work_date" error={e.work_date}><Input name="work_date" type="date" required max={today} defaultValue={today} /></Field>
        <Field label="Hodiny" name="hours" error={e.hours} hint="napr. 8 alebo 7,5"><Input name="hours" required inputMode="decimal" placeholder="8" /></Field>
      </div>
      <Field label="Druh práce" name="work_type" error={e.work_type}>
        <Select name="work_type" defaultValue="regular">{WORK_TYPES.map((w) => <option key={w} value={w}>{WORK_TYPE_LABEL[w]}</option>)}</Select>
      </Field>
      {codes.length > 0 && (
        <Field label="Položka rozpočtu" name="budget_code" error={e.budget_code}>
          <Select name="budget_code" defaultValue="">
            <option value="">— bez priradenia —</option>
            {codes.map((c) => <option key={c.code} value={c.code}>{c.code} · {c.name}</option>)}
          </Select>
        </Field>
      )}
      <Field label="Poznámka" name="note" error={e.note}><Input name="note" maxLength={1000} placeholder="čo sa robilo (nepovinné)" /></Field>
      <SubmitButton>Zapísať hodiny</SubmitButton>
    </form>
  );
}
