"use client";
import { useActionState, useState } from "react";
import { createShare } from "@/app/(app)/diary-actions";
import { Button, Field, Input, Select } from "./ui";
import { SubmitButton } from "./submit-button";
import { SendPanel } from "./send-panel";
import { FormMessage } from "./form-message";

export function ShareForm({ projectId }: { projectId: string }) {
  const [state, action] = useActionState(createShare, undefined);
  const [copied, setCopied] = useState(false);
  const url = state?.token && typeof window !== "undefined" ? `${window.location.origin}/share/diary/${state.token}` : null;
  const e = state?.errors ?? {};
  return (
    <div className="flex flex-col gap-4">
      {state?.ok && <FormMessage state={state} />}
      {url && (
        <div className="flex flex-col gap-2 rounded-lg border border-accent-600 bg-accent-50 p-3">
          <label htmlFor="share_url" className="text-sm font-semibold text-slate-800">Odkaz na stiahnutie PDF</label>
          <div className="flex gap-2">
            <Input id="share_url" readOnly value={url} onFocus={(ev) => ev.currentTarget.select()} />
            <Button type="button" variant="secondary" onClick={async () => { await navigator.clipboard.writeText(url); setCopied(true); }}>{copied ? "Skopírované" : "Kopírovať"}</Button>
          </div>
          {state?.shareId && <SendPanel key={state.shareId} kind="diary_share" subjectId={state.shareId} token={state.token} openLabel="Poslať" />}
        </div>
      )}
    <form action={(fd) => { setCopied(false); action(fd); }} className="flex flex-col gap-3">
      <input type="hidden" name="project_id" value={projectId} />
      <FormMessage state={state?.ok ? undefined : state} />
      <Field label="Pre koho" name="label" error={e.label} hint="napr. Technický dozor investora, objednávateľ"><Input name="label" required minLength={2} maxLength={120} /></Field>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Od" name="date_from" error={e.date_from}><Input name="date_from" type="date" /></Field>
        <Field label="Do" name="date_to" error={e.date_to}><Input name="date_to" type="date" /></Field>
      </div>
      <Field label="Platnosť" name="valid_days" error={e.valid_days}>
        <Select name="valid_days" defaultValue="30"><option value="7">7 dní</option><option value="30">30 dní</option><option value="90">90 dní</option></Select>
      </Field>
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" name="include_photos" defaultChecked className="h-4 w-4" /> Vrátane fotiek</label>
      <p className="text-xs text-slate-500">Odkaz sprístupní iba podpísané záznamy. Kto má odkaz, môže si PDF stiahnuť bez prihlásenia, kým ho nezrušíte alebo neuplynie platnosť.</p>
      <SubmitButton>Vytvoriť odkaz</SubmitButton>
    </form>
    </div>
  );
}
