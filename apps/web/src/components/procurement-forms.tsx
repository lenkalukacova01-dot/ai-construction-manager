"use client";
import { cardLabels } from "@/components/data-table";
import { useActionState, useEffect, useRef, useState, type ReactNode } from "react";
import type { FormState } from "@/lib/api";
import {
  addOrderLine, createOrder, createSupplier, evaluateSupplier, orderStep, receiveOrder, saveProcurementSettings, updateOrder, updateSupplier,
} from "@/app/(app)/procurement-actions";
import { createInvoice } from "@/app/(app)/invoices/finance-actions";
import { formatNumber } from "@/lib/i18n";
import { SUPPLIER_KIND_LABEL, type OrderDetail, type ProcurementSettings, type Supplier, type SupplierKind } from "@/lib/types-procurement";
import { Button, Field, Input, Select, Textarea } from "./ui";
import { SubmitButton } from "./submit-button";
import { FormMessage } from "./form-message";

type Action = (s: FormState | undefined, fd: FormData) => Promise<FormState>;
type Option = { id: string; label: string };
const iso = (d: Date) => d.toISOString().slice(0, 10);

function Form({ action, hidden, submit, children, reset = true, variant }: {
  action: Action; hidden?: Record<string, string | number>; submit: string; children: (e: Record<string, string>) => ReactNode;
  reset?: boolean; variant?: "primary" | "secondary";
}) {
  const [state, formAction] = useActionState(action, undefined);
  const ref = useRef<HTMLFormElement>(null);
  useEffect(() => { if (state?.ok && reset) ref.current?.reset(); }, [state, reset]);
  return (
    <form ref={ref} action={formAction} className="flex flex-col gap-3">
      {Object.entries(hidden ?? {}).map(([k, v]) => <input key={k} type="hidden" name={k} value={String(v)} />)}
      <FormMessage state={state} />
      {children(state?.errors ?? {})}
      <SubmitButton variant={variant}>{submit}</SubmitButton>
    </form>
  );
}

// ------------------------------------------------------------ dodávateľ
function SupplierFields({ e, s }: { e: Record<string, string>; s?: Supplier }) {
  return <>
    <Field label="Názov firmy" name="name" error={e.name}><Input name="name" required minLength={2} maxLength={200} defaultValue={s?.name} /></Field>
    <div className="grid grid-cols-2 gap-3">
      <Field label="Typ" name="kind" error={e.kind}>
        <Select name="kind" defaultValue={s?.kind ?? "supplier"}>
          {(Object.keys(SUPPLIER_KIND_LABEL) as SupplierKind[]).map((k) => <option key={k} value={k}>{SUPPLIER_KIND_LABEL[k]}</option>)}
        </Select>
      </Field>
      <Field label="IČO" name="ico" error={e.ico}><Input name="ico" inputMode="numeric" pattern="\d{8}" maxLength={8} defaultValue={s?.ico ?? ""} /></Field>
    </div>
    <div className="grid grid-cols-2 gap-3">
      <Field label="DIČ" name="dic" error={e.dic}><Input name="dic" inputMode="numeric" pattern="\d{10}" maxLength={10} defaultValue={s?.dic ?? ""} /></Field>
      <Field label="IČ DPH" name="ic_dph" error={e.ic_dph}><Input name="ic_dph" maxLength={14} placeholder="SK…" defaultValue={s?.ic_dph ?? ""} /></Field>
    </div>
    <Field label="Adresa" name="address" error={e.address}><Input name="address" maxLength={300} defaultValue={s?.address ?? ""} /></Field>
    <div className="grid grid-cols-2 gap-3">
      <Field label="Kontaktná osoba" name="contact_person" error={e.contact_person}><Input name="contact_person" maxLength={200} defaultValue={s?.contact_person ?? ""} /></Field>
      <Field label="Telefón" name="phone" error={e.phone}><Input name="phone" type="tel" maxLength={30} defaultValue={s?.phone ?? ""} /></Field>
    </div>
    <Field label="E-mail" name="email" error={e.email}><Input name="email" type="email" maxLength={254} defaultValue={s?.email ?? ""} /></Field>
    <Field label="IBAN" name="iban" error={e.iban} hint="Overí sa kontrolný súčet"><Input name="iban" maxLength={42} defaultValue={s?.iban ?? ""} /></Field>
    <Field label="Profesie / sortiment" name="trades" error={e.trades}><Input name="trades" maxLength={500} placeholder="napr. betón, výstuž, elektro" defaultValue={s?.trades ?? ""} /></Field>
    <Field label="Poznámka" name="note" error={e.note}><Textarea name="note" rows={2} maxLength={2000} defaultValue={s?.note ?? ""} /></Field>
  </>;
}

export function NewSupplierForm({ orgId }: { orgId: string }) {
  return <Form action={createSupplier} hidden={{ org_id: orgId }} submit="Pridať dodávateľa">{(e) => <SupplierFields e={e} />}</Form>;
}

export function EditSupplierForm({ supplier }: { supplier: Supplier }) {
  return (
    <Form action={updateSupplier} hidden={{ supplier_id: supplier.id, version: supplier.version }} submit="Uložiť" reset={false}>
      {(e) => <SupplierFields e={e} s={supplier} />}
    </Form>
  );
}

const SCORES: [string, string][] = [["price_score", "Cena"], ["quality_score", "Kvalita"], ["deadline_score", "Termíny"], ["communication_score", "Komunikácia"]];

export function EvaluationForm({ supplierId, projects }: { supplierId: string; projects: Option[] }) {
  return (
    <Form action={evaluateSupplier} hidden={{ supplier_id: supplierId }} submit="Uložiť hodnotenie">
      {(e) => <>
        <Field label="Stavba" name="project_id" error={e.project_id} hint="Na každú stavbu máte jedno hodnotenie; opätovné uloženie ho prepíše">
          <Select name="project_id" defaultValue="">
            <option value="">— všeobecne —</option>
            {projects.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
          </Select>
        </Field>
        <div className="grid grid-cols-2 gap-3">
          {SCORES.map(([name, label]) => (
            <Field key={name} label={`${label} (1–5)`} name={name} error={e[name]}>
              <Select name={name} defaultValue="4">{[5, 4, 3, 2, 1].map((n) => <option key={n} value={n}>{"★".repeat(n)} {n}</option>)}</Select>
            </Field>
          ))}
        </div>
        <Field label="Komentár" name="comment" error={e.comment}><Textarea name="comment" rows={2} maxLength={2000} /></Field>
      </>}
    </Form>
  );
}

export function SettingsForm({ orgId, settings }: { orgId: string; settings: ProcurementSettings }) {
  return (
    <Form action={saveProcurementSettings} hidden={{ org_id: orgId }} submit="Uložiť nastavenia" reset={false}>
      {(e) => <>
        <Field label="Limit schvaľovania bez DPH" name="approval_limit" error={e.approval_limit}
          hint="Nad limit schvaľuje iba rola s neobmedzeným schvaľovaním (vlastník, projektový manažér). Prázdne = bez limitu.">
          <Input name="approval_limit" inputMode="decimal" defaultValue={settings.approval_limit?.replace(".", ",") ?? ""} />
        </Field>
        <label className="flex items-start gap-2 text-sm">
          <input type="checkbox" name="allow_self_approval" defaultChecked={settings.allow_self_approval} className="mt-1" />
          <span>Povoliť schválenie vlastnej objednávky (iba pre malé firmy s jedným schvaľovateľom)</span>
        </label>
      </>}
    </Form>
  );
}

// ------------------------------------------------------------ objednávka
function OrderFields({ e, suppliers, o }: { e: Record<string, string>; suppliers: Option[]; o?: OrderDetail }) {
  return <>
    <Field label="Dodávateľ" name="supplier_id" error={e.supplier_id}>
      <Select name="supplier_id" required defaultValue={o?.supplier_id ?? ""}>
        <option value="" disabled>— vyberte dodávateľa —</option>
        {suppliers.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
      </Select>
    </Field>
    <Field label="Predmet objednávky" name="title" error={e.title}><Input name="title" required minLength={2} maxLength={200} defaultValue={o?.title} /></Field>
    <div className="grid grid-cols-2 gap-3">
      <Field label="Termín dodania" name="delivery_date" error={e.delivery_date}><Input name="delivery_date" type="date" defaultValue={o?.delivery_date ?? ""} /></Field>
      <Field label="Miesto dodania" name="delivery_address" error={e.delivery_address}><Input name="delivery_address" maxLength={300} defaultValue={o?.delivery_address ?? ""} placeholder="stavba" /></Field>
    </div>
    <Field label="Poznámka pre dodávateľa" name="note" error={e.note}><Textarea name="note" rows={2} maxLength={2000} defaultValue={o?.note ?? ""} /></Field>
  </>;
}

export function NewOrderForm({ projectId, suppliers }: { projectId: string; suppliers: Option[] }) {
  return (
    <Form action={createOrder} hidden={{ project_id: projectId }} submit="Vytvoriť návrh">
      {(e) => <><OrderFields e={e} suppliers={suppliers} /><p className="text-xs text-slate-500">Položky pridáte v ďalšom kroku.</p></>}
    </Form>
  );
}

export function EditOrderForm({ order, suppliers }: { order: OrderDetail; suppliers: Option[] }) {
  return (
    <Form action={updateOrder} hidden={{ order_id: order.id, version: order.version }} submit="Uložiť hlavičku" reset={false} variant="secondary">
      {(e) => <OrderFields e={e} suppliers={suppliers} o={order} />}
    </Form>
  );
}

export function OrderLineForm({ orderId, currency, materials }: { orderId: string; currency: string; materials: (Option & { unit: string })[] }) {
  const [unit, setUnit] = useState("ks");
  return (
    <Form action={addOrderLine} hidden={{ order_id: orderId }} submit="Pridať položku">
      {(e) => <>
        {materials.length > 0 && (
          <Field label="Skladový materiál" name="material_id" error={e.material_id} hint="Pri príjme na sklad sa zapíše skladová príjemka">
            <Select name="material_id" defaultValue="" onChange={(ev) => setUnit(materials.find((m) => m.id === ev.target.value)?.unit ?? "ks")}>
              <option value="">— nie je skladová položka —</option>
              {materials.map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}
            </Select>
          </Field>
        )}
        <Field label="Popis" name="description" error={e.description}><Input name="description" required maxLength={500} /></Field>
        <div className="grid grid-cols-3 gap-3">
          <Field label="Množstvo" name="quantity" error={e.quantity}><Input name="quantity" required inputMode="decimal" /></Field>
          <Field label="MJ" name="unit" error={e.unit}><Input name="unit" key={unit} defaultValue={unit} maxLength={20} /></Field>
          <Field label="DPH %" name="vat_rate" error={e.vat_rate}>
            <Select name="vat_rate" defaultValue="23">{["23", "19", "5", "0"].map((r) => <option key={r} value={r}>{r} %</option>)}</Select>
          </Field>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <Field label={`Cena/MJ bez DPH (${currency})`} name="unit_price" error={e.unit_price}><Input name="unit_price" required inputMode="decimal" placeholder="0,00" /></Field>
          <Field label="Položka rozpočtu" name="budget_code" error={e.budget_code}><Input name="budget_code" maxLength={40} placeholder="nepovinné" /></Field>
        </div>
      </>}
    </Form>
  );
}

/** Krok s povinným dôvodom (zamietnutie, storno): najprv sa ukáže pole na dôvod. */
export function ReasonStep({ orderId, version, step, label, confirm }: { orderId: string; version: number; step: "reject" | "cancel"; label: string; confirm: string }) {
  const [open, setOpen] = useState(false);
  const [state, formAction] = useActionState(orderStep, undefined);
  if (!open) return <Button variant="secondary" type="button" onClick={() => setOpen(true)}>{label}</Button>;
  return (
    <form action={formAction} className="flex w-full flex-col gap-2 rounded-lg bg-slate-50 p-3 ring-1 ring-slate-200">
      <input type="hidden" name="order_id" value={orderId} /><input type="hidden" name="version" value={version} />
      <input type="hidden" name="step" value={step} />
      <FormMessage state={state} />
      <Field label="Dôvod" name="reason"><Input name="reason" required minLength={3} maxLength={500} autoFocus /></Field>
      <div className="flex gap-2">
        <SubmitButton variant="danger" pendingText="Pracujem…">{confirm}</SubmitButton>
        <Button variant="secondary" type="button" onClick={() => setOpen(false)}>Späť</Button>
      </div>
    </form>
  );
}

export function ReceiveForm({ order, warehouses }: { order: OrderDetail; warehouses: Option[] }) {
  const open = order.lines.filter((l) => Number(l.received_qty) < Number(l.quantity));
  const hasMaterial = open.some((l) => l.material_id);
  return (
    <Form action={receiveOrder} hidden={{ order_id: order.id }} submit="Prijať dodávku">
      {(e) => <>
        <div className="overflow-x-auto">
          <table className="cards w-full min-w-[420px] text-sm" style={cardLabels("Položka", "Zostáva", "Prijaté teraz")}>
            <thead><tr className="text-left text-xs uppercase text-slate-500">
              <th className="py-1 pr-2">Položka</th><th className="py-1 pr-2 text-right">Zostáva</th><th className="py-1 w-28">Prijaté teraz</th>
            </tr></thead>
            <tbody className="divide-y divide-slate-100">
              {open.map((l) => {
                const rest = (Number(l.quantity) - Number(l.received_qty)).toFixed(4).replace(/\.?0+$/, "");
                return (
                  <tr key={l.id}>
                    <td className="py-1.5 pr-2">{l.description}{l.material_code && <span className="ml-1 font-mono text-xs text-slate-500">{l.material_code}</span>}</td>
                    <td className="py-1.5 pr-2 text-right tabular-nums">{formatNumber(rest)} {l.unit}</td>
                    <td className="py-1.5"><Input name={`qty_${l.id}`} inputMode="decimal" aria-label={`Prijaté množstvo – ${l.description}`} placeholder={rest.replace(".", ",")} /></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Dátum príjmu" name="received_on" error={e.received_on}><Input name="received_on" type="date" required defaultValue={iso(new Date())} max={iso(new Date())} /></Field>
          <Field label="Dodací list" name="delivery_note" error={e.delivery_note}><Input name="delivery_note" maxLength={100} /></Field>
        </div>
        {hasMaterial && warehouses.length > 0 && (
          <Field label="Prijať materiál na sklad" name="warehouse_id" error={e.warehouse_id} hint="Prázdne = dodávka priamo na stavbu (bez skladovej príjemky)">
            <Select name="warehouse_id" defaultValue="">
              <option value="">— priamo na stavbu —</option>
              {warehouses.map((w) => <option key={w.id} value={w.id}>{w.label}</option>)}
            </Select>
          </Field>
        )}
        <Field label="Poznámka" name="note" error={e.note}><Input name="note" maxLength={1000} placeholder="napr. poškodené 2 vrecia" /></Field>
      </>}
    </Form>
  );
}

export function InvoiceFromOrderForm({ order, supplier }: { order: OrderDetail; supplier: { name: string; ico: string | null; ic_dph: string | null } }) {
  const today = new Date();
  const due = new Date(today.getTime() + 14 * 86400000);
  return (
    <Form action={createInvoice} submit="Zaevidovať faktúru" hidden={{
      project_id: order.project_id, direction: "received", purchase_order_id: order.id, partner_name: supplier.name,
      partner_ico: supplier.ico ?? "", partner_ic_dph: supplier.ic_dph ?? "",
    }}>
      {(e) => <>
        <Field label="Číslo faktúry dodávateľa" name="number" error={e.number}><Input name="number" required maxLength={40} /></Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Dátum vystavenia" name="issue_date" error={e.issue_date}><Input name="issue_date" type="date" required defaultValue={iso(today)} /></Field>
          <Field label="Splatnosť" name="due_date" error={e.due_date}><Input name="due_date" type="date" required defaultValue={iso(due)} /></Field>
        </div>
        <p className="text-xs text-slate-500">Faktúra sa vytvorí ako návrh s väzbou na objednávku. Položky doplníte na nasledujúcej stránke.</p>
      </>}
    </Form>
  );
}
