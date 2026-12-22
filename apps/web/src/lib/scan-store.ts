import { round4 } from "./stock-client";
import type { Catalog, Operation } from "./types-stock";

/** Úložisko v telefóne (IndexedDB): katalóg a zápisy čakajúce na odoslanie. */
/** `skew` = o koľko ms sa hodiny servera líšia od telefónu; časy zápisov sa podľa neho opravia. */
export type Snapshot = { skew: number; key: string; organization: string; manage: boolean; catalog: Catalog };
export type CountBody = { id: string; material_id: string; location_id?: string; mode: "set" | "add"; quantity: string; counted_at?: string; note?: string };
export type QueueItem = {
  id: string; key: string; label: string; created_at: string; error?: string; status: "waiting" | "conflict" | "photo"; photo?: Blob; photo_name?: string;
} & ({ type: "operation"; body: Operation } | { type: "count"; inventory_id: string; body: CountBody });

let opened: Promise<IDBDatabase> | null = null;
function db(): Promise<IDBDatabase> {
  return (opened ??= new Promise((resolve, reject) => {
    const r = indexedDB.open("acm-scan", 1);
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
    t.oncomplete = () => resolve(r.result);        // zápis je istý až po dokončení transakcie
    t.onerror = t.onabort = () => reject(t.error);
  });
}
export const loadSnapshot = () => tx<Snapshot | undefined>("kv", "readonly", (s) => s.get("snapshot"));
export const saveSnapshot = (v: Snapshot) => tx("kv", "readwrite", (s) => s.put(v, "snapshot"));
export const dropSnapshot = () => tx("kv", "readwrite", (s) => s.delete("snapshot"));
export const loadQueue = async () => (await tx<QueueItem[]>("queue", "readonly", (s) => s.getAll())).sort((a, b) => a.created_at.localeCompare(b.created_at));
export const putItem = (v: QueueItem) => tx("queue", "readwrite", (s) => s.put(v));
export const dropItem = (id: string) => tx("queue", "readwrite", (s) => s.delete(id));

/** Očakávaný stav po zápise, ktorý server ešte nepotvrdil. */
export function applyOperation(c: Catalog, op: Operation): Catalog {
  const places = c.places.map((p) => ({ ...p }));
  const add = (warehouse_id: string, location_id: string | null, n: number) => {
    const p = places.find((x) => x.material_id === op.material_id && x.warehouse_id === warehouse_id && x.location_id === location_id);
    if (p) p.quantity = String(round4(Number(p.quantity) + n));
    else places.push({ material_id: op.material_id, warehouse_id, location_id, quantity: String(n) });
  };
  const q = Number(op.quantity);
  if (["receive", "return", "lend_return"].includes(op.kind)) add(op.warehouse_id, op.location_id ?? null, q);
  else add(op.warehouse_id, op.location_id ?? null, -q);
  if (op.kind === "transfer") add(op.to_warehouse_id ?? op.warehouse_id, op.to_location_id ?? null, q);
  return { ...c, places: places.filter((p) => Number(p.quantity) !== 0) };
}
export const withQueue = (s: Snapshot, queue: QueueItem[]) =>
  queue.reduce((c, i) => (i.key === s.key && i.type === "operation" && i.status === "waiting" ? applyOperation(c, i.body) : c), s.catalog);

export type SendResult = { state: "done"; result: Record<string, unknown> } | { state: "conflict"; message: string } | { state: "retry"; message: string; auth?: boolean };

export async function postJson(url: string, body: unknown, timeout = 20_000): Promise<Response> {
  return fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), signal: AbortSignal.timeout(timeout) });
}
/** 2xx = hotovo, 401/408/429/5xx/bez siete = skúsiť neskôr, ostatné = rozhodne používateľ. */
export async function sendItem(i: QueueItem): Promise<SendResult> {
  let res: Response;
  try {
    res = await postJson("/api/stock/sync", { key: i.key, type: i.type, inventory_id: i.type === "count" ? i.inventory_id : undefined, body: i.body });
  } catch {
    return { state: "retry", message: "Bez pripojenia." };
  }
  const json = (await res.json().catch(() => null)) as Record<string, unknown> | null;
  if (res.ok && json) return { state: "done", result: json };
  const message = typeof json?.detail === "string" ? json.detail : "Server zápis neprijal.";
  if (res.ok || res.status >= 500 || [401, 408, 429].includes(res.status)) return { state: "retry", message, auth: res.status === 401 };
  return { state: "conflict", message };
}
/** Fotografia sa posiela až po zápise, aby zlyhanie prílohy nikdy nezdržalo skladový pohyb. */
export async function sendPhoto(i: QueueItem): Promise<SendResult["state"]> {
  const verdict = (r: Response): SendResult["state"] => (r.ok ? "done" : r.status >= 500 || [401, 408, 409, 429].includes(r.status) ? "retry" : "conflict");
  if (!i.photo) return "done";
  try {
    const r = await postJson("/api/stock/upload", { key: i.key, step: "start", material_id: i.body.material_id, request_id: i.id, file_name: i.photo_name ?? "foto.jpg", mime_type: i.photo.type, size_bytes: i.photo.size });
    if (!r.ok) return verdict(r);
    const t = (await r.json()) as { file_id: string; upload_url: string; method: string; headers: Record<string, string> };
    if (!(await fetch(t.upload_url, { method: t.method, headers: t.headers, body: i.photo })).ok) return "retry";
    return verdict(await postJson("/api/stock/upload", { key: i.key, step: "complete", file_id: t.file_id }));
  } catch {
    return "retry";
  }
}

/** Uloží stránku skenovania aj s jej skriptami, aby sa otvorila bez signálu. */
export async function cacheForOffline(): Promise<void> {
  if (!("serviceWorker" in navigator) || !("caches" in window)) return;
  await navigator.serviceWorker.register("/sw.js", { scope: "/" });
  const res = await fetch("/scan", { cache: "no-store" });
  if (!res.ok || res.redirected) return;
  const cache = await caches.open("acm-scan-v1");
  const html = await res.clone().text();
  const wanted = new Set([...html.matchAll(/\/_next\/static\/[^"'\\\s)<>]+/g)].map((m) => m[0]));
  for (const e of performance.getEntriesByType("resource")) { const u = new URL(e.name); if (u.origin === location.origin && u.pathname.startsWith("/_next/static/")) wanted.add(u.pathname + u.search); }
  await Promise.all([...wanted].map(async (u) => { if (!(await cache.match(u))) await cache.add(u).catch(() => undefined); }));
  await cache.put("/scan", res);
  for (const k of await cache.keys()) { const u = new URL(k.url); if (u.pathname !== "/scan" && !wanted.has(u.pathname + u.search)) await cache.delete(k); }
}
