import { Alert } from "./ui";
import type { FormState } from "@/lib/api";

export function FormMessage({ state }: { state: FormState | undefined }) {
  if (!state?.message) return null;
  return <Alert tone={state.ok ? "ok" : "crit"}>{state.message}</Alert>;
}
