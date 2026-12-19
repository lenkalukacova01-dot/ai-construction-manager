"use client";
import { useActionState } from "react";
import { importBudgetItems } from "../../economy-actions";
import { Field, Input, Select } from "@/components/ui";
import { SubmitButton } from "@/components/submit-button";
import { FormMessage } from "@/components/form-message";

export function ImportForm({ projectId, budgetId, hasItems }: { projectId: string; budgetId: string; hasItems: boolean }) {
  const [state, action] = useActionState(importBudgetItems, undefined);
  return (
    <form action={action} className="flex flex-col gap-3">
      <input type="hidden" name="project_id" value={projectId} />
      <input type="hidden" name="budget_id" value={budgetId} />
      <p className="text-sm text-slate-600">
        Stĺpce: <strong>Kód, Názov, MJ, Množstvo</strong> (povinné), Oddiel, Jednotkový náklad, Jednotková cena, Typ nákladu
        (materiál, práca, subdodávka, stroje, iné), Poznámka. Desatinná čiarka aj bodka. Ak má súbor chybu, neimportuje sa nič.
        Najjednoduchšie je stiahnuť export a upraviť ho.
      </p>
      <FormMessage state={state} />
      {state?.rows && (
        <ul className="max-h-48 overflow-y-auto rounded-lg bg-red-50 p-3 text-xs text-crit-600">
          {state.rows.map((r, i) => <li key={i}>{r.row > 0 ? `Riadok ${r.row}: ` : ""}{r.message}</li>)}
        </ul>
      )}
      <Field label="Súbor (XLSX alebo CSV, najviac 5 MB)" name="file">
        <Input name="file" type="file" required accept=".xlsx,.csv,text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" className="py-2" />
      </Field>
      {hasItems && (
        <Field label="Existujúce položky" name="mode">
          <Select name="mode" defaultValue="append">
            <option value="append">Ponechať a pridať nové</option>
            <option value="replace">Nahradiť obsahom súboru</option>
          </Select>
        </Field>
      )}
      <SubmitButton variant="secondary" pendingText="Importujem…">Importovať</SubmitButton>
    </form>
  );
}
