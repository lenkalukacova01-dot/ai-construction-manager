"use client";
import { useActionState } from "react";
import { createGroup, startDirect } from "@/app/(app)/chat-actions";
import type { Colleague } from "@/lib/types-chat";
import { Card, Field, Input, Select } from "./ui";
import { SubmitButton } from "./submit-button";
import { FormMessage } from "./form-message";

export function NewChatForms({ orgId, colleagues, projects }: { orgId: string; colleagues: Colleague[]; projects: { id: string; label: string }[] }) {
  const [dState, dAction] = useActionState(startDirect, undefined);
  const [gState, gAction] = useActionState(createGroup, undefined);
  if (colleagues.length === 0) {
    return <Card title="Nová konverzácia"><p className="text-sm text-slate-500">Vo firme zatiaľ nie sú ďalší aktívni používatelia.</p></Card>;
  }
  return (
    <div className="flex flex-col gap-6">
      <Card title="Napísať kolegovi">
        <form action={dAction} className="flex flex-col gap-3">
          <input type="hidden" name="org_id" value={orgId} />
          <FormMessage state={dState} />
          <Field label="Kolega" name="user_id">
            <Select name="user_id" required defaultValue=""><option value="" disabled>Vyberte…</option>{colleagues.map((c) => <option key={c.user_id} value={c.user_id}>{c.full_name}</option>)}</Select>
          </Field>
          <SubmitButton>Otvoriť konverzáciu</SubmitButton>
        </form>
      </Card>
      <Card title="Nová skupina">
        <form action={gAction} className="flex flex-col gap-3">
          <input type="hidden" name="org_id" value={orgId} />
          <FormMessage state={gState} />
          <Field label="Názov" name="title" error={gState?.errors?.title}><Input name="title" required maxLength={120} placeholder="napr. Tím Bytový dom Nitra" /></Field>
          {projects.length > 0 && (
            <Field label="Stavba (nepovinné)" name="project_id">
              <Select name="project_id" defaultValue=""><option value="">Bez stavby</option>{projects.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}</Select>
            </Field>
          )}
          <fieldset>
            <legend className="mb-1 text-sm font-medium">Členovia</legend>
            <div className="flex max-h-48 flex-col gap-1 overflow-auto text-sm">
              {colleagues.map((c) => <label key={c.user_id} className="flex items-center gap-2"><input type="checkbox" name="user_ids" value={c.user_id} /> {c.full_name}</label>)}
            </div>
          </fieldset>
          <SubmitButton>Založiť skupinu</SubmitButton>
        </form>
      </Card>
    </div>
  );
}
