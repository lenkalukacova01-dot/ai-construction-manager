"use client";
import Link from "next/link";
import { useActionState, useEffect, useState } from "react";
import { signInWithGoogle, signInWithPassword } from "../actions";
import { Field, Input } from "@/components/ui";
import { PasswordInput } from "@/components/password-input";
import { SubmitButton } from "@/components/submit-button";
import { FormMessage } from "@/components/form-message";
import { dropSnapshot as dropDiary } from "@/lib/diary-store";
import { dropSnapshot } from "@/lib/scan-store";

export function LoginForm({ next, error, google }: { next: string; error?: string; google: boolean }) {
  const [state, action] = useActionState(signInWithPassword, undefined);
  const [email, setEmail] = useState(""); // po chybnom hesle ostane e-mail vyplnený
  // Po odhlásení neostane v telefóne katalóg skladu ani zoznam stavieb; neodoslané zápisy čakajú na svojho autora.
  useEffect(() => { if ("indexedDB" in window) { dropSnapshot().catch(() => undefined); dropDiary().catch(() => undefined); } }, []);
  return (
    <div className="flex flex-col gap-5">
      <h1 className="text-2xl font-semibold tracking-tight text-slate-900">Prihlásenie</h1>
      {error === "oauth" && <FormMessage state={{ ok: false, message: "Prihlásenie cez Google sa nepodarilo. Skúste to znova." }} />}
      {error === "callback" && <FormMessage state={{ ok: false, message: "Odkaz na prihlásenie je neplatný alebo vypršal." }} />}
      {google && <>
      <form action={signInWithGoogle}>
        <input type="hidden" name="next" value={next} />
        <SubmitButton variant="secondary" className="w-full" pendingText="Presmerovávam…">
          <svg aria-hidden viewBox="0 0 24 24" className="h-5 w-5"><path fill="#4285F4" d="M23.5 12.3c0-.8-.1-1.6-.2-2.3H12v4.4h6.5a5.5 5.5 0 0 1-2.4 3.6v3h3.9c2.3-2.1 3.5-5.2 3.5-8.7z"/><path fill="#34A853" d="M12 24c3.2 0 6-1.1 8-2.9l-3.9-3c-1.1.7-2.5 1.2-4.1 1.2-3.1 0-5.8-2.1-6.7-5H1.3v3.1A12 12 0 0 0 12 24z"/><path fill="#FBBC05" d="M5.3 14.3a7.2 7.2 0 0 1 0-4.6V6.6H1.3a12 12 0 0 0 0 10.8z"/><path fill="#EA4335" d="M12 4.8c1.8 0 3.3.6 4.6 1.8l3.4-3.4A12 12 0 0 0 1.3 6.6l4 3.1c.9-2.8 3.6-4.9 6.7-4.9z"/></svg>
          Prihlásiť sa cez Google
        </SubmitButton>
      </form>
      <div className="flex items-center gap-3 text-xs text-slate-400"><span className="h-px flex-1 bg-slate-200" />alebo e-mailom<span className="h-px flex-1 bg-slate-200" /></div>
      </>}
      <form action={action} className="flex flex-col gap-4" noValidate>
        <input type="hidden" name="next" value={next} />
        <FormMessage state={state} />
        <Field label="E-mail" name="email" error={state?.errors?.email}>
          <Input name="email" type="email" inputMode="email" autoComplete="username" autoCapitalize="none" spellCheck={false} required value={email} onChange={(e) => setEmail(e.target.value)} aria-invalid={!!state?.errors?.email} />
        </Field>
        <Field label="Heslo" name="password" error={state?.errors?.password}>
          <PasswordInput name="password" autoComplete="current-password" required aria-invalid={!!state?.errors?.password} />
        </Field>
        <SubmitButton pendingText="Prihlasujem…" className="min-h-12 w-full text-base">Prihlásiť sa</SubmitButton>
      </form>
      <div className="flex flex-wrap justify-between gap-x-4 text-sm font-medium">
        <Link href="/reset-password" className="inline-flex min-h-11 items-center text-accent-700 hover:underline">Zabudnuté heslo</Link>
        <Link href={`/signup?next=${encodeURIComponent(next)}`} className="inline-flex min-h-11 items-center text-accent-700 hover:underline">Vytvoriť účet</Link>
      </div>
    </div>
  );
}
