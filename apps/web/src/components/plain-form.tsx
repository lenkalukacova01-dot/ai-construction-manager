"use client";
import { startTransition, useActionState, useEffect, useRef, type FormEvent, type ReactNode } from "react";
import type { FormState } from "@/lib/api";
import { FormMessage } from "./form-message";
import { Button } from "./ui";

/** Formulár, ktorý po chybe zo servera nechá vyplnené polia (React by ich pri `action` vymazal). */
export function PlainForm<S extends FormState>({ action, hidden, submit, reset, children, result }: {
  action: (s: S | undefined, fd: FormData) => Promise<S>; hidden: Record<string, string | number>; submit: string; reset?: boolean;
  children: (e: Record<string, string>) => ReactNode; result?: (s: S) => ReactNode;
}) {
  const [state, formAction, pending] = useActionState<S | undefined, FormData>(action as (s: S | undefined, fd: FormData) => Promise<S | undefined>, undefined);
  const ref = useRef<HTMLFormElement>(null);
  useEffect(() => { if (state?.ok && reset) ref.current?.reset(); }, [state, reset]);
  function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const fd = new FormData(e.currentTarget);
    startTransition(() => formAction(fd));
  }
  return (
    <form ref={ref} onSubmit={onSubmit} className="flex flex-col gap-3">
      {Object.entries(hidden).map(([k, v]) => <input key={k} type="hidden" name={k} value={String(v)} />)}
      {children(state?.errors ?? {})}
      <FormMessage state={state?.errors?._ ? { ...state, message: state.errors._ } : state} />
      {state?.ok && result?.(state)}
      <div><Button type="submit" disabled={pending} aria-busy={pending}>{pending ? "Ukladám…" : submit}</Button></div>
    </form>
  );
}
