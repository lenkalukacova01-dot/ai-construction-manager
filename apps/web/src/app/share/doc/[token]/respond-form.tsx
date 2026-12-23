"use client";
import { Field, Input, Textarea } from "@/components/ui";
import { PlainForm } from "@/components/plain-form";
import { respond } from "./actions";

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
