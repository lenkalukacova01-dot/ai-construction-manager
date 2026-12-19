"use client";
import { useActionState, useEffect, useRef } from "react";
import { createEmployee, setHourlyCost } from "../attendance-actions";
import { EMPLOYMENT_LABEL } from "@/lib/types-workforce";
import { Button, Field, Input, Select } from "@/components/ui";
import { SubmitButton } from "@/components/submit-button";
import { FormMessage } from "@/components/form-message";

export function EmployeeForm({ orgId, users }: { orgId: string; users: { id: string; label: string }[] }) {
  const [state, action] = useActionState(createEmployee, undefined);
  const ref = useRef<HTMLFormElement>(null);
  useEffect(() => { if (state?.ok) ref.current?.reset(); }, [state]);
  const e = state?.errors ?? {};
  return (
    <form ref={ref} action={action} className="flex flex-col gap-3">
      <input type="hidden" name="org_id" value={orgId} />
      <FormMessage state={state} />
      <div className="grid grid-cols-2 gap-3">
        <Field label="Meno" name="first_name" error={e.first_name}><Input name="first_name" required maxLength={100} /></Field>
        <Field label="Priezvisko" name="last_name" error={e.last_name}><Input name="last_name" required maxLength={100} /></Field>
      </div>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Osobné číslo" name="personal_number" error={e.personal_number}><Input name="personal_number" maxLength={30} /></Field>
        <Field label="Pozícia" name="position" error={e.position}><Input name="position" maxLength={100} placeholder="murár, tesár…" /></Field>
      </div>
      <Field label="Pracovný vzťah" name="employment_type" error={e.employment_type}>
        <Select name="employment_type" defaultValue="employee">
          {Object.entries(EMPLOYMENT_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </Select>
      </Field>
      <Field label="Používateľský účet" name="user_id" error={e.user_id} hint="Po prepojení si pracovník môže zapisovať vlastné hodiny.">
        <Select name="user_id" defaultValue="">
          <option value="">— bez účtu —</option>
          {users.map((u) => <option key={u.id} value={u.id}>{u.label}</option>)}
        </Select>
      </Field>
      <SubmitButton>Pridať zamestnanca</SubmitButton>
    </form>
  );
}

export function RateForm({ employeeId, current }: { employeeId: string; current: string | null }) {
  const [state, action, pending] = useActionState(setHourlyCost, undefined);
  return (
    <form action={action} className="flex items-center gap-2">
      <input type="hidden" name="employee_id" value={employeeId} />
      <Input name="hourly_cost" defaultValue={current?.replace(".", ",") ?? ""} inputMode="decimal" required placeholder="—"
        aria-label="Hodinová sadzba" className="w-24 text-right" aria-invalid={state && !state.ok ? true : undefined} />
      <Button variant="ghost" disabled={pending} className="px-2">Uložiť</Button>
      {state && !state.ok && <span className="text-xs text-crit-600" role="alert">{state.message}</span>}
    </form>
  );
}
