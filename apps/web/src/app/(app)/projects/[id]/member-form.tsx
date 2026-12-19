"use client";
import { useActionState } from "react";
import { addProjectMember } from "../actions";
import { Field, Select } from "@/components/ui";
import { SubmitButton } from "@/components/submit-button";
import { FormMessage } from "@/components/form-message";

const ROLES = [
  ["member", "Člen tímu"], ["project_manager", "Projektový manažér"], ["site_manager", "Stavbyvedúci"],
  ["foreman", "Majster"], ["worker", "Pracovník"], ["subcontractor", "Subdodávateľ"],
] as const;

export function MemberForm({ projectId, candidates }: { projectId: string; candidates: { user_id: string; label: string }[] }) {
  const [state, action] = useActionState(addProjectMember, undefined);
  if (candidates.length === 0) return <p className="text-sm text-slate-500">Všetci aktívni používatelia sú už priradení.</p>;
  return (
    <form action={action} className="flex flex-col gap-3">
      <input type="hidden" name="project_id" value={projectId} />
      <FormMessage state={state} />
      <Field label="Používateľ" name="user_id" error={state?.errors?.user_id}>
        <Select name="user_id" required>{candidates.map((c) => <option key={c.user_id} value={c.user_id}>{c.label}</option>)}</Select>
      </Field>
      <Field label="Úloha na stavbe" name="project_role">
        <Select name="project_role">{ROLES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</Select>
      </Field>
      <SubmitButton variant="secondary">Priradiť k stavbe</SubmitButton>
    </form>
  );
}
