"use client";
import { useActionState, useEffect, useRef } from "react";
import { createTask } from "@/app/(app)/diary-actions";
import { PRIORITIES, PRIORITY_LABEL } from "@/lib/types-diary";
import { Field, Input, Select, Textarea } from "./ui";
import { SubmitButton } from "./submit-button";
import { FormMessage } from "./form-message";

export function TaskForm({ projectId, people }: { projectId: string; people: { user_id: string; full_name: string }[] }) {
  const [state, action] = useActionState(createTask, undefined);
  const ref = useRef<HTMLFormElement>(null);
  useEffect(() => { if (state?.ok) ref.current?.reset(); }, [state]);
  const e = state?.errors ?? {};
  return (
    <form ref={ref} action={action} className="flex flex-col gap-3">
      <input type="hidden" name="project_id" value={projectId} />
      <FormMessage state={state} />
      <Field label="Úloha" name="title" error={e.title}><Input name="title" required minLength={3} maxLength={200} placeholder="napr. Osadiť zárubne 1. NP" /></Field>
      <Field label="Riešiteľ" name="assignee_id" error={e.assignee_id} hint={people.length ? undefined : "Na stavbu zatiaľ nie je nikto pridelený."}>
        <Select name="assignee_id" defaultValue="">
          <option value="">— nepridelená —</option>
          {people.map((p) => <option key={p.user_id} value={p.user_id}>{p.full_name}</option>)}
        </Select>
      </Field>
      <div className="grid grid-cols-2 gap-3">
        <Field label="Termín" name="due_date" error={e.due_date}><Input name="due_date" type="date" /></Field>
        <Field label="Priorita" name="priority" error={e.priority}>
          <Select name="priority" defaultValue="normal">{PRIORITIES.map((p) => <option key={p} value={p}>{PRIORITY_LABEL[p]}</option>)}</Select>
        </Field>
      </div>
      <Field label="Popis" name="description" error={e.description}><Textarea name="description" maxLength={5000} /></Field>
      <SubmitButton>Zadať úlohu</SubmitButton>
    </form>
  );
}
