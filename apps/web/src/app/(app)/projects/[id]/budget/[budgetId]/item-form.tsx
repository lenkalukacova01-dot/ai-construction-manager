"use client";
import { useActionState, useEffect, useRef } from "react";
import { addBudgetItem } from "../../economy-actions";
import { COST_TYPES, COST_TYPE_LABEL } from "@/lib/types-economy";
import { Field, Input, Select } from "@/components/ui";
import { SubmitButton } from "@/components/submit-button";
import { FormMessage } from "@/components/form-message";

export function ItemForm({ projectId, budgetId }: { projectId: string; budgetId: string }) {
  const [state, action] = useActionState(addBudgetItem, undefined);
  const ref = useRef<HTMLFormElement>(null);
  useEffect(() => { if (state?.ok) ref.current?.reset(); }, [state]);
  const e = state?.errors ?? {};
  return (
    <form ref={ref} action={action} className="grid gap-3 sm:grid-cols-6">
      <input type="hidden" name="project_id" value={projectId} />
      <input type="hidden" name="budget_id" value={budgetId} />
      <div className="sm:col-span-6"><FormMessage state={state} /></div>
      <div className="sm:col-span-2"><Field label="Kód" name="code" error={e.code}><Input name="code" required maxLength={40} placeholder="001.01" /></Field></div>
      <div className="sm:col-span-4"><Field label="Oddiel" name="section" error={e.section}><Input name="section" maxLength={200} placeholder="Zemné práce" /></Field></div>
      <div className="sm:col-span-6"><Field label="Názov položky" name="name" error={e.name}><Input name="name" required maxLength={500} /></Field></div>
      <div className="sm:col-span-2"><Field label="Množstvo" name="quantity" error={e.quantity}><Input name="quantity" required inputMode="decimal" placeholder="0,0000" /></Field></div>
      <div className="sm:col-span-1"><Field label="MJ" name="unit" error={e.unit}><Input name="unit" required maxLength={20} placeholder="m3" /></Field></div>
      <div className="sm:col-span-3"><Field label="Typ nákladu" name="cost_type" error={e.cost_type}>
        <Select name="cost_type" defaultValue="material">{COST_TYPES.map((c) => <option key={c} value={c}>{COST_TYPE_LABEL[c]}</option>)}</Select>
      </Field></div>
      <div className="sm:col-span-3"><Field label="Jednotkový náklad (bez DPH)" name="unit_cost" error={e.unit_cost}><Input name="unit_cost" inputMode="decimal" placeholder="0,00" /></Field></div>
      <div className="sm:col-span-3"><Field label="Jednotková predajná cena (bez DPH)" name="unit_price" error={e.unit_price}><Input name="unit_price" inputMode="decimal" placeholder="0,00" /></Field></div>
      <div className="sm:col-span-6"><SubmitButton>Pridať položku</SubmitButton></div>
    </form>
  );
}
