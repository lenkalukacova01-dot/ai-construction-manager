import type { EventKind, PanelEventResult, PanelLogo, PanelRefusal, PanelState } from "./types-panel";

/** Úložisko v tablete: posledný zoznam pracovníkov a záznamy čakajúce na odoslanie. PIN sa ukladá iba zašifrovaný kľúčom servera. */
export type Queued = {
  id: string; created_at: string; status: "event" | "photo" | "error"; error?: string; photo?: string;
  body: { id: string; employee_id: string; kind: EventKind; project_id: string; to_project_id?: string; occurred_at: string; pin_enc?: string };
};

let opened: Promise<IDBDatabase> | null = null;
function db(): Promise<IDBDatabase> {
  return (opened ??= new Promise((resolve, reject) => {
    const r = indexedDB.open("acm-panel", 1);
    r.onupgradeneeded = () => { r.result.createObjectStore("kv"); r.result.createObjectStore("queue", { keyPath: "id" }); };
    r.onsuccess = () => resolve(r.result);
    r.onerror = () => { opened = null; reject(r.error); };
  }));
}
async function tx<T>(store: "kv" | "queue", mode: IDBTransactionMode, run: (s: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  const d = await db();
  return new Promise((resolve, reject) => {
    const t = d.transaction(store, mode);
    const r = run(t.objectStore(store));
    t.oncomplete = () => resolve(r.result);
    t.onerror = t.onabort = () => reject(t.error);
  });
}
export const loadState = () => tx<PanelState | undefined>("kv", "readonly", (s) => s.get("state"));
export const saveState = (v: PanelState) => tx("kv", "readwrite", (s) => s.put(v, "state"));
export const loadLogo = () => tx<PanelLogo | undefined>("kv", "readonly", (s) => s.get("logo"));
const saveLogo = (v: PanelLogo) => tx("kv", "readwrite", (s) => s.put(v, "logo"));
export const dropState = () => tx("kv", "readwrite", (s) => { s.delete("logo"); return s.delete("state"); });
export const loadQueue = async () => (await tx<Queued[]>("queue", "readonly", (s) => s.getAll())).sort((a, b) => a.created_at.localeCompare(b.created_at));
export const putItem = (v: Queued) => tx("queue", "readwrite", (s) => s.put(v));
export const dropItem = (id: string) => tx("queue", "readwrite", (s) => s.delete(id));

export class PanelError extends Error {
  /** retry = server alebo sieť dočasne neodpovedá, záznam sa má uložiť v tablete */
  constructor(message: string, public status: number, public retry: boolean) { super(message); }
}
export async function call<T>(op: string, body: unknown, timeout = 12_000): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api/panel/${op}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), signal: AbortSignal.timeout(timeout) });
  } catch {
    throw new PanelError("Bez pripojenia.", 0, true);
  }
  if (res.status === 204) return undefined as T;
  const json = (await res.json().catch(() => null)) as Record<string, unknown> | null;
  if (res.ok && json) return json as T;
  throw new PanelError(typeof json?.detail === "string" ? json.detail : "Server neodpovedá.", res.status, res.ok || res.status >= 500 || res.status === 408 || res.status === 429);
}

export async function encryptPin(publicKey: string, eventId: string, pin: string): Promise<string | undefined> {
  if (!crypto.subtle) return undefined;
  const der = Uint8Array.from(atob(publicKey.replace(/-----[^-]+-----|\s/g, "")), (c) => c.charCodeAt(0));
  const key = await crypto.subtle.importKey("spki", der, { name: "RSA-OAEP", hash: "SHA-256" }, false, ["encrypt"]);
  const out = await crypto.subtle.encrypt({ name: "RSA-OAEP" }, key, new TextEncoder().encode(JSON.stringify({ event_id: eventId, pin })));
  return btoa(String.fromCharCode(...new Uint8Array(out)));
}

/** Logo firmy z aplikácie. Obrázok sa sťahuje iba po zmene, bez signálu ostáva posledný. */
export async function refreshLogo(): Promise<PanelLogo | undefined> {
  const old = await loadLogo().catch(() => undefined);
  const r = await call<PanelLogo>("logo", { known: old?.image ? old.version : null });
  const next = { ...r, image: r.image ?? (r.version && r.version === old?.version ? old.image : null) };
  await saveLogo(next).catch(() => undefined);
  return next;
}

/** Čo ukáže zoznam po zázname, ktorý server ešte nepotvrdil. */
export function applyLocal(s: PanelState, b: Queued["body"]): PanelState {
  return {
    ...s, employees: s.employees.map((e) => {
      if (e.id !== b.employee_id) return e;
      if (b.kind === "out") return { ...e, state: "out", since: null, project_id: null };
      if (b.kind === "transfer") return { ...e, state: "in", project_id: b.to_project_id ?? e.project_id };
      if (b.kind === "in") return { ...e, state: "in", since: b.occurred_at, project_id: b.project_id };
      return { ...e, state: b.kind === "break_start" ? "break" : "in", since: b.occurred_at };
    }),
  };
}
export const withQueue = (s: PanelState, q: Queued[]) => q.reduce((a, i) => (i.status === "event" ? applyLocal(a, i.body) : a), s);

/** Odošle čakajúce záznamy v poradí, v akom vznikli. Vráti false, ak treba skúsiť neskôr. */
export async function flush(onChange: () => void): Promise<boolean> {
  const send = async () => {
    for (const i of await loadQueue()) {
      if (i.status === "error") continue;
      try {
        let photo = i.photo;
        if (i.status === "event") {
          const r = await call<{ photo: boolean }>("events", { ...i.body, offline: true, sent_at: new Date().toISOString(), photo: i.photo ? "expected" : "missing" });
          if (!r.photo) photo = undefined;
          if (photo) await putItem({ ...i, status: "photo" });
        }
        if (photo) {
          try { await call("photos", { event_id: i.id, image: photo }, 25_000); } catch (e) { if (e instanceof PanelError && (e.retry || e.status === 401)) throw e; }
        }
        await dropItem(i.id);
      } catch (e) {
        if (!(e instanceof PanelError) || e.retry || e.status === 401) return false;
        await putItem({ ...i, status: "error", error: e.message });      // nič sa nezahodí, vedúci uvidí počet
      } finally { onChange(); }
    }
    return true;
  };
  return navigator.locks ? navigator.locks.request("acm-panel-sync", send) : send();
}
export type EventAnswer = PanelEventResult | PanelRefusal;
