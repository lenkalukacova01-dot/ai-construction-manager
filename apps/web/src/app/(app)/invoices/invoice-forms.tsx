"use client";
import { useActionState, useEffect, useRef, useState } from "react";
import { addInvoiceLine, addPayment, cancelInvoice, createInvoice } from "./finance-actions";
import { COST_TYPES, COST_TYPE_LABEL } from "@/lib/types-economy";
import { METHOD_LABEL, VAT_MODE_LABEL, VAT_RATES, type VatMode } from "@/lib/types-finance";
import { Field, Input, Select, Textarea } from "@/components/ui";
import { SubmitButton } from "@/components/submit-button";
import { FormMessage } from "@/components/form-message";

const iso = (d: Date) => d.toISOString().slice(0, 10);

export function NewInvoiceForm({ projects, canIssue = true }: { projects: { id: string; label: string }[]; canIssue?: boolean }) {
  const [state, action] = useActionState(createInvoice, undefined);
  const [direction, setDirection] = useState<"received" | "issued">("received");
  const e = state?.errors ?? {};
  const today = new Date();
  const due = new Date(today.getTime() + 14 * 86400000);
  return (
    <form action={action} className="flex flex-col gap-3">
      <FormMessage state={state} />
      {projects.length === 1 ? <input type="hidden" name="project_id" value={projects[0].id} /> : (
        <Field label="Stavba" name="project_id" error={e.project_id}>
          <Select name="project_id" required defaultValue="">
            <option value="" disabled>— vyberte stavbu —</option>
            {projects.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
          </Select>
        </Field>
      )}
      <Field label="Typ faktúry" name="direction">
        <Select name="direction" value={direction} onChange={(ev) => setDirection(ev.target.value as "received" | "issued")}>
          <option value="received">Prijatá (od dodávateľa)</option>
          {canIssue && <option value="issued">Vydaná (odberateľovi)</option>}
        </Select>
      </Field>
      {direction === "received"
        ? <Field label="Číslo faktúry dodávateľa" name="number" error={e.number}><Input name="number" required maxLength={40} /></Field>
        : <p className="text-xs text-slate-500">Číslo vydanej faktúry (FA{today.getFullYear()}-0001…) sa pridelí automaticky pri vystavení, bez medzier v rade.</p>}
      <Field label={direction === "received" ? "Dodávateľ" : "Odberateľ"} name="partner_name" error={e.partner_name}>
        <Input name="partner_name" required minLength={2} maxLength={200} />
      </Field>
      {direction === "issued" && (
        <Field label="Adresa odberateľa" name="partner_address" error={e.partner_address}>
          <Input name="partner_address" required minLength={3} maxLength={300} placeholder="Ulica 1, 010 01 Mesto" />
        </Field>
      )}
      <div className="grid grid-cols-2 gap-3">
        <Field label="IČO" name="partner_ico" error={e.partner_ico}><Input name="partner_ico" inputMode="numeric" pattern="\d{8}" maxLength={8} /></Field>
        <Field label="IČ DPH" name="partner_ic_dph" error={e.partner_ic_dph}><Input name="partner_ic_dph" maxLength={14} placeholder="SK…" /></Field>
      </div>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Dátum vystavenia" name="issue_date" error={e.issue_date}><Input name="issue_date" type="date" required defaultValue={iso(today)} /></Field>
        <Field label="Splatnosť" name="due_date" error={e.due_date}><Input name="due_date" type="date" required defaultValue={iso(due)} /></Field>
      </div>
      <Field label="Dátum dodania (DUZP)" name="tax_point_date" error={e.tax_point_date} hint="Prázdne = dátum vystavenia">
        <Input name="tax_point_date" type="date" />
      </Field>
      <Field label="Režim DPH" name="vat_mode" error={e.vat_mode}>
        <Select name="vat_mode" defaultValue="standard">
          {(Object.keys(VAT_MODE_LABEL) as VatMode[]).map((m) => <option key={m} value={m}>{VAT_MODE_LABEL[m]}</option>)}
        </Select>
      </Field>
      {direction === "received" && (
        <Field label="Variabilný symbol" name="variable_symbol" error={e.variable_symbol}><Input name="variable_symbol" inputMode="numeric" pattern="\d{1,10}" maxLength={10} /></Field>
      )}
      <Field label="Poznámka" name="note" error={e.note}><Textarea name="note" rows={2} maxLength={2000} /></Field>
      <SubmitButton>Vytvoriť návrh faktúry</SubmitButton>
    </form>
  );
}

export function LineForm({ invoiceId, currency, vatMode, codes, received }: {
  invoiceId: string; currency: string; vatMode: VatMode; codes: { code: string; name: string }[]; received: boolean;
}) {
  const [state, action] = useActionState(addInvoiceLine, undefined);
  const ref = useRef<HTMLFormElement>(null);
  useEffect(() => { if (state?.ok) ref.current?.reset(); }, [state]);
  const e = state?.errors ?? {};
  const zeroOnly = vatMode !== "standard";
  return (
    <form ref={ref} action={action} className="flex flex-col gap-3">
      <input type="hidden" name="invoice_id" value={invoiceId} />
      <FormMessage state={state} />
      <Field label="Popis" name="description" error={e.description}><Input name="description" required maxLength={500} /></Field>
      <div className="grid grid-cols-3 gap-3">
        <Field label="Množstvo" name="quantity" error={e.quantity}><Input name="quantity" required inputMode="decimal" placeholder="1" /></Field>
        <Field label="MJ" name="unit" error={e.unit}><Input name="unit" defaultValue="ks" maxLength={20} /></Field>
        <Field label="DPH %" name="vat_rate" error={e.vat_rate}>
          <Select name="vat_rate" defaultValue={zeroOnly ? "0" : "23"}>
            {(zeroOnly ? ["0"] : VAT_RATES).map((r) => <option key={r} value={r}>{r} %</option>)}
          </Select>
        </Field>
      </div>
      <Field label={`Jednotková cena bez DPH (${currency})`} name="unit_price" error={e.unit_price}>
        <Input name="unit_price" required inputMode="decimal" placeholder="0,00" />
      </Field>
      {received && <>
        <Field label="Typ nákladu" name="cost_type" error={e.cost_type}>
          <Select name="cost_type" defaultValue="material">{COST_TYPES.map((c) => <option key={c} value={c}>{COST_TYPE_LABEL[c]}</option>)}</Select>
        </Field>
        <Field label="Položka rozpočtu" name="budget_code" error={e.budget_code} hint="Po schválení sa suma bez DPH zapíše ako náklad stavby">
          {codes.length > 0 ? (
            <Select name="budget_code" defaultValue="">
              <option value="">— bez priradenia —</option>
              {codes.map((c) => <option key={c.code} value={c.code}>{c.code} · {c.name}</option>)}
            </Select>
          ) : <Input name="budget_code" maxLength={40} placeholder="kód položky (nepovinné)" />}
        </Field>
      </>}
      <SubmitButton>Pridať riadok</SubmitButton>
    </form>
  );
}

export function PaymentForm({ invoiceId, currency, remaining }: { invoiceId: string; currency: string; remaining: string }) {
  const [state, action] = useActionState(addPayment, undefined);
  const ref = useRef<HTMLFormElement>(null);
  useEffect(() => { if (state?.ok) ref.current?.reset(); }, [state]);
  const e = state?.errors ?? {};
  return (
    <form ref={ref} action={action} className="flex flex-col gap-3">
      <input type="hidden" name="invoice_id" value={invoiceId} />
      <FormMessage state={state} />
      <div className="grid grid-cols-2 gap-3">
        <Field label="Dátum úhrady" name="paid_on" error={e.paid_on}><Input name="paid_on" type="date" required defaultValue={iso(new Date())} max={iso(new Date())} /></Field>
        <Field label={`Suma (${currency})`} name="amount" error={e.amount}><Input name="amount" required inputMode="decimal" defaultValue={remaining.replace(".", ",")} /></Field>
      </div>
      <Field label="Spôsob" name="method" error={e.method}>
        <Select name="method" defaultValue="bank">{Object.entries(METHOD_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select>
      </Field>
      <Field label="Poznámka" name="note" error={e.note}><Input name="note" maxLength={500} /></Field>
      <SubmitButton>Zapísať úhradu</SubmitButton>
    </form>
  );
}

export function CancelForm({ invoiceId, projectId }: { invoiceId: string; projectId: string }) {
  const [state, action] = useActionState(cancelInvoice, undefined);
  const e = state?.errors ?? {};
  return (
    <form action={action} className="flex flex-col gap-3"
      onSubmit={(ev) => { if (!window.confirm("Stornovať faktúru? Náklady z nej sa odpočítajú zo stavby.")) ev.preventDefault(); }}>
      <input type="hidden" name="invoice_id" value={invoiceId} />
      <input type="hidden" name="project_id" value={projectId} />
      <FormMessage state={state} />
      <Field label="Dôvod storna" name="reason" error={e.reason}><Input name="reason" required minLength={3} maxLength={500} /></Field>
      <SubmitButton variant="secondary">Stornovať faktúru</SubmitButton>
    </form>
  );
}
