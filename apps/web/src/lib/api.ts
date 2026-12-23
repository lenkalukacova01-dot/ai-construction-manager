import "server-only";
import { createClient } from "./supabase/server";

export class ApiError extends Error {
  constructor(public status: number, message: string, public fieldErrors: { field?: string; message: string; row?: number }[] = []) {
    super(message);
  }
}

function apiBase(): string {
  const v = process.env.API_URL;
  if (!v) throw new Error("Chýba premenná prostredia API_URL.");
  return v.replace(/\/$/, "");
}

/** Volanie FastAPI v mene prihláseného používateľa (token sa posiela iba zo servera). */
type ApiInit = { method?: string; body?: unknown; query?: Record<string, string | undefined> };

/** Verejné volanie bez prihlásenia (zdieľací odkaz). Prístup overí API a databáza podľa tokenu. S telom sa pošle ako POST. */
export async function apiPublicRaw(path: string, body?: unknown): Promise<Response> {
  try {
    return await fetch(apiBase() + "/api/v1" + path, {
      cache: "no-store", ...(body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
    });
  } catch {
    return new Response("Server aplikácie je nedostupný.", { status: 503 });
  }
}

/** Surová odpoveď API (napr. export súboru). Chyby sa nevyhadzujú, rieši ich volajúci. */
export async function apiRaw(path: string, init: ApiInit = {}): Promise<Response> {
  const supabase = await createClient();
  const { data } = await supabase.auth.getSession();
  const token = data.session?.access_token;
  if (!token) throw new ApiError(401, "Prihláste sa, prosím.");

  const url = new URL(apiBase() + "/api/v1" + path);
  for (const [k, v] of Object.entries(init.query ?? {})) if (v) url.searchParams.set(k, v);
  const isForm = init.body instanceof FormData;
  try {
    return await fetch(url, {
      method: init.method ?? "GET",
      headers: { Authorization: `Bearer ${token}`, ...(init.body !== undefined && !isForm ? { "Content-Type": "application/json" } : {}) },
      body: init.body === undefined ? undefined : isForm ? (init.body as FormData) : JSON.stringify(init.body),
      cache: "no-store",
    });
  } catch {
    throw new ApiError(503, "Server aplikácie je nedostupný. Skúste to o chvíľu znova.");
  }
}

export async function api<T>(path: string, init: ApiInit = {}): Promise<T> {
  const res = await apiRaw(path, init);
  if (res.status === 204) return undefined as T;
  const json = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new ApiError(res.status, typeof json.detail === "string" ? json.detail : "Akciu sa nepodarilo vykonať.", json.errors ?? []);
  }
  return json as T;
}

/** Výsledok formulárovej akcie pre useActionState. */
export type FormState = { ok?: boolean; message?: string; errors?: Record<string, string>; rows?: { row: number; message: string }[] };

export function toFormState(e: unknown): FormState {
  if (e instanceof ApiError) {
    const errors: Record<string, string> = {};
    const rows: { row: number; message: string }[] = [];
    for (const fe of e.fieldErrors) {
      if (typeof fe.row === "number") rows.push({ row: fe.row, message: fe.message });
      else errors[fe.field || "_"] = fe.message;
    }
    return { ok: false, message: e.message, errors, ...(rows.length ? { rows } : {}) };
  }
  throw e;
}
