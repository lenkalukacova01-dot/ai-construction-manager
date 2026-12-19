"use client";
import { useActionState, useEffect, useRef } from "react";
import { createCost } from "../economy-actions";
import { COST_TYPES, COST_TYPE_LABEL } from "@/lib/types-economy";
import { Field, Input, Select } from "@/components/ui";
import { SubmitButton } from "@/components/submit-button";
import { FormMessage } from "@/components/form-message";

export function CostForm({ projectId, codes, currency }: { projectId: string; codes: { code: string; name: string }[]; currency: string }) {
  const [state, action] = useActionState(createCost, undefined);
  const ref = useRef<HTMLFormElement>(null);
  useEffect(() => { if (state?.ok) ref.current?.reset(); }, [state]);
  const e = state?.errors ?? {};
  const today = new Date().toISOString().slice(0, 10);
  return (
    <form ref={ref} action={action} className="flex flex-col gap-3">
      <input type="hidden" name="project_id" value={projectId} />
      <FormMessage state={state} />
      <Field label="Dátum" name="entry_date" error={e.entry_date}><Input name="entry_date" type="date" required defaultValue={today} /></Field>
      <Field label={`Suma bez DPH (${currency})`} name="amount" error={e.amount} hint="Záporná suma = dobropis">
        <Input name="amount" required inputMode="decimal" placeholder="0,00" />
      </Field>
      <Field label="Typ nákladu" name="cost_type" error={e.cost_type}>
        <Select name="cost_type" defaultValue="material">{COST_TYPES.map((c) => <option key={c} value={c}>{COST_TYPE_LABEL[c]}</option>)}</Select>
      </Field>
      <Field label="Položka rozpočtu" name="budget_code" error={e.budget_code}>
        {codes.length > 0 ? (
          <Select name="budget_code" defaultValue="">
            <option value="">— bez priradenia —</option>
            {codes.map((c) => <option key={c.code} value={c.code}>{c.code} · {c.name}</option>)}
          </Select>
        ) : <Input name="budget_code" maxLength={40} placeholder="kód položky (nepovinné)" />}
      </Field>
      <Field label="Popis" name="description" error={e.description}><Input name="description" required maxLength={1000} /></Field>
      <Field label="Dodávateľ" name="supplier_name" error={e.supplier_name}><Input name="supplier_name" maxLength={300} /></Field>
      <Field label="Číslo dokladu" name="document_number" error={e.document_number}><Input name="document_number" maxLength={100} /></Field>
      <SubmitButton>Zapísať náklad</SubmitButton>
    </form>
  );
}
