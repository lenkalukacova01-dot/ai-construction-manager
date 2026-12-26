"use client";
import { useState } from "react";
import type { FormState } from "@/lib/api";
import { PlainForm } from "./plain-form";
import { SignaturePad } from "./signature-pad";
import { Field, Input, Textarea } from "./ui";

export function Choice({ name, value, options, onChange }: { name: string; value: string; options: [string, string][]; onChange: (v: string) => void }) {
  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="mb-1 text-sm font-medium text-slate-700">Vaša odpoveď</legend>
      {options.map(([v, label]) => (
        <label key={v} className="flex min-h-12 items-center gap-3 rounded-lg border border-slate-300 bg-surface px-3 text-sm has-checked:border-accent-600 has-checked:bg-accent-50">
          <input type="radio" name={name} value={v} checked={value === v} onChange={() => onChange(v)} className="h-4 w-4" />{label}
        </label>
      ))}
    </fieldset>
  );
}

/** Schválenie zmenového listu podpisom alebo zamietnutie s dôvodom. */
export function ConsentForm({ action, hidden }: { action: (s: FormState | undefined, fd: FormData) => Promise<FormState>; hidden: Record<string, string> }) {
  const [choice, setChoice] = useState("approved");
  const yes = choice === "approved";
  return (
    <PlainForm action={action} hidden={hidden} submit={yes ? "Schváliť a podpísať" : "Odoslať zamietnutie"}>
      {() => <>
        <Choice name="response" value={choice} onChange={setChoice} options={[["approved", "Zmenu schvaľujem"], ["rejected", "Zmenu neschvaľujem"]]} />
        <Field label="Vaše meno a priezvisko" name="name"><Input name="name" required minLength={2} maxLength={120} autoComplete="name" /></Field>
        <Field label={yes ? "Poznámka (nepovinné)" : "Dôvod"} name="note"><Textarea name="note" required={!yes} maxLength={1000} rows={3} /></Field>
        {yes && <SignaturePad name="signature" />}
      </>}
    </PlainForm>
  );
}
