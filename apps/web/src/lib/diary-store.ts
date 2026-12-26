import type { DiaryBody } from "./diary-body";
import { openStore } from "./idb";
import { cachePage } from "./offline-page";

/** Denník bez signálu: zoznam stavieb, rozpísaný zápis a zápisy čakajúce na odoslanie. Všetko je iba v tomto telefóne. */
export type DiaryProject = { id: string; project_number: string; name: string };
export type DiarySnapshot = { key: string; organization: string; projects: DiaryProject[] };
export type DiaryDraft = { key: string; project_id: string; body: DiaryBody };
export type DiaryItem = {
  id: string; key: string; project_id: string; project: string; created_at: string; mode: "create" | "append"; body: DiaryBody;
  /** taken = za ten deň už záznam existuje, refused = server zápis neprijal z iného dôvodu */ status: "waiting" | "taken" | "refused"; error?: string;
};
export type DiaryResult = { state: "done"; entry_id: string } | { state: "taken" | "refused"; message: string } | { state: "retry"; auth: boolean };

const tx = openStore("acm-diary");
export const loadSnapshot = () => tx<DiarySnapshot | undefined>("kv", "readonly", (s) => s.get("snapshot"));
export const dropSnapshot = () => tx("kv", "readwrite", (s) => s.delete("snapshot"));
export const loadDraft = () => tx<DiaryDraft | undefined>("kv", "readonly", (s) => s.get("draft"));
export const saveDraft = (v: DiaryDraft) => tx("kv", "readwrite", (s) => s.put(v, "draft"));
export const dropDraft = () => tx("kv", "readwrite", (s) => s.delete("draft"));
export const loadQueue = async () => (await tx<DiaryItem[]>("queue", "readonly", (s) => s.getAll())).sort((a, b) => a.created_at.localeCompare(b.created_at));

/** Zmena vo fronte; počúva na ňu upozornenie v aplikácii aj stránka zápisu. */
export const QUEUE_EVENT = "acm-diary-queue";
const changed = () => { window.dispatchEvent(new Event(QUEUE_EVENT)); };
export const putItem = async (v: DiaryItem) => { await tx("queue", "readwrite", (s) => s.put(v)); changed(); };
export const dropItem = async (id: string) => { await tx("queue", "readwrite", (s) => s.delete(id)); changed(); };

export const cacheForOffline = () => cachePage("/diary", "acm-diary-v1");

/** Obnoví zoznam stavieb. Bez platného prístupu v telefóne neostane, neodoslané zápisy áno. */
export async function refreshSnapshot(): Promise<{ state: "ready"; snapshot: DiarySnapshot } | { state: "offline" | "login" | "denied" }> {
  let res: Response;
  try { res = await fetch("/api/diary/projects", { cache: "no-store", signal: AbortSignal.timeout(20_000) }); } catch { return { state: "offline" }; }
  if (res.status === 401 || res.status === 403) { await dropSnapshot(); return { state: res.status === 401 ? "login" : "denied" }; }
  if (!res.ok) return { state: "offline" };
  const snapshot = (await res.json()) as DiarySnapshot;
  await tx("kv", "readwrite", (s) => s.put(snapshot, "snapshot"));
  return { state: "ready", snapshot };
}

/** Číslo zápisu vytvoril telefón, preto sa pri opakovanom odoslaní nič nezdvojí. */
export async function sendDiary(i: DiaryItem): Promise<DiaryResult> {
  let res: Response;
  try {
    res = await fetch("/api/diary/sync", {
      method: "POST", headers: { "Content-Type": "application/json" }, signal: AbortSignal.timeout(20_000),
      body: JSON.stringify({ key: i.key, id: i.id, project_id: i.project_id, mode: i.mode, body: i.body }),
    });
  } catch {
    return { state: "retry", auth: false };
  }
  const json = (await res.json().catch(() => null)) as { entry_id?: string; detail?: string } | null;
  if (res.ok && json?.entry_id) return { state: "done", entry_id: json.entry_id };
  if (res.ok || res.status >= 500 || [401, 408, 429].includes(res.status)) return { state: "retry", auth: res.status === 401 };
  if (res.status === 409 && i.mode === "create") return { state: "taken", message: "Za tento deň už záznam v denníku je." };
  return { state: "refused", message: json?.detail ?? "Server zápis neprijal." };
}

export type SyncResult = { sent: { entry_id: string; project_id: string }[]; auth: boolean };
let running: Promise<SyncResult> | null = null;
/** Odošle čakajúce zápisy daného používateľa v poradí, v akom vznikli. Zámok bráni súbehu viacerých okien. */
export function syncDiary(key: string): Promise<SyncResult> {
  const work = async (): Promise<SyncResult> => {
    const out: SyncResult = { sent: [], auth: false };
    for (const i of await loadQueue()) {
      if (i.key !== key || i.status !== "waiting") continue;
      const r = await sendDiary(i);
      if (r.state === "retry") { out.auth = r.auth; break; }
      if (r.state === "done") { out.sent.push({ entry_id: r.entry_id, project_id: i.project_id }); await dropItem(i.id); }
      else await putItem({ ...i, status: r.state, error: r.message });
    }
    return out;
  };
  return (running ??= (navigator.locks ? navigator.locks.request("acm-diary-sync", work) : work()).finally(() => { running = null; }) as Promise<SyncResult>);
}
