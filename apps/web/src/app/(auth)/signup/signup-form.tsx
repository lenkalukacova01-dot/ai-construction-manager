"use client";
import Link from "next/link";
import { useActionState } from "react";
import { signUp } from "../actions";
import { Field, Input } from "@/components/ui";
import { PasswordInput } from "@/components/password-input";
import { SubmitButton } from "@/components/submit-button";
import { FormMessage } from "@/components/form-message";

export function SignupForm({ next, google }: { next: string; google: boolean }) {
  const [state, action] = useActionState(signUp, undefined);
  if (state?.ok) return <FormMessage state={state} />;
  return (
    <form action={action} className="flex flex-col gap-4" noValidate>
      <h1 className="text-2xl font-semibold tracking-tight text-slate-900">Nový účet</h1>
      {google && <p className="text-sm text-slate-500">Môžete sa prihlásiť aj priamo cez Google na stránke prihlásenia.</p>}
      <input type="hidden" name="next" value={next} />
      <FormMessage state={state} />
      <Field label="Meno a priezvisko" name="full_name" error={state?.errors?.full_name}>
        <Input name="full_name" autoComplete="name" required aria-invalid={!!state?.errors?.full_name} />
      </Field>
      <Field label="E-mail" name="email" error={state?.errors?.email}>
        <Input name="email" type="email" autoComplete="email" required aria-invalid={!!state?.errors?.email} />
      </Field>
      <Field label="Heslo" name="password" error={state?.errors?.password} hint="Aspoň 12 znakov.">
        <PasswordInput name="password" autoComplete="new-password" minLength={12} required aria-invalid={!!state?.errors?.password} />
      </Field>
      <SubmitButton pendingText="Vytváram účet…">Vytvoriť účet</SubmitButton>
      <p className="text-center text-sm">Už máte účet? <Link href="/login" className="text-accent-700 hover:underline">Prihláste sa</Link></p>
    </form>
  );
}
