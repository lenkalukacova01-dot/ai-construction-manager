"use client";
import { useActionState } from "react";
import { updateOrgSecurity } from "../security/actions";
import { Field, Input } from "@/components/ui";
import { SubmitButton } from "@/components/submit-button";
import { FormMessage } from "@/components/form-message";

export type OrgSecurity = {
  mfa_required_for_all: boolean; audit_retention_months: number; ai_history_months: number; auto_index_documents: boolean; can_manage: boolean; i_have_aal2: boolean;
  members: { user_id: string; full_name: string | null; email: string; has_mfa: boolean }[] | null;
};

export function OrgSecurityForm({ s }: { s: OrgSecurity }) {
  const [state, action] = useActionState(updateOrgSecurity, undefined);
  const without = (s.members ?? []).filter((m) => !m.has_mfa);
  return (
    <form action={action} className="flex flex-col gap-5" noValidate>
      <FormMessage state={state} />
      <label className="flex items-start gap-3 text-sm">
        <input type="checkbox" name="mfa_required_for_all" defaultChecked={s.mfa_required_for_all} className="mt-1 h-4 w-4"
          disabled={!s.mfa_required_for_all && !s.i_have_aal2} />
        <span>
          <span className="font-medium">Vyžadovať dvojfaktorové prihlásenie (2FA) od všetkých používateľov</span>
          <span className="block text-slate-500">Bez overenia kódom nikto neuvidí údaje firmy. Používateľ bez 2FA si ho nastaví pri ďalšom prihlásení.</span>
          {!s.i_have_aal2 && !s.mfa_required_for_all && (
            <span className="block text-warn-600">Najprv si 2FA zapnite sami v Zabezpečení účtu, aby ste sa nezamkli.</span>
          )}
        </span>
      </label>
      {s.mfa_required_for_all && !s.i_have_aal2 && <input type="hidden" name="mfa_required_for_all" value="on" />}
      {s.members && (
        <p className="text-sm text-slate-600">
          2FA má nastavené {s.members.length - without.length} z {s.members.length} používateľov.
          {without.length > 0 && <> Bez 2FA: {without.map((m) => m.full_name || m.email).join(", ")}.</>}
        </p>
      )}
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Uchovávať auditné záznamy (mesiace)" name="audit_retention_months" error={state?.errors?.audit_retention_months} hint="24 až 120. Staršie záznamy sa automaticky zmažú.">
          <Input name="audit_retention_months" type="number" min={24} max={120} defaultValue={s.audit_retention_months} />
        </Field>
        <Field label="Uchovávať konverzácie s AI (mesiace)" name="ai_history_months" error={state?.errors?.ai_history_months} hint="1 až 60. Počíta sa od poslednej správy.">
          <Input name="ai_history_months" type="number" min={1} max={60} defaultValue={s.ai_history_months} />
        </Field>
      </div>
      <label className="flex items-start gap-2 text-sm">
        <input type="checkbox" name="auto_index_documents" defaultChecked={s.auto_index_documents} className="mt-1" />
        <span>Automaticky čítať text nahratých dokumentov (na vyhľadávanie a otázky AI).
          <span className="block text-xs text-slate-500">Číta sa na serveri, skeny iba cez OCR na serveri – nič sa neposiela AI poskytovateľovi.</span></span>
      </label>
      <p className="text-xs text-slate-500">Bezpečnostné udalosti sa uchovávajú 24 mesiacov, odoslané e-maily a neplatné zdieľané odkazy 90 dní. Zákonné lehoty (napr. účtovné doklady) si overte s účtovníkom – aplikácia ich nepotvrdzuje.</p>
      <div><SubmitButton>Uložiť zabezpečenie</SubmitButton></div>
    </form>
  );
}
