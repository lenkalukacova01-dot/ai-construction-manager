"use client";
import { useActionState } from "react";
import { updateOrganization } from "./actions";
import { Field, Input } from "@/components/ui";
import { SubmitButton } from "@/components/submit-button";
import { FormMessage } from "@/components/form-message";
import type { Organization } from "@/lib/types";

const FIELDS: [keyof Organization, string, string?][] = [
  ["name", "Obchodné meno *"], ["dic", "DIČ", "10 číslic"], ["ic_dph", "IČ DPH"], ["street", "Ulica a číslo"],
  ["city", "Mesto"], ["postal_code", "PSČ"], ["contact_person", "Kontaktná osoba"], ["email", "E-mail"],
  ["phone", "Telefón"], ["bank_iban", "IBAN"], ["bank_swift", "SWIFT / BIC"],
];

export function OrgEditForm({ org }: { org: Organization }) {
  const [state, action] = useActionState(updateOrganization, undefined);
  return (
    <form action={action} className="flex flex-col gap-5" noValidate>
      <input type="hidden" name="version" value={org.version} />
      <FormMessage state={state} />
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="IČO" name="ico" hint="IČO po registrácii nemožno meniť."><Input name="ico" value={org.ico} readOnly disabled /></Field>
        {FIELDS.map(([k, label, hint]) => (
          <Field key={k} label={label} name={k} hint={hint} error={state?.errors?.[k]}>
            <Input name={k} defaultValue={(org[k] as string | null) ?? ""} aria-invalid={!!state?.errors?.[k]} />
          </Field>
        ))}
      </div>
      <div><SubmitButton>Uložiť</SubmitButton></div>
    </form>
  );
}
