"use client";
import { useActionState } from "react";
import { startEnroll, verifyCode, type EnrollState } from "@/app/mfa-actions";
import { Field, Input } from "./ui";
import { SubmitButton } from "./submit-button";
import { FormMessage } from "./form-message";

/** Pole na 6-miestny kód a overenie (pri prihlásení aj pri pridaní aplikácie). */
export function VerifyCodeForm({ factorId, next, submitLabel = "Overiť" }: { factorId: string; next?: string; submitLabel?: string }) {
  const [state, action] = useActionState(verifyCode, undefined);
  return (
    <form action={action} className="flex flex-col gap-4" noValidate>
      <input type="hidden" name="factor_id" value={factorId} />
      {next !== undefined && <input type="hidden" name="next" value={next} />}
      <FormMessage state={state} />
      <Field label="Kód z autentifikačnej aplikácie" name="code" error={state?.errors?.code} hint="6 číslic, mení sa každých 30 sekúnd.">
        <Input name="code" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={7} required autoFocus
          aria-invalid={!!state?.errors?.code} className="text-center text-xl tracking-[0.4em]" />
      </Field>
      <SubmitButton pendingText="Overujem…">{submitLabel}</SubmitButton>
    </form>
  );
}

/** Pridanie autentifikačnej aplikácie: QR kód, záložný kľúč a overenie prvým kódom. */
export function EnrollTotp({ next }: { next?: string }) {
  const [state, action] = useActionState<EnrollState | undefined, FormData>(startEnroll, undefined);
  if (state?.ok && state.factorId && state.qr) {
    return (
      <div className="flex flex-col gap-4">
        <ol className="list-decimal space-y-1 pl-5 text-sm text-slate-700">
          <li>Otvorte autentifikačnú aplikáciu (napr. Google Authenticator, Microsoft Authenticator, 1Password).</li>
          <li>Naskenujte QR kód alebo zadajte kľúč ručne.</li>
          <li>Zadajte 6-miestny kód, ktorý aplikácia ukáže.</li>
        </ol>
        {/* QR kód vracia Supabase ako SVG v data: URL. */}
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={state.qr} alt="QR kód pre autentifikačnú aplikáciu" width={200} height={200} className="mx-auto rounded-lg border border-slate-200 bg-white p-2" />
        <p className="text-center text-xs text-slate-500">
          Kľúč na ručné zadanie: <code className="select-all break-all rounded bg-slate-100 px-1 py-0.5 font-mono text-slate-800">{state.secret}</code>
        </p>
        <VerifyCodeForm factorId={state.factorId} next={next} submitLabel="Zapnúť 2FA" />
      </div>
    );
  }
  return (
    <form action={action} className="flex flex-col gap-4" noValidate>
      <FormMessage state={state} />
      <Field label="Názov zariadenia" name="name" hint="Napr. „Môj telefón“. Pomôže vám zariadenia rozlíšiť.">
        <Input name="name" maxLength={40} placeholder="Môj telefón" />
      </Field>
      <div><SubmitButton pendingText="Pripravujem…">Pridať autentifikačnú aplikáciu</SubmitButton></div>
    </form>
  );
}
