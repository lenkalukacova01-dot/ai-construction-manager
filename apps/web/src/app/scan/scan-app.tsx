"use client";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ArrowLeft, ArrowLeftRight, ClipboardCheck, CloudOff, Minus, Plus, RefreshCw, Search, X } from "lucide-react";
import { MaterialPicker, OperationForm } from "@/components/stock/operation-form";
import { Scanner } from "@/components/stock/scanner";
import { Alert, Button, Field, Input, Select, cx } from "@/components/ui";
import { allowedKinds, newId, parseQty, qrToken, qty, round4, stockAt } from "@/lib/stock-client";
import { applyOperation, cacheForOffline, dropItem, dropSnapshot, loadQueue, loadSnapshot, postJson, putItem, saveSnapshot, sendItem, sendPhoto, withQueue, type QueueItem, type Snapshot } from "@/lib/scan-store";
import type { Catalog, CatalogMaterial, Operation, OperationKind, OperationResult } from "@/lib/types-stock";

type Mode = "count" | "add" | "sub" | "move";
const MODES: { id: Mode; label: string; icon: typeof Plus; kinds: OperationKind[]; cls: string }[] = [
  { id: "count", label: "SČÍTAŤ", icon: ClipboardCheck, kinds: [], cls: "bg-navy-800" },
  { id: "add", label: "PRIDAŤ", icon: Plus, kinds: ["receive", "return", "lend_return"], cls: "bg-ok-solid" },
  { id: "sub", label: "ODČÍTAŤ", icon: Minus, kinds: ["issue", "writeoff", "complaint", "lend"], cls: "bg-crit-solid" },
  { id: "move", label: "PRESUNÚŤ", icon: ArrowLeftRight, kinds: ["transfer"], cls: "bg-orange-700" },
];
const MAX_AGE = 7 * 86_400_000;
const time = (v: string) => new Date(v).toLocaleString("sk-SK", { day: "numeric", month: "numeric", hour: "2-digit", minute: "2-digit" });

export function ScanApp() {
  const [snap, setSnap] = useState<Snapshot | null>(null);
  const [queue, setQueue] = useState<QueueItem[]>([]);
  const [state, setState] = useState<"loading" | "ready" | "offline" | "login" | "denied" | "expired">("loading");
  const [busy, setBusy] = useState(false);
  const [mode, setMode] = useState<Mode | null>(null);
  const [item, setItem] = useState<CatalogMaterial | null>(null);
  const [locId, setLocId] = useState<string | null>(null);
  const [invId, setInvId] = useState<string>("");
  const [search, setSearch] = useState(false);
  const [toast, setToast] = useState<{ tone: "ok" | "warn" | "crit" | "info"; text: string } | null>(null);
  const snapRef = useRef<Snapshot | null>(null);
  const running = useRef<Promise<void> | null>(null);
  const store = useCallback((s: Snapshot | null) => { snapRef.current = s; setSnap(s); }, []);

  const refreshCatalog = useCallback(async () => {
    let res: Response;
    try { res = await fetch("/api/stock/catalog", { cache: "no-store", signal: AbortSignal.timeout(20_000) }); } catch { setState((s) => (s === "loading" && !snapRef.current ? "expired" : "offline")); return; }
    if (res.status === 401 || res.status === 403) {
      // Bez platného prístupu v telefóne neostávajú údaje skladu; neodoslané zápisy áno.
      await dropSnapshot(); store(null); setState(res.status === 401 ? "login" : "denied"); return;
    }
    if (!res.ok) { setState(snapRef.current ? "offline" : "expired"); return; }
    const s = (await res.json()) as Snapshot;
    s.skew = new Date(s.catalog.generated_at).getTime() - Date.now();
    await saveSnapshot(s); store(s); setState("ready");
  }, [store]);

  /** Odošle čakajúce zápisy jeden po druhom v poradí, v akom vznikli. Zámok bráni súbehu viacerých okien. */
  const sync = useCallback((): Promise<void> => {
    if (running.current) return running.current;
    const work = async () => {
      setBusy(true);
      let sent = 0, refused = 0;
      try {
        for (const i of await loadQueue()) {
          if (i.status === "conflict" || (snapRef.current && i.key !== snapRef.current.key)) continue;
          if (i.status === "waiting") {
            const r = await sendItem(i);
            if (r.state === "retry") { if (r.auth) setState("login"); break; }
            if (r.state === "conflict") { refused++; await putItem({ ...i, status: "conflict", error: r.message }); continue; }
            sent++;
            const s = snapRef.current;
            if (s && i.type === "operation" && r.result.status === "done") { const next = { ...s, catalog: applyOperation(s.catalog, i.body) }; await saveSnapshot(next); store(next); }
            if (i.photo) await putItem({ ...i, status: "photo" }); else await dropItem(i.id);
            setQueue(await loadQueue());
          }
          if (i.photo) {
            const p = await sendPhoto(i);
            if (p === "done") await dropItem(i.id);
            else if (p === "conflict") await putItem({ ...i, status: "conflict", error: "Pohyb je zapísaný, ale priloženú fotografiu server neprijal." });
          }
        }
        const left = await loadQueue();
        setQueue(left);
        if (sent) setToast({ tone: "ok", text: `Odoslané čakajúce zápisy: ${sent}.` }); else if (refused) setToast(null);
        if (navigator.onLine) await refreshCatalog();
      } finally { setBusy(false); }
    };
    running.current = (navigator.locks ? navigator.locks.request("acm-stock-sync", work) : work()).finally(() => { running.current = null; }) as Promise<void>;
    return running.current;
  }, [refreshCatalog, store]);

  useEffect(() => {
    (async () => {
      try {
        const s = await loadSnapshot();
        const fresh = s && Date.now() - new Date(s.catalog.generated_at).getTime() < MAX_AGE;
        if (s && fresh) { store(s); setState("offline"); }
        setQueue(await loadQueue());
        const inv = new URLSearchParams(location.search).get("inv");
        if (inv) { setMode("count"); setInvId(inv); }
      } catch { setToast({ tone: "warn", text: "Prehliadač nepovolil ukladanie v telefóne. Skenovanie bez signálu nebude fungovať." }); }
      await sync();
      if (!navigator.onLine && !snapRef.current) setState("expired");
      cacheForOffline().catch(() => undefined);
      navigator.storage?.persist?.().catch(() => undefined);
    })();
    const again = () => { if (!document.hidden) sync(); };
    window.addEventListener("online", again);
    window.addEventListener("focus", again);
    const off = () => setState((s) => (s === "ready" ? "offline" : s));
    window.addEventListener("offline", off);
    const t = window.setInterval(async () => { if (navigator.onLine && (await loadQueue().catch(() => [])).some((i) => i.status !== "conflict")) sync(); }, 30_000);
    return () => { window.removeEventListener("online", again); window.removeEventListener("focus", again); window.removeEventListener("offline", off); clearInterval(t); };
  }, [store, sync]);

  const catalog = useMemo(() => (snap ? withQueue(snap, queue) : null), [snap, queue]);
  const mine = queue.filter((i) => !snap || i.key === snap.key);
  const foreign = queue.length - mine.length;
  const waiting = mine.filter((i) => i.status !== "conflict"), conflicts = mine.filter((i) => i.status === "conflict");
  const loc = catalog?.locations.find((l) => l.id === locId) ?? null;
  const inv = catalog?.inventories.find((i) => i.id === invId) ?? null;

  async function onCode(text: string) {
    const token = qrToken(text);
    if (!token) return setToast({ tone: "warn", text: "Toto nie je QR kód skladu." });
    const find = (c?: Catalog) => ({ m: c?.materials.find((x) => x.token === token), l: c?.locations.find((x) => x.token === token) });
    let hit = find(snapRef.current?.catalog);
    if (!hit.m && !hit.l && navigator.onLine) { await refreshCatalog(); hit = find(snapRef.current?.catalog); }
    if (hit.l) {
      navigator.vibrate?.(60); setLocId(hit.l.id);
      return setToast({ tone: "info", text: `Pozícia ${hit.l.code}. Ďalšie položky sa zapíšu na ňu.` });
    }
    if (!hit.m) return setToast({ tone: "warn", text: "Neznámy QR kód: položka je vyradená alebo patrí inej firme." });
    navigator.vibrate?.(60); setToast(null); setSearch(false); setItem(hit.m);
  }

  /** Zápis sa najprv uloží v telefóne, až potom sa odosiela. Výpadok signálu ho nestratí ani nezdvojí. */
  async function enqueue(i: QueueItem): Promise<OperationResult> {
    try { await putItem(i); } catch { return { ok: false, message: "Zápis sa nepodarilo uložiť v telefóne. Uvoľnite miesto a skúste to znova." }; }
    if (navigator.onLine) {
      if (running.current) await running.current;
      const r = await sendItem(i);
      if (r.state === "conflict") { await dropItem(i.id); setQueue(await loadQueue()); return { ok: false, message: r.message }; }
      if (r.state === "done") {
        const s = snapRef.current;
        if (s && i.type === "operation" && r.result.status === "done") store({ ...s, catalog: applyOperation(s.catalog, i.body) });
        if (i.photo) await putItem({ ...i, status: "photo" }); else await dropItem(i.id);
        setQueue(await loadQueue()); void sync();
        if (r.result.superseded) return { ok: true, tone: "warn", message: "Zapísané, ale niekto položku medzitým spočítal neskôr. Platí novší počet." };
        return r.result.status === "pending" ? { ok: true, tone: "warn", message: `${i.label}: odoslané na schválenie. ${String(r.result.approval_reason ?? "")}` } : { ok: true, message: `${i.label}: zapísané${r.result.doc_no ? `, doklad ${String(r.result.doc_no)}` : ""}.` };
      }
      if (r.auth) setState("login");
    }
    setQueue(await loadQueue());
    return { ok: true, tone: "warn", message: `${i.label}: uložené v telefóne, odošle sa po obnovení pripojenia.` };
  }
  const base = (label: string) => ({ key: snapRef.current!.key, label, created_at: new Date().toISOString(), status: "waiting" as const });
  const serverTime = (v?: string) => (v ? new Date(new Date(v).getTime() + (snapRef.current?.skew ?? 0)).toISOString() : undefined);
  const submit = (op: Operation, photo: File | null, label: string) =>
    enqueue({ ...base(label), type: "operation", id: op.id, body: { ...op, occurred_at: serverTime(op.occurred_at), source: navigator.onLine ? "scan" : "offline" }, ...(photo ? { photo, photo_name: photo.name } : {}) });
  const finish = (r: OperationResult) => { setToast({ tone: r.tone ?? "ok", text: r.message }); setItem(null); };

  if (state === "loading" && !snap) return <Shell><p role="status" className="py-16 text-center text-slate-500">Načítavam sklad…</p></Shell>;
  if (!snap || !catalog) {
    const text = state === "login" ? "Prihláste sa znova. Neodoslané zápisy ostali uložené v telefóne." : state === "denied" ? "Na sklad nemáte oprávnenie." : "Bez pripojenia sa dá skenovať, ak ste stránku otvorili so signálom za posledných 7 dní. Pripojte sa a skúste to znova.";
    return <Shell><Alert tone="warn">{text}</Alert>{queue.length > 0 && <p className="mt-3 text-sm text-slate-600">Neodoslané zápisy: {queue.length}</p>}
      <div className="mt-4">{state === "login" ? <a href="/login?next=/scan" className="inline-flex min-h-11 items-center rounded-lg bg-accent-600 px-4 text-sm font-semibold text-on-accent">Prihlásiť sa</a> : <Button type="button" onClick={() => location.reload()}>Skúsiť znova</Button>}</div></Shell>;
  }
  const can = (m: Mode) => (m === "count" ? catalog.permissions.includes("stock.count") : allowedKinds(catalog.permissions).some((k) => MODES.find((x) => x.id === m)!.kinds.includes(k)));

  return (
    <Shell org={snap.organization} status={<button type="button" onClick={() => sync()} disabled={busy} className="flex min-h-11 items-center gap-2 rounded-lg px-2 text-xs text-white/75" aria-label="Synchronizovať">
      {state === "ready" ? <RefreshCw size={16} className={busy ? "animate-spin" : undefined} /> : <CloudOff size={16} />}{state === "ready" ? (busy ? "Synchronizujem" : "Aktuálne") : `Bez spojenia, stav z ${time(snap.catalog.generated_at)}`}</button>}>
      {state === "login" && <div className="mb-3"><Alert tone="warn">Prihlásenie vypršalo, zápisy ostávajú v telefóne. <a className="font-semibold underline" href="/login?next=/scan">Prihlásiť sa</a></Alert></div>}
      {toast && <div className="mb-3 flex items-start gap-2"><div className="flex-1"><Alert tone={toast.tone}>{toast.text}</Alert></div><button type="button" aria-label="Zavrieť správu" className="p-3 text-slate-500" onClick={() => setToast(null)}><X size={18} /></button></div>}
      {conflicts.length > 0 && <Conflicts items={conflicts} retry={async (i) => { await putItem({ ...i, status: "waiting", error: undefined }); setQueue(await loadQueue()); sync(); }} drop={async (i) => { await dropItem(i.id); setQueue(await loadQueue()); }} />}

      <div className={item || search ? "hidden" : undefined}>
        <Scanner paused={!!item || search} onCode={onCode} />
        <div role="group" aria-label="Čo chcete urobiť" className="mt-3 grid grid-cols-2 gap-3">
          {MODES.filter((m) => can(m.id)).map((m) => (
            <button key={m.id} type="button" aria-pressed={mode === m.id} onClick={() => setMode(mode === m.id ? null : m.id)}
              className={cx("flex min-h-16 items-center justify-center gap-2 rounded-xl text-base font-bold text-white", m.cls, mode === m.id ? "ring-4 ring-accent-600/50 ring-offset-2" : mode && "opacity-50")}><m.icon size={22} />{m.label}</button>))}
        </div>
        <p className="mt-2 text-center text-sm text-slate-500">{mode ? "Naskenujte položku." : "Naskenujte položku na zobrazenie, alebo najprv zvoľte operáciu."}</p>
        {mode === "count" && catalog.inventories.length > 0 && <div className="mt-3"><Field label="Inventúra" name="inv"><Select id="inv" value={inv?.id ?? ""} onChange={(e) => setInvId(e.target.value)}><option value="">iba kontrola, bez inventúry</option>{catalog.inventories.map((i) => <option key={i.id} value={i.id}>{i.name}</option>)}</Select></Field></div>}
        <div className="mt-3 flex flex-wrap items-center gap-3">
          <Button type="button" variant="secondary" onClick={() => { setSearch(true); setToast(null); }}><Search size={18} />Vyhľadať položku</Button>
          {loc && <span className="flex items-center gap-2 rounded-full bg-accent-50 px-3 py-2 text-sm text-accent-700">Pozícia {loc.code}<button type="button" aria-label="Zrušiť pozíciu" onClick={() => setLocId(null)}><X size={16} /></button></span>}
        </div>
      </div>

      {search && !item && <Panel title="Vyhľadať položku" close={() => setSearch(false)}><MaterialPicker catalog={catalog} autoFocus onPick={(m) => { setItem(m); setSearch(false); }} /></Panel>}
      {item && <ItemPanel key={item.id} item={catalog.materials.find((m) => m.id === item.id) ?? item} catalog={catalog} online={state === "ready"} mode={mode} setMode={setMode} can={can} close={() => setItem(null)}>
        {mode === "count" ? <CountPanel catalog={catalog} item={item} inventory={inv} locationId={loc?.id} manage={snap.manage} online={state === "ready"} onDone={finish}
          send={(inventory_id, body) => enqueue({ ...base(`${item.name}: napočítané ${qty(body.quantity)} ${item.unit}`), type: "count", id: body.id, inventory_id, body: { ...body, counted_at: serverTime(body.counted_at) } })}
          extraordinary={async (warehouse_id) => {
            const r = await postJson("/api/stock/inventory", { key: snap.key, warehouse_id, material_id: item.id, name: item.name }).catch(() => null);
            const j = (await r?.json().catch(() => null)) as { id?: string; detail?: string } | null;
            if (!r?.ok || !j?.id) return { message: j?.detail ?? "Bez pripojenia sa inventúra nedá založiť." };
            await refreshCatalog(); setInvId(j.id); return { id: j.id };
          }} />
          : mode && <OperationForm key={mode} catalog={catalog} material={item} kinds={MODES.find((m) => m.id === mode)!.kinds} warehouseId={loc?.warehouse_id} locationId={loc?.id} submit={submit} onDone={finish} />}
      </ItemPanel>}

      {(waiting.length > 0 || foreign > 0) && !item && !search && <section className="mt-5 rounded-xl border border-slate-200 bg-surface p-4 text-sm"><h2 className="font-semibold">Čaká na odoslanie ({waiting.length})</h2>
        <ul className="mt-2 divide-y divide-slate-100">{waiting.map((i) => <li key={i.id} className="flex justify-between gap-3 py-2"><span>{i.label}{i.status === "photo" && " (fotografia)"}</span><span className="text-slate-500">{time(i.created_at)}</span></li>)}</ul>
        {foreign > 0 && <p className="mt-2 text-slate-500">V telefóne sú aj zápisy iného používateľa alebo firmy ({foreign}). Odošlú sa po jeho prihlásení.</p>}</section>}
    </Shell>
  );
}

function Shell({ org, status, children }: { org?: string; status?: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="min-h-dvh bg-slate-50 pb-10">
      <header className="sticky top-0 z-10 flex items-center gap-2 bg-navy-900 px-3 py-2 text-white">
        <a href="/stock" aria-label="Späť do skladu" className="grid h-11 w-11 place-items-center rounded-lg hover:bg-white/10"><ArrowLeft size={22} /></a>
        <div className="min-w-0 flex-1"><h1 className="font-bold leading-tight">Skenovať QR</h1>{org && <p className="truncate text-xs text-white/75">{org}</p>}</div>{status}
      </header>
      <main className="mx-auto max-w-xl px-3 pt-3">{children}</main>
    </div>
  );
}
function Panel({ title, close, children }: { title: string; close: () => void; children: React.ReactNode }) {
  return <section className="rounded-2xl border border-slate-200 bg-surface p-4 shadow-sm"><header className="mb-3 flex items-center justify-between gap-3"><h2 className="text-lg font-bold">{title}</h2><button type="button" aria-label="Zavrieť" onClick={close} className="grid h-11 w-11 place-items-center rounded-lg hover:bg-slate-100"><X size={22} /></button></header>{children}</section>;
}
function Conflicts({ items, retry, drop }: { items: QueueItem[]; retry: (i: QueueItem) => void; drop: (i: QueueItem) => void }) {
  const [ask, setAsk] = useState<string | null>(null);
  return (
    <section className="mb-3 rounded-xl border border-red-200 bg-red-50 p-4 text-sm"><h2 className="font-semibold text-crit-600">Zápisy, ktoré server neprijal ({items.length})</h2><p className="mt-1 text-slate-600">Stav sa medzitým zmenil. Skontrolujte skutočnosť na sklade a rozhodnite.</p>
      <ul className="mt-2 divide-y divide-red-100">{items.map((i) => (
        <li key={i.id} className="py-3"><p className="font-medium">{i.label} <span className="font-normal text-slate-500">({time(i.created_at)})</span></p><p className="text-crit-600">{i.error}</p>
          <div className="mt-2 flex gap-2"><Button type="button" variant="secondary" onClick={() => retry(i)}>Skúsiť znova</Button>{ask === i.id ? <Button type="button" variant="danger" onClick={() => drop(i)}>Naozaj zahodiť</Button> : <Button type="button" variant="ghost" onClick={() => setAsk(i.id)}>Zahodiť zápis</Button>}</div></li>))}</ul>
    </section>
  );
}
function ItemPanel({ item, catalog, online, mode, setMode, can, close, children }: { item: CatalogMaterial; catalog: Catalog; online: boolean; mode: Mode | null; setMode: (m: Mode | null) => void; can: (m: Mode) => boolean; close: () => void; children: React.ReactNode }) {
  const total = stockAt(catalog, item.id);
  const places = catalog.places.filter((p) => p.material_id === item.id);
  return (
    <Panel title={item.name} close={close}>
      <div className="flex gap-4">
        {item.photo_id && online && (
          // eslint-disable-next-line @next/next/no-img-element -- podpísaný odkaz cez overenú trasu
          <img src={`/stock/files/${item.photo_id}`} alt="" className="h-20 w-20 rounded-lg object-cover" />
        )}
        <div className="flex-1 text-sm text-slate-600"><p><span className="font-mono">{item.code}</span>{item.catalog_number && ` · kat. č. ${item.catalog_number}`}</p><p>{item.category ?? "bez kategórie"}</p>
          <p>Minimum {qty(item.min_quantity)} {item.unit}{item.last_movement && `, posledný pohyb ${new Date(item.last_movement).toLocaleDateString("sk-SK")}`}</p></div>
        <p className={cx("text-right text-2xl font-bold tabular-nums", total < Number(item.min_quantity) && "text-warn-600")}>{qty(total)}<span className="block text-sm font-normal text-slate-500">{item.unit}</span></p>
      </div>
      <ul className="mt-3 divide-y divide-slate-100 border-y border-slate-100 text-sm">{places.map((p) => <li key={p.warehouse_id + p.location_id} className="flex justify-between py-1.5"><span>{catalog.warehouses.find((w) => w.id === p.warehouse_id)?.name}{p.location_id && ` / ${catalog.locations.find((l) => l.id === p.location_id)?.code ?? ""}`}</span><span className="tabular-nums">{qty(p.quantity)} {item.unit}</span></li>)}
        {places.length === 0 && <li className="py-1.5 text-slate-500">Nie je na žiadnom sklade.</li>}</ul>
      <div role="group" aria-label="Operácia s položkou" className="my-4 grid grid-cols-4 gap-2">{MODES.filter((m) => can(m.id)).map((m) => (
        <button key={m.id} type="button" aria-pressed={mode === m.id} onClick={() => setMode(m.id)} className={cx("flex min-h-14 flex-col items-center justify-center gap-0.5 rounded-lg text-[11px] font-bold", mode === m.id ? `${m.cls} text-white` : "bg-slate-100 text-slate-700")}><m.icon size={18} />{m.label}</button>))}</div>
      {children}
      {!mode && online && <a href={`/stock/items/${item.id}`} className="text-sm font-semibold text-accent-700">Otvoriť celú kartu</a>}
    </Panel>
  );
}

/** Sčítanie nikdy nemení stav skladu: buď zapíše počet do inventúry, alebo iba porovná. */
function CountPanel({ catalog, item, inventory, locationId, manage, online, send, extraordinary, onDone }: {
  catalog: Catalog; item: CatalogMaterial; inventory: Catalog["inventories"][number] | null; locationId?: string; manage: boolean; online: boolean;
  send: (inventoryId: string, body: { id: string; material_id: string; location_id?: string; mode: "set" | "add"; quantity: string; counted_at?: string; note?: string }) => Promise<OperationResult>;
  extraordinary: (warehouseId: string) => Promise<{ id: string } | { message: string }>; onDone: (r: OperationResult) => void;
}) {
  const [whState, setWh] = useState<string | null>(null);
  const wh = inventory?.warehouse_id ?? whState ?? catalog.locations.find((l) => l.id === locationId)?.warehouse_id ?? catalog.places.find((p) => p.material_id === item.id)?.warehouse_id ?? catalog.warehouses[0]?.id ?? "";
  const locs = catalog.locations.filter((l) => l.warehouse_id === wh);
  const only = catalog.places.filter((p) => p.material_id === item.id && p.warehouse_id === wh);
  const [locState, setLoc] = useState<string | null>(null);
  const loc = locState ?? (locs.some((l) => l.id === locationId) ? locationId! : only.length === 1 ? only[0].location_id ?? "" : "");
  const [n, setN] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [check, setCheck] = useState<{ id: string; at: string; q: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const recorded = stockAt(catalog, item.id, wh, loc || null);
  const blind = inventory?.blind;
  function review(e: React.FormEvent) {
    e.preventDefault();
    const q = parseQty(n);
    if (q === null) return setError("Zadajte napočítané množstvo, najviac 4 desatinné miesta.");
    setError(null); setCheck({ id: newId(), at: new Date().toISOString(), q });
  }
  async function save(add: "set" | "add", inventoryId = inventory?.id) {
    if (!check || busy) return;
    setBusy(true); setError(null);
    const created = !inventoryId;
    if (!inventoryId) {
      const r = await extraordinary(wh);
      if (!("id" in r)) { setBusy(false); return setError(r.message); }
      inventoryId = r.id;
    }
    const r = await send(inventoryId, { id: check.id, material_id: item.id, mode: add, quantity: check.q, ...(created ? {} : { counted_at: check.at }), ...(loc ? { location_id: loc } : {}), ...(note.trim() ? { note: note.trim() } : {}) });
    setBusy(false);
    if (r.ok) onDone(r); else setError(r.message);
  }
  if (check) {
    const diff = round4(Number(check.q) - recorded);
    return (
      <div className="flex flex-col gap-3">
        <dl className="rounded-lg bg-slate-50 p-4 text-sm">{!blind && <div className="flex justify-between py-1"><dt>Evidované</dt><dd className="font-semibold tabular-nums">{qty(recorded)} {item.unit}</dd></div>}<div className="flex justify-between py-1"><dt>Napočítané</dt><dd className="font-semibold tabular-nums">{qty(check.q)} {item.unit}</dd></div>
          {!blind && <div className={cx("flex justify-between border-t border-slate-200 pt-2 text-base font-bold", diff < 0 ? "text-crit-600" : diff > 0 ? "text-warn-600" : "text-ok-600")}><dt>{diff < 0 ? "Manko" : diff > 0 ? "Prebytok" : "Súhlasí"}</dt><dd className="tabular-nums">{diff ? `${qty(Math.abs(diff))} ${item.unit}` : ""}</dd></div>}</dl>
        <p className="text-sm text-slate-600">{inventory ? `Počet sa zapíše do inventúry ${inventory.name}. Stav skladu sa zmení až po jej schválení.` : "Kontrola stav skladu nezmenila."}</p>
        {error && <Alert>{error}</Alert>}
        {inventory ? <><Button type="button" disabled={busy} onClick={() => save("set")}>{busy ? "Zapisujem…" : "Zapísať počet"}</Button><Button type="button" variant="secondary" disabled={busy} onClick={() => save("add")}>Pripočítať k už napočítanému</Button></>
          : diff !== 0 && (manage && online ? <Button type="button" disabled={busy} onClick={() => save("set")}>{busy ? "Zakladám…" : "Založiť mimoriadnu inventúru"}</Button> : <Alert tone="info">Rozdiel nahláste vedúcemu skladu, ktorý založí mimoriadnu inventúru.</Alert>)}
        <Button type="button" variant="ghost" disabled={busy} onClick={() => { setCheck(null); setError(null); }}>Upraviť</Button>
      </div>
    );
  }
  return (
    <form onSubmit={review} className="flex flex-col gap-3">
      {inventory ? <p className="text-sm font-medium">{inventory.name}</p> : <Field label="Sklad" name="c-wh"><Select id="c-wh" value={wh} onChange={(e) => { setWh(e.target.value); setLoc(null); }}>{catalog.warehouses.map((w) => <option key={w.id} value={w.id}>{w.code} · {w.name}</option>)}</Select></Field>}
      {locs.length > 0 && <Field label="Pozícia" name="c-loc"><Select id="c-loc" value={loc} onChange={(e) => setLoc(e.target.value)}><option value="">bez pozície</option>{locs.map((l) => <option key={l.id} value={l.id}>{l.code}</option>)}</Select></Field>}
      <Field label={`Napočítané (${item.unit})`} name="c-qty"><Input id="c-qty" inputMode="decimal" autoComplete="off" autoFocus required value={n} onChange={(e) => setN(e.target.value)} className="text-lg" /></Field>
      <Field label="Poznámka" name="c-note"><Input id="c-note" maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} /></Field>
      {error && <Alert>{error}</Alert>}<Button>Porovnať</Button>
    </form>
  );
}
