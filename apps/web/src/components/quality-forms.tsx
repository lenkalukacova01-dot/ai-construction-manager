"use client";
import { useActionState, useEffect, useRef, useState, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import type { FormState } from "@/lib/api";
import {
  addItem, closeIncident, completeQualityUpload, createIncident, createInspection, createIssue, createTemplate, createTraining,
  evaluateItem, issueStep, startQualityUpload, updateIncident, updateInspection, updateIssue, updateTemplate,
} from "@/app/(app)/quality-actions";
import {
  INCIDENT_KIND_LABEL, INCIDENT_KINDS, INSPECTION_KIND_LABEL, INSPECTION_KINDS, ITEM_RESULT_LABEL, SEVERITIES, SEVERITY_LABEL,
  type IncidentDetail, type IncidentKind, type InspectionDetail, type IssueDetail, type Item, type ItemResult, type Template,
} from "@/lib/types-quality";
import { Button, cx, Field, Input, Select, Textarea } from "./ui";
import { SubmitButton } from "./submit-button";
import { FormMessage } from "./form-message";

type Action = (s: FormState | undefined, fd: FormData) => Promise<FormState>;
export type Option = { id: string; label: string };

function today(): string {
  const d = new Date();
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
}
function nowLocal(): string {
  const d = new Date();
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}

function Form({ action, hidden, submit, children, reset = true, variant }: {
  action: Action; hidden?: Record<string, string | number>; submit: string; children: (e: Record<string, string>) => ReactNode;
  reset?: boolean; variant?: "primary" | "secondary" | "danger";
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

function SeveritySelect({ value }: { value?: string }) {
  return (
    <Select name="severity" defaultValue={value ?? "medium"}>
      {SEVERITIES.map((s) => <option key={s} value={s}>{SEVERITY_LABEL[s]}</option>)}
    </Select>
  );
}

// ------------------------------------------------------------ šablóny
export function TemplateForm({ orgId, template }: { orgId: string; template?: Template }) {
  return (
    <Form action={template ? updateTemplate : createTemplate} reset={!template} submit={template ? "Uložiť šablónu" : "Pridať šablónu"}
      hidden={template ? { template_id: template.id, version: template.version } : { org_id: orgId }}>
      {(e) => <>
        <Field label="Názov" name="name" error={e.name}><Input name="name" required minLength={2} maxLength={200} defaultValue={template?.name} /></Field>
        <Field label="Druh kontroly" name="kind" error={e.kind}>
          <Select name="kind" defaultValue={template?.kind ?? "structure"}>
            {INSPECTION_KINDS.map((k) => <option key={k} value={k}>{INSPECTION_KIND_LABEL[k]}</option>)}
          </Select>
        </Field>
        <Field label="Kontrolované body (každý na nový riadok)" name="items" error={e.items}>
          <Textarea name="items" rows={6} required defaultValue={template?.items.join("\n")}
            placeholder={"Krytie výstuže podľa PD\nPriemery a rozostupy prútov\nDištančné podložky"} />
        </Field>
      </>}
    </Form>
  );
}

// ------------------------------------------------------------ kontroly
export function NewInspectionForm({ projectId, templates }: { projectId: string; templates: Template[] }) {
  const [tpl, setTpl] = useState("");
  const chosen = templates.find((t) => t.id === tpl);
  return (
    <Form action={createInspection} hidden={{ project_id: projectId }} submit="Založiť kontrolu">
      {(e) => <>
        {templates.length > 0 && (
          <Field label="Šablóna" name="template_id" error={e.template_id} hint="Kontrolované body sa skopírujú do kontroly">
            <Select name="template_id" value={tpl} onChange={(ev) => setTpl(ev.target.value)}>
              <option value="">— bez šablóny —</option>
              {templates.map((t) => <option key={t.id} value={t.id}>{t.name}</option>)}
            </Select>
          </Field>
        )}
        <Field label="Druh" name="kind" error={e.kind}>
          <Select name="kind" key={chosen?.id ?? "none"} defaultValue={chosen?.kind ?? "structure"}>
            {INSPECTION_KINDS.map((k) => <option key={k} value={k}>{INSPECTION_KIND_LABEL[k]}</option>)}
          </Select>
        </Field>
        <Field label="Názov" name="title" error={e.title}><Input name="title" required minLength={2} maxLength={200} placeholder="napr. Výstuž stropu nad 2. NP" /></Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Dátum" name="inspection_date" error={e.inspection_date}><Input name="inspection_date" type="date" required max={today()} defaultValue={today()} /></Field>
          <Field label="Miesto" name="location" error={e.location}><Input name="location" maxLength={200} placeholder="podlažie, os, miestnosť" /></Field>
        </div>
        <Field label="Účastníci" name="participants" error={e.participants}><Input name="participants" maxLength={1000} placeholder="napr. TDI Ing. Novák, stavbyvedúci" /></Field>
        <Field label={chosen ? "Ďalšie body (voliteľné, každý na nový riadok)" : "Kontrolované body (každý na nový riadok)"} name="items" error={e.items}>
          <Textarea name="items" rows={4} required={!chosen} />
        </Field>
      </>}
    </Form>
  );
}

export function EditInspectionForm({ ins }: { ins: InspectionDetail }) {
  return (
    <Form action={updateInspection} hidden={{ inspection_id: ins.id, version: ins.version }} submit="Uložiť" reset={false} variant="secondary">
      {(e) => <>
        <Field label="Názov" name="title" error={e.title}><Input name="title" required minLength={2} maxLength={200} defaultValue={ins.title} /></Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Dátum" name="inspection_date" error={e.inspection_date}><Input name="inspection_date" type="date" required max={today()} defaultValue={ins.inspection_date} /></Field>
          <Field label="Miesto" name="location" error={e.location}><Input name="location" maxLength={200} defaultValue={ins.location ?? ""} /></Field>
        </div>
        <Field label="Účastníci" name="participants" error={e.participants}><Input name="participants" maxLength={1000} defaultValue={ins.participants ?? ""} /></Field>
        <Field label="Poznámka" name="note" error={e.note}><Textarea name="note" rows={2} maxLength={4000} defaultValue={ins.note ?? ""} /></Field>
      </>}
    </Form>
  );
}

const RESULT_STYLE: Record<ItemResult, string> = {
  ok: "bg-green-600 text-white ring-green-600", nok: "bg-red-600 text-white ring-red-600", na: "bg-navy-700 text-white ring-slate-600",
};

/** Vyhodnotenie jednej položky: tri veľké tlačidlá (vhodné na mobil) a poznámka. */
export function ItemEvaluation({ item }: { item: Item }) {
  const [state, action] = useActionState(evaluateItem, undefined);
  const [note, setNote] = useState(item.result === "nok" || !!item.note);
  return (
    <form action={action} className="flex flex-col gap-2">
      <input type="hidden" name="item_id" value={item.id} />
      <input type="hidden" name="version" value={item.version} />
      <div className="flex flex-wrap gap-2" role="group" aria-label={`Výsledok: ${item.text}`}>
        {(Object.keys(ITEM_RESULT_LABEL) as ItemResult[]).map((r) => (
          <button key={r} type="submit" name="result" value={r} aria-pressed={item.result === r}
            onClick={() => { if (r === "nok") setNote(true); }}
            className={cx("min-h-10 rounded-lg px-3 text-sm font-semibold ring-1",
              item.result === r ? RESULT_STYLE[r] : "bg-surface text-slate-700 ring-slate-300 hover:bg-slate-50")}>
            {ITEM_RESULT_LABEL[r]}
          </button>
        ))}
        {!note && <button type="button" className="text-xs text-accent-700 hover:underline" onClick={() => setNote(true)}>+ poznámka</button>}
      </div>
      {note && <Input name="note" maxLength={1000} defaultValue={item.note ?? ""} placeholder="Zistenie (pri nevyhovujúcej položke sa prenesie do nedostatku)" />}
      {state && !state.ok && <FormMessage state={state} />}
    </form>
  );
}

export function AddItemForm({ inspectionId }: { inspectionId: string }) {
  return (
    <Form action={addItem} hidden={{ inspection_id: inspectionId }} submit="Pridať bod" variant="secondary">
      {(e) => <Field label="Nový kontrolovaný bod" name="text" error={e.text}><Input name="text" required maxLength={500} /></Field>}
    </Form>
  );
}

// ------------------------------------------------------------ nedostatky
function IssueFields({ e, members, suppliers, i }: { e: Record<string, string>; members: Option[]; suppliers: Option[]; i?: IssueDetail }) {
  return <>
    <Field label="Nedostatok" name="title" error={e.title}><Input name="title" required minLength={2} maxLength={200} defaultValue={i?.title} /></Field>
    <Field label="Popis" name="description" error={e.description}><Textarea name="description" rows={2} maxLength={4000} defaultValue={i?.description ?? ""} /></Field>
    <div className="grid grid-cols-2 gap-3">
      <Field label="Miesto" name="location" error={e.location}><Input name="location" maxLength={200} defaultValue={i?.location ?? ""} /></Field>
      <Field label="Závažnosť" name="severity" error={e.severity}><SeveritySelect value={i?.severity} /></Field>
    </div>
    <Field label="Nápravné opatrenie" name="corrective_action" error={e.corrective_action}>
      <Textarea name="corrective_action" rows={2} maxLength={2000} defaultValue={i?.corrective_action ?? ""} />
    </Field>
    <div className="grid grid-cols-2 gap-3">
      <Field label="Zodpovedná osoba" name="responsible_user_id" error={e.responsible_user_id} hint="Dostane e-mail a nedostatok uvidí">
        <Select name="responsible_user_id" defaultValue={i?.responsible_user_id ?? ""}>
          <option value="">— nikto —</option>
          {members.map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}
        </Select>
      </Field>
      <Field label="Termín odstránenia" name="due_date" error={e.due_date}><Input name="due_date" type="date" defaultValue={i?.due_date ?? ""} /></Field>
    </div>
    {suppliers.length > 0 && (
      <Field label="Subdodávateľ" name="responsible_supplier_id" error={e.responsible_supplier_id}>
        <Select name="responsible_supplier_id" defaultValue={i?.responsible_supplier_id ?? ""}>
          <option value="">—</option>
          {suppliers.map((s) => <option key={s.id} value={s.id}>{s.label}</option>)}
        </Select>
      </Field>
    )}
  </>;
}

export function NewIssueForm({ projectId, members, suppliers }: { projectId: string; members: Option[]; suppliers: Option[] }) {
  return (
    <Form action={createIssue} hidden={{ project_id: projectId }} submit="Zapísať nedostatok">
      {(e) => <>
        <Field label="Oblasť" name="category" error={e.category}>
          <Select name="category" defaultValue="quality"><option value="quality">Kvalita</option><option value="safety">BOZP</option></Select>
        </Field>
        <IssueFields e={e} members={members} suppliers={suppliers} />
      </>}
    </Form>
  );
}

export function EditIssueForm({ issue, members, suppliers }: { issue: IssueDetail; members: Option[]; suppliers: Option[] }) {
  return (
    <Form action={updateIssue} hidden={{ issue_id: issue.id, version: issue.version }} submit="Uložiť zmeny" reset={false} variant="secondary">
      {(e) => <IssueFields e={e} members={members} suppliers={suppliers} i={issue} />}
    </Form>
  );
}

/** Krok s povinným textom (odstránenie, vrátenie, zrušenie) – rozbalí sa až po kliknutí. */
export function IssueTextStep({ issueId, version, step, label, field, fieldLabel, submit, variant = "secondary" }: {
  issueId: string; version: number; step: "resolve" | "reject" | "cancel"; label: string; field: "note" | "reason"; fieldLabel: string;
  submit: string; variant?: "primary" | "secondary" | "danger";
}) {
  const [open, setOpen] = useState(false);
  const [state, action] = useActionState(issueStep, undefined);
  if (!open) return <Button variant={variant} type="button" onClick={() => setOpen(true)}>{label}</Button>;
  return (
    <form action={action} className="flex w-full flex-col gap-2 rounded-lg bg-slate-50 p-3 ring-1 ring-slate-200">
      <input type="hidden" name="issue_id" value={issueId} /><input type="hidden" name="version" value={version} />
      <input type="hidden" name="step" value={step} />
      <FormMessage state={state} />
      <Field label={fieldLabel} name={field}>
        {field === "note" ? <Textarea name="note" rows={3} required minLength={3} maxLength={2000} autoFocus />
          : <Input name="reason" required minLength={3} maxLength={500} autoFocus />}
      </Field>
      <div className="flex gap-2">
        <SubmitButton variant={step === "resolve" ? "primary" : "danger"} pendingText="Pracujem…">{submit}</SubmitButton>
        <Button variant="secondary" type="button" onClick={() => setOpen(false)}>Späť</Button>
      </div>
    </form>
  );
}

// ------------------------------------------------------------ BOZP
export function TrainingForm({ projectId, employees }: { projectId: string; employees: Option[] }) {
  const [filter, setFilter] = useState("");
  const shown = employees.filter((x) => x.label.toLowerCase().includes(filter.toLowerCase()));
  return (
    <Form action={createTraining} hidden={{ project_id: projectId }} submit="Zapísať školenie">
      {(e) => <>
        <Field label="Téma" name="topic" error={e.topic}><Input name="topic" required minLength={2} maxLength={200} placeholder="napr. Práce vo výškach, vstupné školenie" /></Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Dátum" name="training_date" error={e.training_date}><Input name="training_date" type="date" required max={today()} defaultValue={today()} /></Field>
          <Field label="Platné do" name="valid_until" error={e.valid_until} hint="Pred koncom platnosti príde upozornenie"><Input name="valid_until" type="date" /></Field>
        </div>
        <Field label="Školiteľ" name="trainer" error={e.trainer}><Input name="trainer" required minLength={2} maxLength={200} /></Field>
        <fieldset className="flex flex-col gap-2">
          <legend className="mb-1 text-sm font-medium text-slate-700">Účastníci {e.employee_ids && <span className="text-crit-600">– {e.employee_ids}</span>}</legend>
          {employees.length > 8 && <Input value={filter} onChange={(ev) => setFilter(ev.target.value)} placeholder="Hľadať zamestnanca" aria-label="Hľadať zamestnanca" />}
          <div className="max-h-56 overflow-y-auto rounded-lg ring-1 ring-slate-200">
            {employees.map((x) => (
              <label key={x.id} className={cx("flex min-h-10 items-center gap-2 px-3 text-sm hover:bg-slate-50", !shown.includes(x) && "hidden")}>
                <input type="checkbox" name="employee_ids" value={x.id} className="h-4 w-4" />{x.label}
              </label>
            ))}
          </div>
        </fieldset>
        <Field label="Poznámka" name="note" error={e.note}><Textarea name="note" rows={2} maxLength={2000} /></Field>
      </>}
    </Form>
  );
}

export function IncidentForm({ projectId, employees }: { projectId: string; employees: Option[] }) {
  const [kind, setKind] = useState<IncidentKind>("hazard");
  return (
    <Form action={createIncident} hidden={{ project_id: projectId }} submit="Odoslať hlásenie">
      {(e) => <>
        <Field label="Čo hlásite" name="kind" error={e.kind}>
          <Select name="kind" value={kind} onChange={(ev) => setKind(ev.target.value as IncidentKind)}>
            {INCIDENT_KINDS.map((k) => <option key={k} value={k}>{INCIDENT_KIND_LABEL[k]}</option>)}
          </Select>
        </Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Kedy" name="occurred_at" error={e.occurred_at}><Input name="occurred_at" type="datetime-local" required max={nowLocal()} defaultValue={nowLocal()} /></Field>
          <Field label="Závažnosť" name="severity" error={e.severity}><SeveritySelect /></Field>
        </div>
        <Field label="Miesto" name="location" error={e.location}><Input name="location" maxLength={200} placeholder="napr. lešenie severná strana" /></Field>
        <Field label="Popis" name="description" error={e.description}><Textarea name="description" rows={3} required minLength={5} maxLength={4000} /></Field>
        <Field label="Okamžité opatrenie" name="immediate_action" error={e.immediate_action}>
          <Textarea name="immediate_action" rows={2} maxLength={2000} placeholder="napr. priestor ohradený, práce zastavené" />
        </Field>
        {kind === "injury" && (
          <div className="flex flex-col gap-3 rounded-lg bg-red-50 p-3 ring-1 ring-red-200">
            <p className="text-xs text-slate-600">Údaje o zranení uvidí iba nahlasovateľ, projektový manažér, personalista a vlastník.</p>
            {employees.length > 0 && (
              <Field label="Zranený zamestnanec" name="injured_employee_id" error={e.injured_employee_id}>
                <Select name="injured_employee_id" defaultValue="">
                  <option value="">— neuvedený / externý —</option>
                  {employees.map((x) => <option key={x.id} value={x.id}>{x.label}</option>)}
                </Select>
              </Field>
            )}
            <Field label="Popis zranenia" name="injury_description" error={e.injury_description}>
              <Textarea name="injury_description" rows={2} maxLength={2000} placeholder={employees.length ? undefined : "Kto je zranený a aké je zranenie"} />
            </Field>
          </div>
        )}
      </>}
    </Form>
  );
}

export function EditIncidentForm({ inc }: { inc: IncidentDetail }) {
  return (
    <Form action={updateIncident} hidden={{ incident_id: inc.id, version: inc.version }} submit="Uložiť" reset={false} variant="secondary">
      {(e) => <>
        <Field label="Miesto" name="location" error={e.location}><Input name="location" maxLength={200} defaultValue={inc.location ?? ""} /></Field>
        <Field label="Závažnosť" name="severity" error={e.severity}><SeveritySelect value={inc.severity} /></Field>
        <Field label="Popis" name="description" error={e.description}><Textarea name="description" rows={3} required minLength={5} maxLength={4000} defaultValue={inc.description} /></Field>
        <Field label="Okamžité opatrenie" name="immediate_action" error={e.immediate_action}>
          <Textarea name="immediate_action" rows={2} maxLength={2000} defaultValue={inc.immediate_action ?? ""} />
        </Field>
      </>}
    </Form>
  );
}

export function CloseIncidentForm({ inc }: { inc: IncidentDetail }) {
  return (
    <Form action={closeIncident} hidden={{ incident_id: inc.id, version: inc.version }} submit="Uzavrieť záznam">
      {(e) => (
        <Field label="Prijaté opatrenie" name="measure" error={e.measure} hint="Po uzavretí sa záznam už nedá meniť">
          <Textarea name="measure" rows={3} required minLength={3} maxLength={2000} />
        </Field>
      )}
    </Form>
  );
}

// ------------------------------------------------------------ prílohy
const MAX = 25 * 1024 * 1024;
const TYPES = ["image/jpeg", "image/png", "image/webp", "image/heic", "application/pdf"];

/** Fotky z mobilu (aj priamo z fotoaparátu) alebo PDF priamo do úložiska; server každý súbor overí. */
export function QualityUpload({ target, targetId }: { target: "issue" | "incident"; targetId: string }) {
  const router = useRouter();
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function onPick(list: FileList | null) {
    const files = Array.from(list ?? []);
    if (files.length === 0) return;
    setError(null);
    const errors: string[] = [];
    let n = 0;
    for (const file of files) {
      n++;
      if (file.size > MAX || !TYPES.includes(file.type)) { errors.push(`${file.name}: iba fotka alebo PDF do 25 MB.`); continue; }
      try {
        setBusy(`Nahrávam ${n}/${files.length}…`);
        const start = await startQualityUpload(target, targetId, file.name, file.type, file.size);
        if (!start.ok) { errors.push(`${file.name}: ${start.message}`); continue; }
        const put = await fetch(start.ticket.upload_url, { method: start.ticket.method, headers: start.ticket.headers, body: file });
        if (!put.ok) { errors.push(`${file.name}: úložisko súbor neprijalo.`); continue; }
        const done = await completeQualityUpload(start.ticket.file_id);
        if (!done.ok) errors.push(`${file.name}: ${done.message ?? "súbor sa nepodarilo overiť."}`);
      } catch {
        errors.push(`${file.name}: nahrávanie zlyhalo.`);
      }
    }
    setBusy(null);
    if (input.current) input.current.value = "";
    if (errors.length) setError(errors.join(" "));
    router.refresh();
  }

  return (
    <div className="flex flex-col gap-1">
      <label className={cx("inline-flex min-h-11 cursor-pointer items-center justify-center rounded-lg bg-surface px-4 text-sm font-semibold text-slate-800 ring-1 ring-slate-300 hover:bg-slate-50",
        busy && "pointer-events-none opacity-60")}>
        {busy ?? "Pridať fotky / PDF"}
        <input ref={input} type="file" multiple className="sr-only" accept={TYPES.join(",")} disabled={!!busy}
          onChange={(e) => onPick(e.target.files)} aria-label="Pridať fotky alebo PDF" />
      </label>
      {error && <p role="alert" className="text-xs text-crit-600">{error}</p>}
    </div>
  );
}
