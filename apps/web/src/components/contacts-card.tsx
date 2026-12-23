"use client";
import { useState } from "react";
import { addContact, removeContact, updateContact } from "@/app/(app)/send-actions";
import { CONTACT_KIND, type Contact, type Contacts } from "@/lib/types-outbound";
import { ActionButton } from "./action-button";
import { PlainForm } from "./plain-form";
import { Button, Card, Field, Input, Select } from "./ui";

function Fields({ c, e, p }: { c?: Contact; e: Record<string, string>; p: string }) {
  return <>
    <Field label="Kto to je" name={`${p}-kind`}><Select id={`${p}-kind`} name="kind" defaultValue={c?.kind ?? "client"}>
      {Object.entries(CONTACT_KIND).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select></Field>
    <Field label="Meno" name={`${p}-name`} error={e.name}><Input id={`${p}-name`} name="name" required minLength={2} maxLength={200} defaultValue={c?.name} /></Field>
    <Field label="Firma" name={`${p}-company`}><Input id={`${p}-company`} name="company" maxLength={200} defaultValue={c?.company ?? ""} /></Field>
    <Field label="E-mail" name={`${p}-email`} error={e.email}><Input id={`${p}-email`} name="email" type="email" maxLength={254} defaultValue={c?.email ?? ""} /></Field>
    <Field label="Telefón" name={`${p}-phone`} error={e.phone}><Input id={`${p}-phone`} name="phone" type="tel" maxLength={30} defaultValue={c?.phone ?? ""} placeholder="0905 123 456" /></Field>
  </>;
}

/** Adresár firmy (bez stavby) alebo stavby. Z neho si tlačidlo Poslať berie príjemcov. */
export function ContactsCard({ orgId, projectId, contacts, className }: { orgId: string; projectId?: string; contacts: Contacts; className?: string }) {
  const [edit, setEdit] = useState<string>();
  const { items, can_manage: manage } = contacts;
  return (
    <Card title={projectId ? `Kontakty stavby (${items.length})` : `Kontakty firmy (${items.length})`} className={className}
      actions={manage && <Button type="button" variant="ghost" onClick={() => setEdit(edit === "new" ? undefined : "new")}>{edit === "new" ? "Zavrieť" : "Pridať"}</Button>}>
      {edit === "new" && <div className="mb-4 border-b border-slate-100 pb-4"><PlainForm action={addContact} reset hidden={{ org_id: orgId, project_id: projectId ?? "" }} submit="Uložiť kontakt">{(e) => <Fields e={e} p="new" />}</PlainForm></div>}
      {items.length === 0 && edit !== "new" && <p className="text-sm text-slate-500">{projectId ? "Pridajte investora, dozor alebo projektanta. Faktúru či denník im potom pošlete dvomi klikmi." : "Pridajte účtovníčku a ďalšie kontakty spoločné pre všetky stavby."}</p>}
      <ul className="divide-y divide-slate-100">
        {items.map((c) => (
          <li key={c.id} className="py-3 text-sm">
            {edit === c.id ? (
              <div className="flex flex-col gap-2">
                <PlainForm action={updateContact} hidden={{ contact_id: c.id, version: c.version }} submit="Uložiť">{(e) => <Fields c={c} e={e} p={c.id} />}</PlainForm>
                <div className="flex gap-2"><Button type="button" variant="ghost" onClick={() => setEdit(undefined)}>Zavrieť</Button>
                  <ActionButton action={removeContact} fields={{ contact_id: c.id }} variant="ghost" confirm={`Zmazať kontakt ${c.name}?`}>Zmazať</ActionButton></div>
              </div>
            ) : (
              <div className="flex items-start gap-2">
                <div className="min-w-0 flex-1">
                  <p className="font-medium">{c.name}{c.company && <span className="font-normal text-slate-600"> · {c.company}</span>}</p>
                  <p className="text-xs text-slate-500">{CONTACT_KIND[c.kind] ?? c.kind}</p>
                  <p className="flex flex-wrap gap-x-3 [overflow-wrap:anywhere]">
                    {c.phone && <a className="text-accent-700 hover:underline" href={`tel:${c.phone.replace(/[^+0-9]/g, "")}`}>{c.phone}</a>}
                    {c.email && <a className="text-accent-700 hover:underline" href={`mailto:${c.email}`}>{c.email}</a>}</p>
                </div>
                {manage && <Button type="button" variant="ghost" aria-label={`Upraviť kontakt ${c.name}`} onClick={() => setEdit(c.id)}>Upraviť</Button>}
              </div>
            )}
          </li>
        ))}
      </ul>
    </Card>
  );
}
