"use client";
import { useActionState } from "react";
import { Field, Input, Select, Textarea } from "@/components/ui";
import { SubmitButton } from "@/components/submit-button";
import { FormMessage } from "@/components/form-message";
import type { FormState } from "@/lib/api";
import type { Member, Project } from "@/lib/types";

type Props = {
  action: (s: FormState | undefined, fd: FormData) => Promise<FormState>;
  project?: Project;
  members: Member[] | null;
  canEditPrice: boolean;
  readOnly?: boolean;
  statuses: { value: string; label: string }[];
};

export function ProjectForm({ action, project, members, canEditPrice, readOnly, statuses }: Props) {
  const [state, formAction] = useActionState(action, undefined);
  const err = (k: string) => state?.errors?.[k];
  const people = (members ?? []).filter((m) => m.status === "active");
  const uniquePeople = [...new Map(people.map((m) => [m.user_id, m])).values()];
  const person = (name: "project_manager_id" | "site_manager_id" | "foreman_id", label: string) =>
    members ? (
      <Field label={label} name={name} error={err(name)}>
        <Select name={name} defaultValue={project?.[name] ?? ""} disabled={readOnly}>
          <option value="">— nevybraté —</option>
          {uniquePeople.map((m) => <option key={m.user_id} value={m.user_id}>{m.full_name || m.email}</option>)}
        </Select>
      </Field>
    ) : null;

  return (
    <form action={formAction} className="flex flex-col gap-5" noValidate>
      {project && <><input type="hidden" name="id" value={project.id} /><input type="hidden" name="version" value={project.version} /></>}
      <FormMessage state={state} />
      <fieldset disabled={readOnly} className="grid gap-4 sm:grid-cols-2">
        <Field label="Interné číslo projektu *" name="project_number" error={err("project_number")}>
          <Input name="project_number" defaultValue={project?.project_number} required maxLength={50} />
        </Field>
        <Field label="Názov stavby *" name="name" error={err("name")}>
          <Input name="name" defaultValue={project?.name} required maxLength={300} />
        </Field>
        <Field label="Objednávateľ" name="client_name" error={err("client_name")}>
          <Input name="client_name" defaultValue={project?.client_name ?? ""} />
        </Field>
        <Field label="Investor" name="investor_name" error={err("investor_name")}>
          <Input name="investor_name" defaultValue={project?.investor_name ?? ""} />
        </Field>
        <Field label="Adresa realizácie" name="site_address" error={err("site_address")}>
          <Input name="site_address" defaultValue={project?.site_address ?? ""} />
        </Field>
        <Field label="Typ stavby" name="building_type" error={err("building_type")}>
          <Input name="building_type" defaultValue={project?.building_type ?? ""} placeholder="napr. bytový dom" />
        </Field>
        <Field label="Termín začiatku" name="start_date" error={err("start_date")}>
          <Input name="start_date" type="date" defaultValue={project?.start_date ?? ""} />
        </Field>
        <Field label="Termín ukončenia" name="end_date" error={err("end_date") ?? err("_")}>
          <Input name="end_date" type="date" defaultValue={project?.end_date ?? ""} />
        </Field>
        <Field label="Stav" name="status" error={err("status")}>
          <Select name="status" defaultValue={project?.status ?? "preparation"}>
            {statuses.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
          </Select>
        </Field>
        {canEditPrice && (
          <Field label="Zmluvná cena (EUR bez DPH)" name="contract_value" error={err("contract_value")}>
            <Input name="contract_value" inputMode="decimal" defaultValue={project?.contract_value ?? ""} placeholder="0,00" />
          </Field>
        )}
        {person("project_manager_id", "Projektový manažér")}
        {person("site_manager_id", "Stavbyvedúci")}
        {person("foreman_id", "Vedúci pracovník / majster")}
        <div className="sm:col-span-2">
          <Field label="Popis" name="description" error={err("description")}>
            <Textarea name="description" defaultValue={project?.description ?? ""} maxLength={5000} />
          </Field>
        </div>
      </fieldset>
      {!readOnly && <div><SubmitButton>{project ? "Uložiť zmeny" : "Vytvoriť projekt"}</SubmitButton></div>}
    </form>
  );
}
