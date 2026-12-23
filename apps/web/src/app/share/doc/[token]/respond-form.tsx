"use client";
import { useState } from "react";
import { Field, Input, Textarea } from "@/components/ui";
import { PlainForm } from "@/components/plain-form";
import { Choice } from "@/components/consent-form";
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
