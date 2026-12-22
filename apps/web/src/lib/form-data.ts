import "server-only";
import { revalidatePath } from "next/cache";
import { toFormState, type FormState } from "./api";

export const UUID = /^[0-9a-f-]{36}$/;
export function id(fd: FormData, key: string): string {
  const v = String(fd.get(key) ?? "");
  if (!UUID.test(v)) throw new Error("Neplatný identifikátor.");
  return v;
}
/** Slovenský zápis čísla -> reťazec pre API (nikdy float). */
export function num(fd: FormData, key: string): string | null {
  const raw = String(fd.get(key) ?? "").replace(/[\s\u00a0%]/g, "").replace(",", ".");
  return raw === "" ? null : raw;
}
export function text(fd: FormData, key: string): string | null {
  const v = String(fd.get(key) ?? "").trim();
  return v === "" ? null : v;
}
export const bool = (fd: FormData, key: string) => fd.get(key) === "on" || fd.get(key) === "true";

export async function run(call: () => Promise<unknown>, message: string | (() => string)): Promise<FormState> {
  try {
    await call();
  } catch (e) {
    return toFormState(e);
  }
  revalidatePath("/", "layout");
  return { ok: true, message: typeof message === "string" ? message : message() };
}

/** Hodnota <input type="datetime-local"> (slovenský čas) -> ISO čas s posunom pásma. */
export function localDateTime(fd: FormData, key: string): string | null {
  const v = text(fd, key);
  if (!v || !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}/.test(v)) return null;
  const offset = (d: Date) => new Intl.DateTimeFormat("en-US", { timeZone: "Europe/Bratislava", timeZoneName: "longOffset" }).formatToParts(d)
    .find((p) => p.type === "timeZoneName")?.value.replace("GMT", "") || "+00:00";
  // Posun sa overí na výslednom čase, aby sedel aj v deň zmeny času.
  const first = offset(new Date(v + "Z"));
  return v.slice(0, 16) + ":00" + offset(new Date(v.slice(0, 16) + ":00" + first));
}
