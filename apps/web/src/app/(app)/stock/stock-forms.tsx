"use client";
import { useActionState, useEffect, useRef, type ReactNode } from "react";
import type { FormState } from "@/lib/api";
import { adjustStock, createMaterial, createWarehouse, issueStock, receiveStock, reverseMovement } from "./stock-actions";
import { COST_TYPES, COST_TYPE_LABEL } from "@/lib/types-economy";
import type { Material } from "@/lib/types-stock";
import { Field, Input, Select } from "@/components/ui";
import { SubmitButton } from "@/components/submit-button";
import { FormMessage } from "@/components/form-message";

type Action = (s: FormState | undefined, fd: FormData) => Promise<FormState>;
const today = () => new Date().toISOString().slice(0, 10);

function ResettingForm({ action, hidden, submit, children, variant }: {
  action: Action; hidden?: Record<string, string>; submit: string; children: (e: Record<string, string>) => ReactNode; variant?: "primary" | "secondary";
}) {
  const [state, formAction] = useActionState(action, undefined);
  const ref = useRef<HTMLFormElement>(null);
  useEffect(() => { if (state?.ok) ref.current?.reset(); }, [state]);
  return (
    <form ref={ref} action={formAction} className="flex flex-col gap-3">
      {Object.entries(hidden ?? {}).map(([k, v]) => <input key={k} type="hidden" name={k} value={v} />)}
      <FormMessage state={state} />
      {children(state?.errors ?? {})}
      <SubmitButton variant={variant}>{submit}</SubmitButton>
    </form>
  );
}

function MaterialSelect({ materials, error }: { materials: Material[]; error?: string }) {
  return (
    <Field label="Materiál" name="material_id" error={error}>
      <Select name="material_id" required defaultValue="">
        <option value="" disabled>— vyberte materiál —</option>
        {materials.map((m) => <option key={m.id} value={m.id}>{m.code} · {m.name} ({m.unit})</option>)}
      </Select>
    </Field>
  );
}

export function ReceiptForm({ warehouseId, materials, currency }: { warehouseId: string; materials: Material[]; currency: string }) {
  return (
    <ResettingForm action={receiveStock} hidden={{ warehouse_id: warehouseId }} submit="Zapísať príjem">
      {(e) => <>
        <MaterialSelect materials={materials} error={e.material_id} />
        <div className="grid grid-cols-2 gap-3">
          <Field label="Množstvo" name="quantity" error={e.quantity}><Input name="quantity" required inputMode="decimal" /></Field>
          <Field label={`Cena/MJ bez DPH (${currency})`} name="unit_price" error={e.unit_price}><Input name="unit_price" required inputMode="decimal" placeholder="0,00" /></Field>
        </div>
        <Field label="Dátum" name="movement_date" error={e.movement_date}><Input name="movement_date" type="date" required defaultValue={today()} max={today()} /></Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Dodávateľ" name="supplier_name" error={e.supplier_name}><Input name="supplier_name" maxLength={300} /></Field>
          <Field label="Dodací list / doklad" name="document_number" error={e.document_number}><Input name="document_number" maxLength={100} /></Field>
        </div>
      </>}
    </ResettingForm>
  );
}

export function IssueForm({ warehouseId, materials, projects }: { warehouseId: string; materials: Material[]; projects: { id: string; label: string }[] }) {
  return (
    <ResettingForm action={issueStock} hidden={{ warehouse_id: warehouseId }} submit="Vydať na stavbu">
      {(e) => <>
        <MaterialSelect materials={materials} error={e.material_id} />
        <Field label="Stavba" name="project_id" error={e.project_id}>
          <Select name="project_id" required defaultValue="">
            <option value="" disabled>— vyberte stavbu —</option>
            {projects.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}
          </Select>
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Množstvo" name="quantity" error={e.quantity}><Input name="quantity" required inputMode="decimal" /></Field>
          <Field label="Položka rozpočtu" name="budget_code" error={e.budget_code}><Input name="budget_code" maxLength={40} placeholder="nepovinné" /></Field>
        </div>
        <Field label="Dátum" name="movement_date" error={e.movement_date}><Input name="movement_date" type="date" required defaultValue={today()} max={today()} /></Field>
        <Field label="Poznámka" name="note" error={e.note}><Input name="note" maxLength={1000} /></Field>
        <p className="text-xs text-slate-500">Materiál sa ocení priemernou skladovou cenou a zapíše ako náklad stavby.</p>
      </>}
    </ResettingForm>
  );
}

export function AdjustForm({ warehouseId, materials, currency }: { warehouseId: string; materials: Material[]; currency: string }) {
  return (
    <ResettingForm action={adjustStock} hidden={{ warehouse_id: warehouseId }} submit="Zapísať inventúru" variant="secondary">
      {(e) => <>
        <MaterialSelect materials={materials} error={e.material_id} />
        <div className="grid grid-cols-2 gap-3">
          <Field label="Napočítané množstvo" name="counted_quantity" error={e.counted_quantity}><Input name="counted_quantity" required inputMode="decimal" /></Field>
          <Field label={`Cena/MJ (${currency})`} name="unit_price" error={e.unit_price} hint="Iba pri prebytku na prázdnom sklade"><Input name="unit_price" inputMode="decimal" /></Field>
        </div>
        <Field label="Dátum" name="movement_date" error={e.movement_date}><Input name="movement_date" type="date" required defaultValue={today()} max={today()} /></Field>
        <Field label="Dôvod rozdielu" name="note" error={e.note}><Input name="note" required minLength={3} maxLength={1000} /></Field>
      </>}
    </ResettingForm>
  );
}

export function WarehouseForm() {
  return (
    <ResettingForm action={createWarehouse} submit="Založiť sklad" variant="secondary">
      {(e) => <>
        <div className="grid grid-cols-3 gap-3">
          <Field label="Kód" name="code" error={e.code}><Input name="code" required maxLength={20} placeholder="HL" /></Field>
          <div className="col-span-2"><Field label="Názov" name="name" error={e.name}><Input name="name" required minLength={2} maxLength={200} /></Field></div>
        </div>
        <Field label="Adresa" name="address" error={e.address}><Input name="address" maxLength={300} /></Field>
      </>}
    </ResettingForm>
  );
}

export function MaterialForm() {
  return (
    <ResettingForm action={createMaterial} submit="Pridať materiál" variant="secondary">
      {(e) => <>
        <div className="grid grid-cols-3 gap-3">
          <Field label="Kód" name="code" error={e.code}><Input name="code" required maxLength={40} /></Field>
          <div className="col-span-2"><Field label="Názov" name="name" error={e.name}><Input name="name" required minLength={2} maxLength={200} /></Field></div>
        </div>
        <div className="grid grid-cols-3 gap-3">
          <Field label="MJ" name="unit" error={e.unit}><Input name="unit" required maxLength={20} placeholder="ks" /></Field>
          <Field label="Min. zásoba" name="min_quantity" error={e.min_quantity}><Input name="min_quantity" inputMode="decimal" placeholder="0" /></Field>
          <Field label="Typ nákladu" name="cost_type" error={e.cost_type}>
            <Select name="cost_type" defaultValue="material">{COST_TYPES.map((c) => <option key={c} value={c}>{COST_TYPE_LABEL[c]}</option>)}</Select>
          </Field>
        </div>
      </>}
    </ResettingForm>
  );
}

export function ReverseForm({ movementId }: { movementId: string }) {
  const [state, formAction] = useActionState(reverseMovement, undefined);
  return (
    <details className="text-xs">
      <summary className="cursor-pointer text-accent-700">Storno</summary>
      <form action={formAction} className="mt-2 flex items-start gap-2">
        <input type="hidden" name="movement_id" value={movementId} />
        <input name="reason" required minLength={3} maxLength={500} placeholder="Dôvod storna" aria-label="Dôvod storna"
          className="min-h-8 w-40 rounded border border-slate-300 px-2" />
        <SubmitButton variant="secondary" className="min-h-8 px-2 text-xs" pendingText="…">Stornovať</SubmitButton>
      </form>
      {state && !state.ok && <div className="mt-1"><FormMessage state={state} /></div>}
    </details>
  );
}
