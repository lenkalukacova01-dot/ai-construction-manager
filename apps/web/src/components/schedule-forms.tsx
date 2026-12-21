"use client";
import { useActionState, useEffect, useRef, useState } from "react";
import { createActivity, createDependency, createPhase, updateActivity } from "@/app/(app)/schedule-actions";
import { ACTIVITY_STATUSES, ACTIVITY_STATUS_LABEL, type Activity, type Phase } from "@/lib/types-schedule";
import { Field, Input, Select } from "./ui";
import { SubmitButton } from "./submit-button";
import { FormMessage } from "./form-message";
import type { FormState } from "@/lib/api";

function useResetOnOk(state: FormState | undefined) {
  const ref = useRef<HTMLFormElement>(null);
  useEffect(() => { if (state?.ok) ref.current?.reset(); }, [state]);
  return ref;
}

export function ActivityForm({ projectId, phases, people }: { projectId: string; phases: Phase[]; people: { user_id: string; full_name: string }[] }) {
  const [state, action] = useActionState(createActivity, undefined);
  const ref = useResetOnOk(state);
  const [milestone, setMilestone] = useState(false);
  const e = state?.errors ?? {};
  return (
    <form ref={ref} action={action} className="flex flex-col gap-3" onReset={() => setMilestone(false)}>
      <input type="hidden" name="project_id" value={projectId} />
      <FormMessage state={state} />
      <div className="grid grid-cols-[6rem_1fr] gap-3">
        <Field label="Kód" name="code" error={e.code}><Input name="code" maxLength={40} placeholder="01.2" /></Field>
        <Field label="Činnosť" name="name" error={e.name}><Input name="name" required minLength={2} maxLength={200} placeholder="napr. Betonáž základov" /></Field>
      </div>
      {phases.length > 0 && (
        <Field label="Etapa" name="phase_id" error={e.phase_id}>
          <Select name="phase_id" defaultValue=""><option value="">— bez etapy —</option>{phases.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</Select>
        </Field>
      )}
      <label className="flex items-center gap-2 text-sm text-slate-700">
        <input type="checkbox" name="is_milestone" checked={milestone} onChange={(ev) => setMilestone(ev.target.checked)} /> Míľnik (jeden deň, napr. odovzdanie)
      </label>
      <div className="grid grid-cols-2 gap-3">
        <Field label={milestone ? "Dátum" : "Začiatok"} name="start_date" error={e.start_date}><Input name="start_date" type="date" required /></Field>
        {!milestone && <Field label="Koniec" name="end_date" error={e.end_date}><Input name="end_date" type="date" required /></Field>}
      </div>
      <Field label="Zodpovedná osoba" name="responsible_id" error={e.responsible_id}>
        <Select name="responsible_id" defaultValue=""><option value="">— nikto —</option>{people.map((p) => <option key={p.user_id} value={p.user_id}>{p.full_name}</option>)}</Select>
      </Field>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Partia / tím" name="team" error={e.team}><Input name="team" maxLength={200} /></Field>
        <Field label="Plánované hodiny" name="planned_hours" error={e.planned_hours}><Input name="planned_hours" inputMode="decimal" /></Field>
      </div>
      <Field label="Položka rozpočtu (kód)" name="budget_code" error={e.budget_code}><Input name="budget_code" maxLength={40} /></Field>
      <SubmitButton>Pridať činnosť</SubmitButton>
    </form>
  );
}

export function DependencyForm({ projectId, activities }: { projectId: string; activities: Activity[] }) {
  const [state, action] = useActionState(createDependency, undefined);
  const ref = useResetOnOk(state);
  const opts = activities.map((a) => <option key={a.id} value={a.id}>{a.code ? `${a.code} ` : ""}{a.name}</option>);
  return (
    <form ref={ref} action={action} className="flex flex-col gap-3">
      <input type="hidden" name="project_id" value={projectId} />
      <FormMessage state={state} />
      <Field label="Najprv sa dokončí" name="predecessor_id"><Select name="predecessor_id" required defaultValue=""><option value="" disabled>— vyberte —</option>{opts}</Select></Field>
      <Field label="Potom môže začať" name="successor_id"><Select name="successor_id" required defaultValue=""><option value="" disabled>— vyberte —</option>{opts}</Select></Field>
      <Field label="Odstup v dňoch" name="lag_days" hint="Napr. 7 dní na vyzretie betónu. Záporné číslo = prekrytie.">
        <Input name="lag_days" type="number" min={-365} max={365} defaultValue={0} />
      </Field>
      <SubmitButton>Pridať nadväznosť</SubmitButton>
    </form>
  );
}

export function PhaseForm({ projectId }: { projectId: string }) {
  const [state, action] = useActionState(createPhase, undefined);
  const ref = useResetOnOk(state);
  return (
    <form ref={ref} action={action} className="flex flex-col gap-2">
      <input type="hidden" name="project_id" value={projectId} />
      <FormMessage state={state} />
      <div className="flex gap-2">
        <Input name="name" required minLength={2} maxLength={200} placeholder="napr. Hrubá stavba" aria-label="Názov etapy" />
        <SubmitButton variant="secondary">Pridať</SubmitButton>
      </div>
    </form>
  );
}

/** Riadková úprava: zodpovedná osoba mení plnenie a stav, vedenie aj termíny. */
export function ActivityEditor({ projectId, a, manage }: { projectId: string; a: Activity; manage: boolean }) {
  const [state, action] = useActionState(updateActivity, undefined);
  const statuses = ACTIVITY_STATUSES.filter((s) => manage || s !== "approved" || a.status === "approved");
  return (
    <form action={action} className="flex flex-wrap items-end gap-2">
      <input type="hidden" name="project_id" value={projectId} />
      <input type="hidden" name="activity_id" value={a.id} />
      <input type="hidden" name="version" value={a.version} />
      {manage && (
        <>
          <label className="text-xs text-slate-500">Začiatok<Input name="start_date" type="date" defaultValue={a.start_date} className="mt-0.5 w-36" /></label>
          {!a.is_milestone && <label className="text-xs text-slate-500">Koniec<Input name="end_date" type="date" defaultValue={a.end_date} className="mt-0.5 w-36" /></label>}
        </>
      )}
      <label className="text-xs text-slate-500">Plnenie %<Input name="progress_pct" inputMode="decimal" defaultValue={Number(a.progress_pct)} className="mt-0.5 w-20" /></label>
      <label className="text-xs text-slate-500">Stav
        <Select name="status" defaultValue={a.status} className="mt-0.5 w-44">{statuses.map((s) => <option key={s} value={s}>{ACTIVITY_STATUS_LABEL[s]}</option>)}</Select>
      </label>
      <SubmitButton variant="secondary" pendingText="Ukladám…">Uložiť</SubmitButton>
      {state && <div className="basis-full"><FormMessage state={state} /></div>}
    </form>
  );
}
