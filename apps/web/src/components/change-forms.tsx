"use client";
import { useActionState, useEffect, useRef, useState, type ReactNode } from "react";
import type { FormState } from "@/lib/api";
import { addChangeLine, changeStep, createChange, saveWorkflow, updateChange } from "@/app/(app)/changes-actions";
import { CO_REASON_LABEL, type ChangeDetail, type CoReason, type Workflow } from "@/lib/types-changes";
import { Button, Field, Input, Select, Textarea } from "./ui";
import { SubmitButton } from "./submit-button";
import { FormMessage } from "./form-message";

type Action = (s: FormState | undefined, fd: FormData) => Promise<FormState>;

function Form({ action, hidden, submit, children, reset = true }: {
  action: Action; hidden?: Record<string, string | number>; submit: string; children: (e: Record<string, string>) => ReactNode; reset?: boolean;
}) {
  const [state, formAction] = useActionState(action, undefined);
  const ref = useRef<HTMLFormElement>(null);
  useEffect(() => { if (state?.ok && reset) ref.current?.reset(); }, [state, reset]);
  return (
    <form ref={ref} action={formAction} className="flex flex-col gap-3">
      {Object.entries(hidden ?? {}).map(([k, v]) => <input key={k} type="hidden" name={k} value={String(v)} />)}
      <FormMessage state={state} />
      {children(state?.errors ?? {})}
      <div><SubmitButton>{submit}</SubmitButton></div>
    </form>
  );
}

function HeaderFields({ e, co }: { e: Record<string, string>; co?: ChangeDetail }) {
  return <>
    <Field label="Názov zmeny *" name="title" error={e.title}><Input name="title" required minLength={2} maxLength={200} defaultValue={co?.title} placeholder="Napr. Rozšírenie základov" /></Field>
    <div className="grid gap-3 sm:grid-cols-2">
      <Field label="Dôvod" name="reason" error={e.reason}>
        <Select name="reason" defaultValue={co?.reason ?? "client_request"}>
          {(Object.keys(CO_REASON_LABEL) as CoReason[]).map((r) => <option key={r} value={r}>{CO_REASON_LABEL[r]}</option>)}
        </Select>
      </Field>
      <Field label="Zmena termínu (dni)" name="days_extension" error={e.days_extension} hint="Kladné = predĺženie, záporné = skrátenie">
        <Input name="days_extension" type="number" min={-3650} max={3650} step={1} defaultValue={co?.days_extension ?? 0} />
      </Field>
    </div>
    <Field label="Číslo dodatku / požiadavky investora" name="client_reference" error={e.client_reference}><Input name="client_reference" maxLength={100} defaultValue={co?.client_reference ?? ""} placeholder="nepovinné" /></Field>
    <Field label="Popis a odôvodnenie" name="description" error={e.description}><Textarea name="description" rows={4} maxLength={4000} defaultValue={co?.description ?? ""} /></Field>
  </>;
}

export function NewChangeForm({ projectId }: { projectId: string }) {
  return <Form action={createChange} hidden={{ project_id: projectId }} submit="Vytvoriť návrh" reset={false}>{(e) => <HeaderFields e={e} />}</Form>;
}

export function EditChangeForm({ co }: { co: ChangeDetail }) {
  return <Form action={updateChange} hidden={{ co_id: co.id, version: co.version }} submit="Uložiť" reset={false}>{(e) => <HeaderFields e={e} co={co} />}</Form>;
}

export function ChangeLineForm({ coId, currency }: { coId: string; currency: string }) {
  return (
    <Form action={addChangeLine} hidden={{ co_id: coId }} submit="Pridať položku">
      {(e) => <>
        <fieldset className="flex gap-4 text-sm">
          <label className="flex items-center gap-2"><input type="radio" name="kind" value="more" defaultChecked />Práce naviac</label>
          <label className="flex items-center gap-2"><input type="radio" name="kind" value="less" />Menej práce (odpočet)</label>
        </fieldset>
        <Field label="Popis" name="description" error={e.description}><Input name="description" required maxLength={500} /></Field>
        <div className="grid grid-cols-3 gap-3">
          <Field label="Množstvo" name="quantity" error={e.quantity}><Input name="quantity" required inputMode="decimal" /></Field>
          <Field label="MJ" name="unit" error={e.unit}><Input name="unit" defaultValue="ks" maxLength={20} /></Field>
          <Field label={`Cena/MJ (${currency})`} name="unit_price" error={e.unit_price}><Input name="unit_price" required inputMode="decimal" placeholder="0,00" /></Field>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Kód položky rozpočtu" name="budget_code" error={e.budget_code} hint="Rovnaký kód ako v nahranom rozpočte (nepovinné)">
            <Input name="budget_code" maxLength={40} />
          </Field>
          <Field label={`Odhad vlastného nákladu/MJ (${currency})`} name="unit_cost" error={e.unit_cost}
            hint="Interný údaj pre controlling, investor ho nevidí (nepovinné)">
            <Input name="unit_cost" inputMode="decimal" placeholder="0,00" />
          </Field>
        </div>
      </>}
    </Form>
  );
}

/** Krok s dôvodom: zamietnutie (povinný), storno (povinný) alebo schválenie s nepovinnou poznámkou. */
export function ChangeStepWithText({ coId, version, step, label, confirm, required = true, variant = "secondary" }: {
  coId: string; version: number; step: "approve" | "reject" | "cancel"; label: string; confirm: string; required?: boolean;
  variant?: "primary" | "secondary";
}) {
  const [open, setOpen] = useState(false);
  const [state, formAction] = useActionState(changeStep, undefined);
  if (!open) return <Button variant={variant} type="button" onClick={() => setOpen(true)}>{label}</Button>;
  return (
    <form action={formAction} className="flex w-full flex-col gap-2 rounded-lg bg-slate-50 p-3 ring-1 ring-slate-200">
      <input type="hidden" name="co_id" value={coId} /><input type="hidden" name="version" value={version} />
      <input type="hidden" name="step" value={step} />
      <FormMessage state={state} />
      <Field label={required ? "Dôvod" : "Poznámka (nepovinné)"} name="reason">
        <Input name="reason" required={required} minLength={required ? 3 : undefined} maxLength={500} autoFocus />
      </Field>
      <div className="flex gap-2">
        <SubmitButton variant={step === "approve" ? "primary" : "danger"} pendingText="Pracujem…">{confirm}</SubmitButton>
        <Button variant="secondary" type="button" onClick={() => setOpen(false)}>Späť</Button>
      </div>
    </form>
  );
}

/** Editor postupu: názov, hranica sumy a kroky v poradí (rola + vlastný názov kroku). */
export function WorkflowForm({ roles, workflow }: { roles: { code: string; name: string }[]; workflow?: Workflow }) {
  const [steps, setSteps] = useState<{ key: number; role: string; label: string }[]>(
    workflow?.steps.map((s, i) => ({ key: i, role: s.role_code, label: s.label })) ?? [{ key: 0, role: "site_manager", label: "" }]);
  const [state, action] = useActionState(saveWorkflow, undefined);
  const move = (i: number, d: number) => setSteps((s) => {
    const n = [...s]; const j = i + d;
    if (j < 0 || j >= n.length) return s;
    [n[i], n[j]] = [n[j], n[i]];
    return n;
  });
  return (
    <form action={action} className="flex flex-col gap-3">
      {workflow && <><input type="hidden" name="workflow_id" value={workflow.id} /><input type="hidden" name="version" value={workflow.version} /></>}
      <FormMessage state={state} />
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Názov postupu" name="name" error={state?.errors?.name}><Input name="name" required minLength={2} maxLength={100} defaultValue={workflow?.name} placeholder="Napr. Veľké zmeny" /></Field>
        <Field label="Platí od sumy zmeny (bez DPH, €)" name="min_amount" error={state?.errors?.min_amount} hint="Absolútna hodnota; 0 = pre všetky">
          <Input name="min_amount" inputMode="decimal" defaultValue={workflow?.min_amount ?? "0"} />
        </Field>
      </div>
      <ol className="flex flex-col gap-2">
        {steps.map((s, i) => (
          <li key={s.key} className="flex flex-wrap items-end gap-2 rounded-lg bg-slate-50 p-2 ring-1 ring-slate-200">
            <span className="mb-2 w-6 text-center text-sm font-semibold text-slate-500">{i + 1}.</span>
            <div className="min-w-40 flex-1">
              <Field label="Schvaľuje rola" name="step_role">
                <Select name="step_role" value={s.role} onChange={(ev) => setSteps((x) => x.map((y) => (y.key === s.key ? { ...y, role: ev.target.value } : y)))}>
                  {roles.map((r) => <option key={r.code} value={r.code}>{r.name}</option>)}
                </Select>
              </Field>
            </div>
            <div className="min-w-40 flex-1">
              <Field label="Názov kroku" name="step_label">
                <Input name="step_label" maxLength={100} value={s.label} placeholder="podľa roly"
                  onChange={(ev) => setSteps((x) => x.map((y) => (y.key === s.key ? { ...y, label: ev.target.value } : y)))} />
              </Field>
            </div>
            <div className="mb-1 flex gap-1">
              <Button type="button" variant="ghost" onClick={() => move(i, -1)} disabled={i === 0} aria-label="Posunúť vyššie">↑</Button>
              <Button type="button" variant="ghost" onClick={() => move(i, 1)} disabled={i === steps.length - 1} aria-label="Posunúť nižšie">↓</Button>
              <Button type="button" variant="ghost" onClick={() => setSteps((x) => x.filter((y) => y.key !== s.key))} disabled={steps.length === 1}>Odstrániť</Button>
            </div>
          </li>
        ))}
      </ol>
      {steps.length < 10 && (
        <div>
          <Button type="button" variant="secondary" onClick={() => setSteps((x) => [...x, { key: Math.max(...x.map((y) => y.key)) + 1, role: "project_manager", label: "" }])}>
            + Pridať krok
          </Button>
        </div>
      )}
      <div><SubmitButton>Uložiť postup</SubmitButton></div>
    </form>
  );
}
