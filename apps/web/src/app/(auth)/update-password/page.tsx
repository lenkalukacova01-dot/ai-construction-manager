"use client";
import { useActionState } from "react";
import { updatePassword } from "../actions";
import { Field } from "@/components/ui";
import { PasswordInput } from "@/components/password-input";
import { SubmitButton } from "@/components/submit-button";
import { FormMessage } from "@/components/form-message";

export default function UpdatePasswordPage() {
  const [state, action] = useActionState(updatePassword, undefined);
  return (
    <form action={action} className="flex flex-col gap-4" noValidate>
      <h1 className="text-2xl font-semibold tracking-tight text-slate-900">Nové heslo</h1>
      <FormMessage state={state} />
      <Field label="Nové heslo" name="password" error={state?.errors?.password} hint="Aspoň 12 znakov.">
        <PasswordInput name="password" autoComplete="new-password" minLength={12} required />
      </Field>
      <Field label="Zopakujte heslo" name="confirm" error={state?.errors?.confirm}>
        <PasswordInput name="confirm" autoComplete="new-password" required />
      </Field>
      <SubmitButton>Uložiť nové heslo</SubmitButton>
    </form>
  );
}
