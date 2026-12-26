"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { CloudOff, CloudUpload, Pencil, Plus, RefreshCw, Trash2, TriangleAlert } from "lucide-react";
import { DiaryFields } from "@/components/diary-fields";
import { OfflineShell } from "@/components/offline-shell";
import { Alert, Button, Field, Select, cx } from "@/components/ui";
import { diaryBody, type DiaryBody } from "@/lib/diary-body";
import { cacheForOffline, dropDraft, dropItem, loadDraft, loadQueue, loadSnapshot, putItem, QUEUE_EVENT, refreshSnapshot, saveDraft, syncDiary, type DiaryItem, type DiarySnapshot } from "@/lib/diary-store";
import { newId } from "@/lib/stock-client";

type State = "loading" | "ready" | "offline" | "login" | "denied";
type Form = { n: number; project: string; body?: Partial<DiaryBody> };
const day = (v: string | null) => (v ? new Date(`${v}T12:00`).toLocaleDateString("sk-SK") : "");

/** Zápis do denníka, ktorý funguje aj bez signálu: najprv sa uloží v telefóne, odošle sa po pripojení. */
export function DiaryApp() {
  const [state, setState] = useState<State>("loading");
  const [snap, setSnap] = useState<DiarySnapshot | null>(null);
  const [queue, setQueue] = useState<DiaryItem[]>([]);
  const [form, setForm] = useState<Form | null>(null);
  const [toast, setToast] = useState<{ tone: "ok" | "warn" | "crit"; text: string; href?: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const key = useRef<string | null>(null);

  const sync = useCallback(async () => {
    setBusy(true);
    try {
      const r = navigator.onLine ? await refreshSnapshot() : { state: "offline" as const };
      setState(r.state);
      if (r.state === "ready") { key.current = r.snapshot.key; setSnap(r.snapshot); }
      if (r.state === "login" || r.state === "denied") { key.current = null; setSnap(null); }
      if (r.state !== "ready" || !key.current) return;
      const { sent, auth } = await syncDiary(key.current);
      if (auth) setState("login");
      if (sent.length) setToast({ tone: "ok", text: sent.length === 1 ? "Zápis je v denníku." : `Odoslané zápisy: ${sent.length}.`, href: `/projects/${sent.at(-1)!.project_id}/diary/${sent.at(-1)!.entry_id}` });
    } finally { setBusy(false); }
  }, []);

  useEffect(() => {
    const read = () => { loadQueue().then(setQueue, () => undefined); };
    (async () => {
      let start: Form = { n: 0, project: new URLSearchParams(location.search).get("project") ?? "" };
      try {
        const s = await loadSnapshot();
        if (s) { key.current = s.key; setSnap(s); setState("offline"); }
        const d = await loadDraft();
        if (d && (!s || d.key === s.key)) start = { n: 0, project: d.project_id, body: d.body };
      } catch { setToast({ tone: "warn", text: "Prehliadač nepovolil ukladanie v telefóne. Zápis bez signálu nebude fungovať." }); }
      setForm(start);
      read();
      await sync();
      cacheForOffline().catch(() => undefined);
      navigator.storage?.persist?.().catch(() => undefined);
    })();
    const again = () => { if (!document.hidden) void sync(); };
    const off = () => setState((s) => (s === "ready" ? "offline" : s));
    window.addEventListener(QUEUE_EVENT, read);
    window.addEventListener("online", again);
    window.addEventListener("focus", again);
    window.addEventListener("offline", off);
    const t = window.setInterval(async () => { if (navigator.onLine && (await loadQueue().catch(() => [])).some((i) => i.status === "waiting")) void sync(); }, 30_000);
    return () => { window.removeEventListener(QUEUE_EVENT, read); window.removeEventListener("online", again); window.removeEventListener("focus", again); window.removeEventListener("offline", off); clearInterval(t); };
  }, [sync]);

  const next = (project: string, body?: DiaryBody) => setForm((f) => ({ n: (f?.n ?? 0) + 1, project, body }));

  async function submit(ev: React.FormEvent<HTMLFormElement>) {
    ev.preventDefault();
    const fd = new FormData(ev.currentTarget);
    const p = snap?.projects.find((x) => x.id === fd.get("project_id"));
    if (!snap || !p) return;
    try {
      await putItem({ id: newId(), key: snap.key, project_id: p.id, project: p.name, created_at: new Date().toISOString(), mode: "create", status: "waiting", body: diaryBody(fd) });
    } catch { return setToast({ tone: "crit", text: "Zápis sa nepodarilo uložiť v telefóne. Uvoľnite miesto a skúste to znova, text ostal vo formulári." }); }
    await dropDraft().catch(() => undefined);
    next(p.id);
    setToast(null);
    window.scrollTo({ top: 0 });
    await sync();
  }
  async function edit(i: DiaryItem) {
    await saveDraft({ key: i.key, project_id: i.project_id, body: i.body });
    await dropItem(i.id);
    next(i.project_id, i.body);
    setToast(null);
  }
  async function resend(i: DiaryItem, mode: DiaryItem["mode"]) { await putItem({ ...i, mode, status: "waiting", error: undefined }); await sync(); }

  const frame = { title: "Zápis do denníka", back: "/dashboard", backLabel: "Späť do aplikácie" };
  const mine = queue.filter((i) => !snap || i.key === snap.key);
  if (!snap || !form) {
    if (state === "loading") return <OfflineShell {...frame}><p role="status" className="py-16 text-center text-slate-500">Načítavam stavby…</p></OfflineShell>;
    const text = state === "login" ? "Prihláste sa znova. Neodoslané zápisy ostali uložené v telefóne." : state === "denied" ? "Na zápis do denníka nemáte oprávnenie."
      : "Bez signálu sa dá zapisovať, ak ste aplikáciu v tomto telefóne už otvorili s pripojením. Pripojte sa a skúste to znova.";
    return (
      <OfflineShell {...frame}>
        <Alert tone="warn">{text}</Alert>
        {queue.length > 0 && <p className="mt-3 text-sm text-slate-600">Neodoslané zápisy: {queue.length}</p>}
        <div className="mt-4">{state === "login" ? <a href="/login?next=/diary" className="inline-flex min-h-11 items-center rounded-lg bg-accent-600 px-4 text-sm font-semibold text-on-accent">Prihlásiť sa</a> : <Button type="button" onClick={() => location.reload()}>Skúsiť znova</Button>}</div>
      </OfflineShell>
    );
  }
  const online = state === "ready";
  const foreign = queue.length - mine.length;
  return (
    <OfflineShell {...frame} org={snap.organization} status={
      <button type="button" onClick={() => sync()} disabled={busy} className="flex min-h-11 items-center gap-2 rounded-lg px-2 text-xs text-white/75">
        {online ? <RefreshCw size={16} className={busy ? "animate-spin" : undefined} aria-hidden /> : <CloudOff size={16} aria-hidden />}{online ? (busy ? "Odosielam" : "Pripojené") : "Bez signálu"}
      </button>}>
      <div aria-live="polite">
        {state === "login" && <div className="mb-3"><Alert tone="warn">Prihlásenie vypršalo, zápisy ostávajú v telefóne. <a className="font-semibold underline" href="/login?next=/diary">Prihlásiť sa</a></Alert></div>}
        {toast && <div className="mb-3"><Alert tone={toast.tone}>{toast.text}{toast.href && <> <a className="font-semibold underline" href={toast.href}>Otvoriť záznam</a></>}</Alert></div>}
        {mine.length > 0 && (
          <ul className="mb-4 flex flex-col gap-3">
            {mine.map((i) => <Item key={i.id} item={i} online={online} edit={() => edit(i)} drop={() => dropItem(i.id)} append={() => resend(i, "append")} retry={() => resend(i, i.mode)} />)}
          </ul>
        )}
      </div>
      {foreign > 0 && <p className="mb-3 text-sm text-slate-600">V telefóne sú aj zápisy iného používateľa alebo firmy ({foreign}). Odošlú sa po jeho prihlásení.</p>}
      {snap.projects.length === 0 ? <Alert tone="info">Nemáte pridelenú žiadnu stavbu, do ktorej denníka by ste mohli zapisovať.</Alert> : (
        <form key={form.n} onSubmit={submit} onChange={(ev) => { const fd = new FormData(ev.currentTarget); void saveDraft({ key: snap.key, project_id: String(fd.get("project_id")), body: diaryBody(fd) }).catch(() => undefined); }}
          className="flex flex-col gap-3 rounded-xl border border-slate-200/70 bg-surface p-4 shadow-sm">
          <Field label="Stavba" name="project_id">
            <Select name="project_id" required defaultValue={snap.projects.some((p) => p.id === form.project) ? form.project : snap.projects.length === 1 ? snap.projects[0].id : ""}>
              <option value="">Vyberte stavbu</option>{snap.projects.map((p) => <option key={p.id} value={p.id}>{p.name} ({p.project_number})</option>)}
            </Select>
          </Field>
          <DiaryFields values={form.body} />
          <Button type="submit" className="min-h-12 text-base">{online ? "Zapísať do denníka" : "Uložiť v telefóne"}</Button>
          <p className="text-xs text-slate-500">{online ? "Rozpísaný text sa priebežne ukladá v telefóne." : "Zápis sa odošle sám, keď bude telefón znova pripojený a aplikácia otvorená."} Fotografie pridáte v zázname po odoslaní.</p>
        </form>
      )}
    </OfflineShell>
  );
}

function Item({ item: i, online, edit, drop, append, retry }: { item: DiaryItem; online: boolean; edit: () => void; drop: () => void; append: () => void; retry: () => void }) {
  const [ask, setAsk] = useState(false);
  const waiting = i.status === "waiting";
  return (
    <li className={cx("rounded-xl border bg-surface p-4 shadow-sm", waiting ? "border-slate-200/70" : "border-amber-300")}>
      <p className={cx("flex items-center gap-2 text-sm font-semibold", waiting ? "text-accent-700" : "text-warn-600")}>
        {waiting ? <CloudUpload size={18} aria-hidden /> : <TriangleAlert size={18} aria-hidden />}{waiting ? "Čaká na odoslanie" : i.error}
      </p>
      <p className="mt-1 font-semibold">{i.project}, {day(i.body.entry_date)}</p>
      <p className="line-clamp-2 whitespace-pre-line text-sm text-slate-600">{i.body.work_description}</p>
      <div className="mt-3 flex flex-wrap gap-2">
        {i.status === "taken" && <Button type="button" disabled={!online} onClick={append}><Plus size={16} aria-hidden />Pripojiť k záznamu</Button>}
        {i.status === "refused" && <Button type="button" disabled={!online} onClick={retry}>Skúsiť znova</Button>}
        <Button type="button" variant="secondary" onClick={edit}><Pencil size={16} aria-hidden />Upraviť</Button>
        {ask ? <Button type="button" variant="danger" onClick={drop}>Naozaj zahodiť</Button> : <Button type="button" variant="ghost" onClick={() => setAsk(true)}><Trash2 size={16} aria-hidden />Zahodiť</Button>}
      </div>
    </li>
  );
}
