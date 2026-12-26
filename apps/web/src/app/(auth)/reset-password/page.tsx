"use client";
import Link from "next/link";
import { useActionState } from "react";
import { requestPasswordReset } from "../actions";
import { Field, Input } from "@/components/ui";
import { SubmitButton } from "@/components/submit-button";
import { FormMessage } from "@/components/form-message";

export default function ResetPasswordPage() {
  const [state, action] = useActionState(requestPasswordReset, undefined);
  return (
    <form action={action} className="flex flex-col gap-4" noValidate>
      <h1 className="text-xl font-bold text-slate-900">Obnova hesla</h1>
      <FormMessage state={state} />
      {!state?.ok && (
        <>
          <Field label="E-mail účtu" name="email" error={state?.errors?.email}>
            <Input name="email" type="email" autoComplete="email" required />
          </Field>
          <SubmitButton pendingText="Odosielam…">Poslať odkaz na zmenu hesla</SubmitButton>
        </>
      )}
      <Link href="/login" className="text-center text-sm text-accent-700 hover:underline">Späť na prihlásenie</Link>
    </form>
  );
}
