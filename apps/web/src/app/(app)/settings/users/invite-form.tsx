"use client";
import { useActionState } from "react";
import { inviteUser } from "./actions";
import { Alert, Field, Input, Select } from "@/components/ui";
import { SubmitButton } from "@/components/submit-button";
import { SendPanel } from "@/components/send-panel";
import type { Role } from "@/lib/types";

export function InviteForm({ roles }: { roles: Role[] }) {
  const [state, action] = useActionState(inviteUser, undefined);
  return (
    <div className="flex flex-col gap-4">
      {state?.ok && state.inviteId && (
        <div className="flex flex-col gap-3">
          <Alert tone="ok">{state.message}</Alert>
          <SendPanel key={state.inviteId} kind="invitation" subjectId={state.inviteId} token={state.acceptUrl?.split("/").pop()} openLabel="Poslať pozvánku" />
        </div>
      )}
    <form action={action} className="flex flex-col gap-3" noValidate>
      {state?.ok === false && <Alert>{state.message}</Alert>}
      <Field label="E-mail" name="email" error={state?.errors?.email}>
        <Input name="email" type="email" required placeholder="meno@firma.sk" />
      </Field>
      <Field label="Rola" name="role_id" error={state?.errors?.role_id}>
        <Select name="role_id" required defaultValue={roles.find((r) => r.code === "employee")?.id}>
          {roles.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
        </Select>
      </Field>
      <SubmitButton pendingText="Vytváram…">Pozvať</SubmitButton>
    </form>
    </div>
  );
}
