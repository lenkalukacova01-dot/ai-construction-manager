"use client";
import { useActionState } from "react";
import type { FormState } from "@/lib/api";
import { SubmitButton } from "./submit-button";
import { FormMessage } from "./form-message";
import type { Button } from "./ui";
import type { ComponentProps } from "react";

/** Jednotlačidlový formulár so skrytými poliami (schválenie, storno, zmazanie). */
export function ActionButton({ action, fields, children, confirm, variant = "secondary", pendingText, className }: {
  action: (s: FormState | undefined, fd: FormData) => Promise<FormState>;
  fields: Record<string, string | number>;
  children: React.ReactNode;
  confirm?: string;
  variant?: ComponentProps<typeof Button>["variant"];
  pendingText?: string;
  className?: string;
}) {
  const [state, formAction] = useActionState(action, undefined);
  return (
    <form action={formAction} className={className}
      onSubmit={(e) => { if (confirm && !window.confirm(confirm)) e.preventDefault(); }}>
      {Object.entries(fields).map(([k, v]) => <input key={k} type="hidden" name={k} value={String(v)} />)}
      <SubmitButton variant={variant} pendingText={pendingText ?? "Pracujem…"}>{children}</SubmitButton>
      {state && !state.ok && <div className="mt-2"><FormMessage state={state} /></div>}
    </form>
  );
}
