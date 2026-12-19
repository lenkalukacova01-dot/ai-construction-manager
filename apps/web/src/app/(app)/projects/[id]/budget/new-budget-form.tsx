"use client";
import { useActionState } from "react";
import { createBudget } from "../economy-actions";
import { Field, Input, Select } from "@/components/ui";
import { SubmitButton } from "@/components/submit-button";
import { FormMessage } from "@/components/form-message";

export function NewBudgetForm({ projectId, versions }: { projectId: string; versions: { id: string; label: string }[] }) {
  const [state, action] = useActionState(createBudget, undefined);
  return (
    <form action={action} className="flex flex-col gap-3">
      <input type="hidden" name="project_id" value={projectId} />
      <FormMessage state={state} />
      <Field label="Názov verzie" name="name" error={state?.errors?.name}>
        <Input name="name" required maxLength={200} defaultValue={versions.length ? "Zmena rozpočtu" : "Rozpočet podľa zmluvy"} />
      </Field>
      {versions.length > 0 && (
        <Field label="Skopírovať položky z" name="copy_from_id">
          <Select name="copy_from_id" defaultValue={versions[0].id}>
            <option value="">— prázdny rozpočet —</option>
            {versions.map((v) => <option key={v.id} value={v.id}>{v.label}</option>)}
          </Select>
        </Field>
      )}
      <SubmitButton>Vytvoriť verziu</SubmitButton>
    </form>
  );
}
