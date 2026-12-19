import "server-only";
import { createClient } from "./supabase/server";

export class ApiError extends Error {
  constructor(public status: number, message: string, public fieldErrors: { field: string; message: string }[] = []) {
    super(message);
  }
}

function apiBase(): string {
  const v = process.env.API_URL;
  if (!v) throw new Error("Chýba premenná prostredia API_URL.");
  return v.replace(/\/$/, "");
}

/** Volanie FastAPI v mene prihláseného používateľa (token sa posiela iba zo servera). */
export async function api<T>(path: string, init: { method?: string; body?: unknown; query?: Record<string, string | undefined> } = {}): Promise<T> {
  const supabase = await createClient();
  const { data } = await supabase.auth.getSession();
  const token = data.session?.access_token;
  if (!token) throw new ApiError(401, "Prihláste sa, prosím.");

  const url = new URL(apiBase() + "/api/v1" + path);
  for (const [k, v] of Object.entries(init.query ?? {})) if (v) url.searchParams.set(k, v);

  let res: Response;
  try {
    res = await fetch(url, {
      method: init.method ?? "GET",
      headers: { Authorization: `Bearer ${token}`, ...(init.body !== undefined ? { "Content-Type": "application/json" } : {}) },
      body: init.body !== undefined ? JSON.stringify(init.body) : undefined,
      cache: "no-store",
    });
  } catch {
    throw new ApiError(503, "Server aplikácie je nedostupný. Skúste to o chvíľu znova.");
  }
  if (res.status === 204) return undefined as T;
  const json = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new ApiError(res.status, typeof json.detail === "string" ? json.detail : "Akciu sa nepodarilo vykonať.", json.errors ?? []);
  }
  return json as T;
}

/** Výsledok formulárovej akcie pre useActionState. */
export type FormState = { ok?: boolean; message?: string; errors?: Record<string, string> };

export function toFormState(e: unknown): FormState {
  if (e instanceof ApiError) {
    const errors: Record<string, string> = {};
    for (const fe of e.fieldErrors) errors[fe.field || "_"] = fe.message;
    return { ok: false, message: e.message, errors };
  }
  throw e;
}
