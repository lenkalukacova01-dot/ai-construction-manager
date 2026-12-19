"use client";
import { useActionState } from "react";
import { registerOrganization } from "./actions";
import { Field, Input } from "@/components/ui";
import { SubmitButton } from "@/components/submit-button";
import { FormMessage } from "@/components/form-message";

const fields: { name: string; label: string; required?: boolean; hint?: string; type?: string; autoComplete?: string }[] = [
  { name: "name", label: "Obchodné meno", required: true, autoComplete: "organization" },
  { name: "ico", label: "IČO", required: true, hint: "8 číslic" },
  { name: "dic", label: "DIČ", hint: "10 číslic" },
  { name: "ic_dph", label: "IČ DPH", hint: "napr. SK2020123456" },
  { name: "street", label: "Ulica a číslo", autoComplete: "street-address" },
  { name: "city", label: "Mesto", autoComplete: "address-level2" },
  { name: "postal_code", label: "PSČ", autoComplete: "postal-code" },
  { name: "contact_person", label: "Kontaktná osoba", autoComplete: "name" },
  { name: "email", label: "E-mail firmy", type: "email", autoComplete: "email" },
  { name: "phone", label: "Telefón", type: "tel", autoComplete: "tel" },
  { name: "bank_iban", label: "IBAN" },
  { name: "bank_swift", label: "SWIFT / BIC" },
];

export function OrganizationForm() {
  const [state, action] = useActionState(registerOrganization, undefined);
  return (
    <form action={action} className="flex flex-col gap-5" noValidate>
      <FormMessage state={state} />
      <div className="grid gap-4 sm:grid-cols-2">
        {fields.map((f) => (
          <Field key={f.name} label={f.label + (f.required ? " *" : "")} name={f.name} hint={f.hint} error={state?.errors?.[f.name]}>
            <Input name={f.name} type={f.type ?? "text"} required={f.required} autoComplete={f.autoComplete} aria-invalid={!!state?.errors?.[f.name]} />
          </Field>
        ))}
      </div>
      <p className="text-xs text-slate-500">Logo, fakturačné údaje a zodpovedné osoby doplníte v nastaveniach firmy.</p>
      <SubmitButton pendingText="Registrujem…">Zaregistrovať spoločnosť</SubmitButton>
    </form>
  );
}
