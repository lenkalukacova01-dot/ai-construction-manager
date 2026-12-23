"use client";
import { useState } from "react";
import { Field, Input, Textarea } from "@/components/ui";
import { PlainForm } from "@/components/plain-form";
import { SignaturePad } from "@/components/signature-pad";
import { answer, respond } from "./actions";

export function RespondForm({ token, deliveryDate }: { token: string; deliveryDate: string | null }) {
  return (
    <PlainForm action={respond} hidden={{ token }} submit="Odoslať odpoveď">
      {() => <>
        <Field label="Termín dodania" name="delivery_date" hint={deliveryDate ? "Ak požadovaný termín nestíhate, zmeňte ho na najbližší možný." : undefined}>
          <Input name="delivery_date" type="date" required defaultValue={deliveryDate ?? undefined} /></Field>
        <Field label="Vaše meno" name="name"><Input name="name" required minLength={2} maxLength={120} autoComplete="name" /></Field>
        <Field label="Poznámka (nepovinné)" name="note"><Textarea name="note" maxLength={1000} rows={3} /></Field>
      </>}
    </PlainForm>
  );
}

function Choice({ name, value, options, onChange }: { name: string; value: string; options: [string, string][]; onChange: (v: string) => void }) {
  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="mb-1 text-sm font-medium text-slate-700">Vaša odpoveď</legend>
      {options.map(([v, label]) => (
        <label key={v} className="flex min-h-12 items-center gap-3 rounded-lg border border-slate-300 bg-white px-3 text-sm has-checked:border-accent-600 has-checked:bg-accent-50">
          <input type="radio" name={name} value={v} checked={value === v} onChange={() => onChange(v)} className="h-4 w-4" />{label}
        </label>
      ))}
    </fieldset>
  );
}

export function ConsentForm({ token }: { token: string }) {
  const [choice, setChoice] = useState("approved");
  const yes = choice === "approved";
  return (
    <PlainForm action={answer} hidden={{ token }} submit={yes ? "Schváliť a podpísať" : "Odoslať zamietnutie"}>
      {() => <>
        <Choice name="response" value={choice} onChange={setChoice} options={[["approved", "Zmenu schvaľujem"], ["rejected", "Zmenu neschvaľujem"]]} />
        <Field label="Vaše meno a priezvisko" name="name"><Input name="name" required minLength={2} maxLength={120} autoComplete="name" /></Field>
        <Field label={yes ? "Poznámka (nepovinné)" : "Dôvod"} name="note"><Textarea name="note" required={!yes} maxLength={1000} rows={3} /></Field>
        {yes && <SignaturePad name="signature" />}
      </>}
    </PlainForm>
  );
}

export function IssueForm({ token, due }: { token: string; due: string | null }) {
  const [choice, setChoice] = useState("done");
  return (
    <PlainForm action={answer} hidden={{ token }} submit="Odoslať odpoveď">
      {() => <>
        <Choice name="response" value={choice} onChange={setChoice} options={[["done", "Nedostatok je odstránený"], ["other_date", "Odstránime ho neskôr"]]} />
        {choice === "other_date" && <Field label="Dokedy ho odstránite" name="due"><Input name="due" type="date" required defaultValue={due ?? undefined} /></Field>}
        <Field label="Vaše meno" name="name"><Input name="name" required minLength={2} maxLength={120} autoComplete="name" /></Field>
        <Field label="Poznámka (nepovinné)" name="note"><Textarea name="note" maxLength={1000} rows={3} /></Field>
      </>}
    </PlainForm>
  );
}
