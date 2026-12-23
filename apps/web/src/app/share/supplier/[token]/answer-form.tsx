"use client";
import { useState } from "react";
import { Choice } from "@/components/consent-form";
import { PlainForm } from "@/components/plain-form";
import { Field, Input, Textarea } from "@/components/ui";
import { answerSupplier } from "./actions";

/** Odpoveď na nedostatok (odstránený alebo termín) či objednávku (termín dodania). */
export function AnswerForm({ token, kind, subjectId, due }: { token: string; kind: "purchase_order" | "quality_issue"; subjectId: string; due: string | null }) {
  const issue = kind === "quality_issue";
  const id = (name: string) => `${name}-${subjectId}`; // na stránke je viac formulárov, popis poľa musí patriť k svojmu
  const [choice, setChoice] = useState(issue ? "done" : "other_date");
  return (
    <PlainForm action={answerSupplier} hidden={{ token, kind, subject_id: subjectId }} submit="Odoslať odpoveď">
      {() => <>
        {issue && <Choice name="response" value={choice} onChange={setChoice} options={[["done", "Nedostatok je odstránený"], ["other_date", "Odstránime ho neskôr"]]} />}
        {choice === "other_date" && <Field label={issue ? "Dokedy ho odstránite" : "Termín dodania"} name={id("due")} hint={issue ? undefined : "Ak termín z objednávky nestíhate, zmeňte ho na najbližší možný."}>
          <Input id={id("due")} name="due" type="date" required defaultValue={due ?? undefined} /></Field>}
        <Field label="Vaše meno" name={id("name")}><Input id={id("name")} name="name" required minLength={2} maxLength={120} autoComplete="name" /></Field>
        <Field label="Poznámka (nepovinné)" name={id("note")}><Textarea id={id("note")} name="note" maxLength={1000} rows={2} /></Field>
      </>}
    </PlainForm>
  );
}
