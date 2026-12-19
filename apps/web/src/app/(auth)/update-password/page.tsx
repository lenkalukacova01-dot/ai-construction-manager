"use client";
import { useActionState } from "react";
import { updatePassword } from "../actions";
import { Field, Input } from "@/components/ui";
import { SubmitButton } from "@/components/submit-button";
import { FormMessage } from "@/components/form-message";

export default function UpdatePasswordPage() {
  const [state, action] = useActionState(updatePassword, undefined);
  return (
    <form action={action} className="flex flex-col gap-4" noValidate>
      <h1 className="text-xl font-bold text-navy-900">Nové heslo</h1>
      <FormMessage state={state} />
      <Field label="Nové heslo" name="password" error={state?.errors?.password} hint="Aspoň 12 znakov.">
        <Input name="password" type="password" autoComplete="new-password" minLength={12} required />
      </Field>
      <Field label="Zopakujte heslo" name="confirm" error={state?.errors?.confirm}>
        <Input name="confirm" type="password" autoComplete="new-password" required />
      </Field>
      <SubmitButton>Uložiť nové heslo</SubmitButton>
    </form>
  );
}
