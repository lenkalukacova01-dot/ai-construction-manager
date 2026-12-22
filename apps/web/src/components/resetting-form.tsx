"use client";
import { useActionState, useEffect, useRef, type ReactNode } from "react";
import type { FormState } from "@/lib/api";
import { FormMessage } from "./form-message";
import { SubmitButton } from "./submit-button";

export type FormAction = (s: FormState | undefined, fd: FormData) => Promise<FormState>;

/** Formulár, ktorý sa po úspešnom uložení vyprázdni (keep = ponechá hodnoty, napr. pri úprave). */
export function ResettingForm({ action, hidden, submit, children, variant, keep }: {
  action: FormAction; hidden?: Record<string, string | number>; submit: string; children: (e: Record<string, string>) => ReactNode;
  variant?: "primary" | "secondary" | "danger"; keep?: boolean;
}) {
  const [state, formAction] = useActionState(action, undefined);
  const ref = useRef<HTMLFormElement>(null);
  useEffect(() => { if (state?.ok && !keep) ref.current?.reset(); }, [state, keep]);
  return (
    <form ref={ref} action={formAction} className="flex flex-col gap-3">
      {Object.entries(hidden ?? {}).map(([k, v]) => <input key={k} type="hidden" name={k} value={String(v)} />)}
      <FormMessage state={state} />
      {children(state?.errors ?? {})}
      <SubmitButton variant={variant}>{submit}</SubmitButton>
    </form>
  );
}
