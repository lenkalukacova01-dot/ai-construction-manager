"use client";
import Image from "next/image";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ArrowLeftRight, CalendarDays, CalendarPlus, CloudOff, Coffee, Delete, History, KeyRound, LogIn, LogOut, MapPin, Search, ShieldCheck, Wifi, X } from "lucide-react";
import { cx } from "@/components/ui";
import { cachePage } from "@/lib/offline-page";
import { call, dropState, encryptPin, flush, loadLogo, loadQueue, loadState, PanelError, refreshLogo, putItem, saveState, withQueue, type EventAnswer, type Queued } from "@/lib/panel-store";
import { LOGO_CLASS } from "@/lib/types";
import { hm, type EventKind, type PanelEmployee, type PanelLogo, type PanelMy, type PanelRefusal, type PanelState, type WorkState } from "@/lib/types-panel";
import { Camera } from "./camera";
import { ChangePin, Hours, Info, LeaveForm, Requests, TransferForm, TransferNow } from "./screens";
import { BigButton, hhmm, Mark, Note, panelInput, Tile } from "./ui";

type Person = { employee: PanelEmployee; pin: string; my: PanelMy | null };       // my = null: bez signálu, osobné údaje sa nezobrazia
type View = "home" | "info" | "pin" | "person" | "hours" | "requests" | "leave" | "transfer" | "move" | "newpin";
type Done = { title: string; time: string; lines: string[]; tone: "ok" | "warn" | "bad" };
const IDLE = 45_000, RELOAD_AFTER = 20 * 3_600_000, LOGO_AFTER = 15 * 60_000;
const newId = () => crypto.randomUUID();
const plain = (s: string) => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
const DONE_TITLE: Record<EventKind, string> = {
  in: "Príchod zapísaný", out: "Odchod zapísaný", break_start: "Prestávka začala", break_end: "Prestávka skončila", transfer: "Presun zapísaný",
};
const FAIL_TITLE: Record<EventKind, string> = {
  in: "Príchod sa nezapísal", out: "Odchod sa nezapísal", break_start: "Prestávka sa nezapísala", break_end: "Koniec prestávky sa nezapísal", transfer: "Presun sa nezapísal",
};
/** Osem farieb bublín s menom. Farbu má človek stále rovnakú; opakuje sa až vtedy, keď sú použité všetky. */
const HUES = ["#c2410c", "#0b6b8e", "#6d28d9", "#15803d", "#be185d", "#854d0e", "#1d4ed8", "#0f766e"];
export function personColors(list: { id: string }[]) {
  const used = HUES.map(() => 0), out = new Map<string, string>();
  for (const { id } of [...list].sort((a, b) => a.id.localeCompare(b.id))) {
    let i = [...id].reduce((a, c) => (a * 31 + c.charCodeAt(0)) >>> 0, 7) % HUES.length;
    const least = Math.min(...used);
    while (used[i] > least) i = (i + 1) % HUES.length;
    used[i]++; out.set(id, HUES[i]);
  }
  return out;
}
const STATE_LABEL: Record<WorkState, string> = { out: "Neprítomný", in: "V práci", break: "Prestávka" };

export function PanelApp() {
  const [phase, setPhase] = useState<"loading" | "pair" | "ready" | "nodata">("loading");
  const [server, setServer] = useState<PanelState | null>(null);
  const [logo, setLogo] = useState<PanelLogo | null>(null);
  const logoAt = useRef(0);
  const [queue, setQueue] = useState<Queued[]>([]);
  const [online, setOnline] = useState(true);
  const [view, setView] = useState<View>("home");
  const [chosen, setChosen] = useState<PanelEmployee | null>(null);
  const [person, setPerson] = useState<Person | null>(null);
  const [camera, setCamera] = useState<{ kind: EventKind; to?: string; force?: boolean } | null>(null);
  const [confirmOut, setConfirmOut] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [done, setDone] = useState<Done | null>(null);
  const [busy, setBusy] = useState(false);
  const started = useRef(0);
  const skew = useRef(0);

  const state = useMemo(() => (server ? withQueue(server, queue) : null), [server, queue]);
  const colors = useMemo(() => personColors(server?.employees ?? []), [server]);
  const home = useCallback(() => { setView("home"); setChosen(null); setPerson(null); setCamera(null); setConfirmOut(null); setMessage(null); setDone(null); }, []);

  const refresh = useCallback(async () => {
    const q = await loadQueue().catch(() => [] as Queued[]);
    setQueue(q);
    try {
      const s = await call<PanelState>("state", { pending: q.length });
      skew.current = new Date(s.server_time).getTime() - Date.now();
      setServer(s); setOnline(true); setPhase("ready");
      await saveState(s).catch(() => undefined);
      if (Date.now() - logoAt.current > LOGO_AFTER) {
        logoAt.current = Date.now();
        refreshLogo().then((l) => setLogo(l ?? null)).catch(() => { logoAt.current = 0; });      // bez loga ostane názov firmy
      }
    } catch (e) {
      if (e instanceof PanelError && e.status === 401) { await dropState().catch(() => undefined); setServer(null); setLogo(null); logoAt.current = 0; setPhase("pair"); home(); return; }
      setOnline(false);
      setPhase((p) => (p === "loading" ? "nodata" : p));
    }
  }, [home]);
  const sync = useCallback(async () => {
    const reload = () => { loadQueue().then(setQueue).catch(() => undefined); };
    await flush(reload).catch(() => false);
    await refresh();
  }, [refresh]);

  useEffect(() => {
    started.current = Date.now();
    (async () => {
      const [s, l] = await Promise.all([loadState().catch(() => undefined), loadLogo().catch(() => undefined)]);
      if (l) setLogo(l);
      if (s) { setServer(s); setPhase("ready"); }
      await sync();
      cachePage("/panel", "acm-panel-v1").catch(() => undefined);
      navigator.storage?.persist?.().catch(() => undefined);
    })();
    const again = () => { if (!document.hidden) void sync(); };
    const off = () => setOnline(false);
    const t = window.setInterval(again, 60_000);
    window.addEventListener("online", again); window.addEventListener("offline", off); document.addEventListener("visibilitychange", again);
    return () => { clearInterval(t); window.removeEventListener("online", again); window.removeEventListener("offline", off); document.removeEventListener("visibilitychange", again); };
  }, [sync]);

  // Obrazovka tabletu nezhasne, kým je panel otvorený.
  useEffect(() => {
    let lock: WakeLockSentinel | null = null;
    const get = () => { if (!document.hidden) navigator.wakeLock?.request("screen").then((l) => { lock = l; }).catch(() => undefined); };
    get(); document.addEventListener("visibilitychange", get);
    return () => { document.removeEventListener("visibilitychange", get); lock?.release().catch(() => undefined); };
  }, []);

  // Po nečinnosti sa obrazovka vráti na zoznam a PIN sa zabudne. Raz za deň sa v pokoji načíta nová verzia aplikácie.
  const idle = view === "home" && !done;
  useEffect(() => {
    let t = 0;
    const arm = () => {
      clearTimeout(t);
      t = window.setTimeout(() => {
        if (idle && online && Date.now() - started.current > RELOAD_AFTER) location.reload(); else home();
      }, IDLE);
    };
    arm();
    window.addEventListener("pointerdown", arm); window.addEventListener("keydown", arm);
    return () => { clearTimeout(t); window.removeEventListener("pointerdown", arm); window.removeEventListener("keydown", arm); };
  }, [idle, online, home]);
  useEffect(() => { if (!done) return; const t = window.setTimeout(done.tone === "bad" ? () => setDone(null) : home, done.tone === "ok" ? 5000 : 9000); return () => clearTimeout(t); }, [done, home]);

  /** Po PIN kóde sa načítajú osobné údaje; tým sa PIN hneď overí. Bez signálu sa dá zapísať iba dochádzka. */
  async function enter(pin: string) {
    if (!chosen) return;
    setBusy(true); setMessage(null);
    try {
      const r = await call<PanelMy | PanelRefusal>("my", { employee_id: chosen.id, pin });
      setOnline(true);
      if (r.status !== "ok") { setMessage(r.message); return; }
      setPerson({ employee: { ...chosen, state: r.state, since: r.since, project_id: r.project_id }, pin, my: r }); setView("person");
    } catch (e) {
      if (e instanceof PanelError && e.retry) {
        setOnline(false);
        setPerson({ employee: state?.employees.find((x) => x.id === chosen.id) ?? chosen, pin, my: null }); setView("person");
      } else if (e instanceof PanelError && e.status === 401) await refresh();
      else setMessage(e instanceof Error ? e.message : "Skúste to znova.");
    } finally { setBusy(false); }
  }
  const reloadMy = useCallback(async (month?: string) => {
    if (!person) return;
    const r = await call<PanelMy | PanelRefusal>("my", { employee_id: person.employee.id, pin: person.pin, month });
    if (r.status === "ok") setPerson((p) => (p ? { ...p, my: r } : p)); else throw new PanelError(r.message, 403, false);
  }, [person]);

  const needsPhoto = (kind: EventKind) => !!state?.photo && (kind === "in" || kind === "out" || (kind === "transfer" && state.photo_on_transfer));
  function start(kind: EventKind, to?: string, force?: boolean) {
    setMessage(null); setConfirmOut(null);
    if (needsPhoto(kind)) setCamera({ kind, to, force }); else void record(kind, null, to, force);
  }
  async function record(kind: EventKind, photo: string | null, to?: string, force?: boolean) {
    if (!person || !state || busy) return;
    setCamera(null); setBusy(true);
    const id = newId(), at = new Date(), { employee, pin } = person;
    const base = { id, employee_id: employee.id, kind, ...(to ? { to_project_id: to } : {}) };
    const expected = needsPhoto(kind) && photo ? "expected" : "missing";
    try {
      const r = await call<EventAnswer>("events", { ...base, pin, device_time: at.toISOString(), force: !!force, photo: expected }, 9000);
      setOnline(true);
      if (r.status === "ok") {
        if (photo && r.photo) await putItem({ id, created_at: at.toISOString(), status: "photo", photo, body: { ...base, project_id: state.project.id, occurred_at: at.toISOString() } }).catch(() => undefined);
        finish(kind, r.occurred_at, [
          `${employee.first_name} ${employee.last_name} · ${r.project_name}`,
          ...(kind === "out" && r.minutes !== null ? [`Dnes odpracované: ${hm(r.minutes)}`] : []),
          ...(r.missing_out ? ["Z minulej smeny chýba odchod. Povedzte vedúcemu, kedy ste odišli."] : []),
        ], r.missing_out || force ? "warn" : "ok");
        void sync();
      } else if (r.code === "confirm_out") setConfirmOut(r.message);
      else { fail(kind, r.message); if (r.status !== "refused") { setPerson(null); setView("pin"); } else await reloadMy().catch(() => undefined); }
    } catch (e) {
      if (!(e instanceof PanelError) || !e.retry) { fail(kind, e instanceof Error ? e.message : "Skúste to znova."); return; }
      // Bez signálu: záznam s rovnakým číslom počká v tablete. Ak ho server predsa dostal, druhýkrát sa nezapíše.
      const body: Queued["body"] = { ...base, project_id: state.project.id, occurred_at: at.toISOString(), pin_enc: await encryptPin(state.public_key, id, pin).catch(() => undefined) };
      try { await putItem({ id, created_at: at.toISOString(), status: "event", photo: expected === "expected" ? photo! : undefined, body }); } catch {
        fail(kind, "Záznam sa nepodarilo uložiť v tablete. Zavolajte vedúceho."); return;
      }
      setOnline(false); setQueue(await loadQueue());
      finish(kind, new Date(at.getTime() + skew.current).toISOString(), [`${employee.first_name} ${employee.last_name}`, "Tablet je bez signálu. Záznam je uložený a odošle sa sám."], "ok");
    } finally { setBusy(false); }
  }
  /** Nezapísané: veľké X s dôvodom, po ňom sa pracovník vráti tam, kde bol, a dôvod ostane vidieť. */
  function fail(kind: EventKind, reason: string) { setMessage(reason); setDone({ title: FAIL_TITLE[kind], time: "", lines: [reason], tone: "bad" }); }
  function finish(kind: EventKind, time: string, lines: string[], tone: Done["tone"]) {
    setPerson(null); setView("home"); setChosen(null);
    setDone({ title: DONE_TITLE[kind], time: hhmm(time, state?.timezone ?? "Europe/Bratislava"), lines, tone });
  }
  const sent = (title: string, line: string) => { setPerson(null); setChosen(null); setView("home"); setDone({ title, time: "", lines: [line], tone: "ok" }); void refresh(); };

  if (phase === "loading") return <Shell><p className="m-auto text-2xl text-slate-500">Načítavam…</p></Shell>;
  if (phase === "pair") return <Shell><Pair pending={queue.length} onPaired={sync} /></Shell>;
  if (phase === "nodata" || !state) return (
    <Shell><div className="m-auto flex max-w-lg flex-col items-center gap-5 p-6 text-center"><CloudOff size={64} className="text-slate-400" /><h1 className="text-2xl font-bold">Tablet potrebuje pripojenie</h1>
      <p className="text-lg text-slate-600">Pri prvom otvorení si panel stiahne zoznam pracovníkov. Potom bude fungovať aj bez signálu.</p><BigButton onClick={() => void sync()}>Skúsiť znova</BigButton></div></Shell>
  );

  const act = { state, person: person!, online, reload: reloadMy, back: () => setView("person"), sent };
  const waiting = queue.length;
  return (
    <Shell header={<Header state={state} logo={logo} online={online} waiting={waiting} skew={skew} />}>
      {done ? <DoneScreen done={done} onClose={() => (done.tone === "bad" ? setDone(null) : home())} />
        : camera ? <Camera title={DONE_TITLE[camera.kind].split(" ")[0]} onCancel={() => setCamera(null)} onDone={(p) => void record(camera.kind, p, camera.to, camera.force)} />
        : view === "info" ? <Info state={state} queue={queue} onBack={home} />
        : view === "pin" && chosen ? <PinPad employee={chosen} color={colors.get(chosen.id)} busy={busy} message={message} onBack={home} onEnter={enter} />
        : view === "person" && person ? <PersonScreen person={person} color={colors.get(person.employee.id)} state={state} busy={busy} message={message} confirmOut={confirmOut} onStart={start} onView={(v) => { setMessage(null); setView(v); }} onBack={home} />
        : view === "move" && person ? <TransferNow {...act} busy={busy} onPick={(id) => start("transfer", id)} />
        : view === "hours" && person ? <Hours {...act} />
        : view === "requests" && person ? <Requests {...act} />
        : view === "leave" && person ? <LeaveForm {...act} />
        : view === "transfer" && person ? <TransferForm {...act} />
        : view === "newpin" && person ? <ChangePin {...act} />
        : <Home state={state} colors={colors} onPick={(e) => { setChosen(e); setMessage(null); setView("pin"); }} onInfo={() => setView("info")} />}
    </Shell>
  );
}

function Shell({ header, children }: { header?: React.ReactNode; children: React.ReactNode }) {
  return <div className="flex min-h-dvh touch-manipulation select-none flex-col bg-slate-50 text-slate-900">{header}<main className="flex flex-1 flex-col">{children}</main></div>;
}

function Header({ state, logo, online, waiting, skew }: { state: PanelState; logo: PanelLogo | null; online: boolean; waiting: number; skew: React.RefObject<number> }) {
  const [now, setNow] = useState<Date | null>(null);
  useEffect(() => {
    const tick = () => setNow(new Date(Date.now() + skew.current));
    const first = window.setTimeout(tick, 0), t = window.setInterval(tick, 1000);
    return () => { clearTimeout(first); clearInterval(t); };
  }, [skew]);
  const tz = state.timezone;
  return (
    <header className="grid grid-cols-2 items-center gap-x-6 gap-y-3 border-b border-slate-200 bg-surface px-6 py-3 shadow-sm md:grid-cols-[1fr_auto_1fr]">
      <div className="order-2 min-w-0 md:order-1">
        <p className="flex items-center gap-2 text-xl font-bold"><MapPin size={22} className="shrink-0 text-accent-700" aria-hidden /><span className="truncate">{state.project.name}</span></p>
        <p role="status" className={cx("mt-1.5 inline-flex items-center gap-2 rounded-full px-3 py-1 text-sm font-semibold", online && !waiting ? "bg-green-50 text-ok-600 ring-1 ring-green-200" : "bg-amber-50 text-warn-600 ring-1 ring-amber-200")}>
          {online ? <Wifi size={16} aria-hidden /> : <CloudOff size={16} aria-hidden />}{online ? (waiting ? `Odosielam: ${waiting}` : "Pripojené") : waiting ? `Bez signálu, čaká ${waiting}` : "Bez signálu"}
        </p>
      </div>
      <div className="order-1 col-span-2 flex min-h-14 items-center justify-center md:order-2 md:col-span-1">
        {logo?.version && logo.image ? (
          // eslint-disable-next-line @next/next/no-img-element -- logo uložené v tablete, aby bolo aj bez signálu
          <img src={`data:image/png;base64,${logo.image}`} alt={`Logo ${state.organization}`} className={cx("h-16 max-w-72 rounded-md object-contain dark-logo", LOGO_CLASS[logo.animation ?? "zoom-out"])} />
        ) : (
          <p className="flex items-center gap-3 text-xl font-bold"><Image src="/icons/icon-96.png" alt="" width={48} height={48} className="rounded-[22%]" />{state.organization}</p>
        )}
      </div>
      <div className="order-3 text-right">
        <p className="text-4xl font-bold tabular-nums leading-none">{now ? now.toLocaleTimeString("sk-SK", { hour: "2-digit", minute: "2-digit", timeZone: tz }) : "–:–"}</p>
        <p className="mt-1 text-base text-slate-500">{now?.toLocaleDateString("sk-SK", { weekday: "long", day: "numeric", month: "long", timeZone: tz })}</p>
      </div>
    </header>
  );
}

function Home({ state, colors, onPick, onInfo }: { state: PanelState; colors: Map<string, string>; onPick: (e: PanelEmployee) => void; onInfo: () => void }) {
  const [q, setQ] = useState("");
  const words = plain(q).split(/\s+/).filter(Boolean);
  const sorted = useMemo(() => [...state.employees].sort((a, b) => `${a.last_name} ${a.first_name}`.localeCompare(`${b.last_name} ${b.first_name}`, "sk")), [state.employees]);
  const hit = sorted.filter((e) => words.every((w) => plain(`${e.first_name} ${e.last_name}`).split(" ").some((n) => n.startsWith(w))));
  const here = (e: PanelEmployee) => e.assigned || e.project_id === state.project.id;
  const groups: [string, PanelEmployee[]][] = [["Táto stavba", hit.filter(here)], ["Ostatní pracovníci firmy", hit.filter((e) => !here(e))]];
  return (
    <div className="flex flex-1 flex-col gap-5 p-6">
      <div className="flex flex-wrap items-center gap-4">
        <h1 className="flex-1 text-3xl font-bold">Vyberte svoje meno</h1>
        <label className="relative w-full max-w-sm">
          <span className="sr-only">Hľadať meno</span><Search size={24} className="absolute left-4 top-4 text-slate-400" aria-hidden />
          <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Hľadať meno" autoComplete="off" className={cx(panelInput, "pl-13 pr-12")} />
          {q && <button type="button" onClick={() => setQ("")} aria-label="Vymazať hľadanie" className="absolute right-1 top-1 grid h-12 w-12 place-items-center"><X size={24} /></button>}
        </label>
      </div>
      {state.employees.length === 0 && <Note>Na zozname zatiaľ nikto nie je. Pracovníkov pridá HR v aplikácii v časti Zamestnanci.</Note>}
      {state.employees.length > 0 && hit.length === 0 && <Note>Nikto s takým menom. Skontrolujte, čo ste napísali.</Note>}
      {groups.map(([title, list]) => list.length > 0 && (
        <section key={title}>
          {groups.every((g) => g[1].length) && <h2 className="mb-3 text-lg font-semibold text-slate-600">{title}</h2>}
          <ul className="grid grid-cols-2 gap-4 md:grid-cols-3 xl:grid-cols-4">
            {list.map((e) => (
              <li key={e.id}>
                <button type="button" onClick={() => onPick(e)} style={{ "--p": colors.get(e.id) } as React.CSSProperties}
                  className="panel-bubble flex h-full min-h-24 w-full items-center gap-4 rounded-full bg-surface py-3 pl-3 pr-6 text-left shadow-sm transition active:scale-[0.97]">
                  <Avatar e={e} color={colors.get(e.id)} />
                  <span className="min-w-0 flex-1">
                    <span className="block break-words text-xl font-bold leading-tight">{e.last_name} {e.first_name}</span>
                    <StateLine e={e} tz={state.timezone} className="mt-1 text-base" />
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </section>
      ))}
      <button type="button" onClick={onInfo} className="mt-auto flex min-h-14 items-center gap-2 self-start text-lg text-slate-600"><ShieldCheck size={22} aria-hidden />Ochrana údajov a tablet</button>
    </div>
  );
}
function Avatar({ e, color, big }: { e: PanelEmployee; color?: string; big?: boolean }) {
  return <span aria-hidden style={{ background: color }} className={cx("grid shrink-0 place-items-center rounded-full font-bold text-white", big ? "h-24 w-24 text-4xl" : "h-16 w-16 text-xl")}>{e.first_name[0]}{e.last_name[0]}</span>;
}
/** Stav je vždy aj slovom a tvarom bodky, nie iba farbou. */
function StateLine({ e, tz, className, children }: { e: PanelEmployee; tz: string; className?: string; children?: React.ReactNode }) {
  return (
    <span className={cx("flex items-center gap-2", e.state === "in" ? "font-semibold text-ok-600" : e.state === "break" ? "font-semibold text-warn-600" : "text-slate-500", className)}>
      <span aria-hidden className={cx("h-2.5 w-2.5 shrink-0 rounded-full border-2 border-current", e.state === "in" && "bg-current")} />
      <span>{STATE_LABEL[e.state]}{e.since && ` od ${hhmm(e.since, tz)}`}{children}</span>
    </span>
  );
}

export function PinPad({ employee, color, title, busy, message, onBack, onEnter }: {
  employee?: PanelEmployee; color?: string; title?: string; busy: boolean; message: string | null; onBack: () => void; onEnter: (pin: string) => void;
}) {
  const [pin, setPin] = useState("");
  const press = (n: string) => setPin((p) => (p.length < 6 ? p + n : p));
  const submit = () => { if (pin.length >= 4 && !busy) { onEnter(pin); setPin(""); } };
  const key = "grid min-h-18 place-items-center rounded-2xl bg-surface text-3xl font-bold shadow-sm ring-1 ring-slate-200 active:bg-accent-50 disabled:opacity-40";
  return (
    <div className="m-auto flex w-full max-w-4xl flex-col items-center gap-8 p-6 landscape:flex-row landscape:justify-center landscape:gap-16">
      <div className="flex max-w-sm flex-col items-center gap-4 text-center">
        {message ? <Mark key={message} ok={false} className="h-24 w-24" /> : employee && <Avatar e={employee} color={color} big />}
        <h1 className="text-4xl font-bold tracking-tight">{title ?? `Dobrý deň, ${employee?.first_name.trim().split(/\s+/)[0]}`}</h1>
        {employee && <p className="text-xl font-semibold text-slate-600">{employee.first_name} {employee.last_name}</p>}
        <p className="text-xl text-slate-600">{title ? "4 až 6 číslic. PIN si môže zobraziť vlastník firmy." : "Zadajte svoj PIN"}</p>
        <p className="flex h-8 gap-4" role="status" aria-label={`Zadaných číslic: ${pin.length}`}>
          {Array.from({ length: Math.max(4, pin.length) }, (_, i) => <span key={i} className={cx("h-6 w-6 rounded-full border-2 border-slate-900", i < pin.length && "border-accent-600 bg-accent-600")} />)}
        </p>
        {message && <Note tone="bad">{message}</Note>}
        <button type="button" onClick={onBack} className="min-h-14 px-6 text-xl font-semibold text-slate-600">Späť</button>
      </div>
      <div className="grid w-full max-w-sm grid-cols-3 gap-3">
        {["1", "2", "3", "4", "5", "6", "7", "8", "9"].map((n) => <button key={n} type="button" disabled={busy} onClick={() => press(n)} className={key}>{n}</button>)}
        <button type="button" aria-label="Zmazať číslicu" disabled={busy} onClick={() => setPin((p) => p.slice(0, -1))} className={key}><Delete size={30} /></button>
        <button type="button" disabled={busy} onClick={() => press("0")} className={key}>0</button>
        <button type="button" disabled={busy || pin.length < 4} onClick={submit} className="grid min-h-18 place-items-center rounded-2xl bg-accent-600 text-2xl font-bold text-on-accent active:bg-accent-500 disabled:opacity-40">{busy ? "…" : "OK"}</button>
      </div>
    </div>
  );
}

function PersonScreen({ person, color, state, busy, message, confirmOut, onStart, onView, onBack }: {
  person: Person; color?: string; state: PanelState; busy: boolean; message: string | null; confirmOut: string | null;
  onStart: (k: EventKind, to?: string, force?: boolean) => void; onView: (v: View) => void; onBack: () => void;
}) {
  const e = person.employee, my = person.my, size = 44;
  const at = state.projects.find((p) => p.id === e.project_id);
  const elsewhere = e.state !== "out" && e.project_id !== null && e.project_id !== state.project.id;
  const asked = my?.leaves.filter((l) => l.status === "pending" && l.question && !l.answer).length ?? 0;
  return (
    <div className="mx-auto flex w-full max-w-6xl flex-1 flex-col gap-5 p-6">
      <section className="flex items-center gap-5 rounded-3xl bg-surface p-5 shadow-sm ring-1 ring-slate-200">
        <Avatar e={e} color={color} big />
        <div className="min-w-0 flex-1">
          <h1 className="text-3xl font-bold">{e.first_name} {e.last_name}</h1>
          <StateLine e={e} tz={state.timezone} className="mt-1 text-xl">{at && ` · ${at.name}`}</StateLine>
        </div>
        <button type="button" onClick={onBack} className="min-h-16 rounded-2xl px-5 text-xl font-semibold text-slate-600 ring-1 ring-slate-200 active:bg-slate-100">Hotovo</button>
      </section>
      {message && <Note tone="bad">{message}</Note>}
      {!my && <Note tone="warn">Tablet je bez signálu. Dochádzku môžete zapísať, PIN sa overí po odoslaní. Žiadosti budú dostupné po pripojení.</Note>}
      {asked > 0 && <button type="button" onClick={() => onView("requests")} className="text-left"><Note tone="warn">Vedúci sa pýta na vašu žiadosť. Ťuknite a odpovedzte.</Note></button>}
      {confirmOut ? (
        <section className="flex flex-col gap-5 rounded-3xl bg-surface p-6 shadow-sm ring-1 ring-amber-300">
          <p className="text-2xl font-semibold">{confirmOut}</p>
          <div className="flex flex-wrap gap-4"><BigButton tone="dark" disabled={busy} onClick={() => onStart("out", undefined, true)}>Zapísať odchod</BigButton><BigButton tone="plain" onClick={onBack}>Zrušiť</BigButton></div>
        </section>
      ) : (
        <div className="grid flex-1 auto-rows-fr grid-cols-2 gap-4 landscape:max-h-[24rem]">
          {e.state === "out" && <>
            <Tile tone="primary" className="col-span-2 landscape:col-span-1" disabled={busy} onClick={() => onStart("in")} icon={<LogIn size={size + 20} aria-hidden />} label="PRÍCHOD" note={state.project.name} />
            <Tile tone="dark" className="col-span-2 landscape:col-span-1" disabled={busy} onClick={() => onStart("out", undefined, !my)} icon={<LogOut size={size + 20} aria-hidden />} label="ODCHOD" />
          </>}
          {e.state !== "out" && <>
            <Tile tone="dark" disabled={busy} onClick={() => onStart("out")} icon={<LogOut size={size + 20} aria-hidden />} label="ODCHOD" className={elsewhere ? "" : "row-span-2"} />
            {e.state === "in" ? <Tile tone="plain" disabled={busy} onClick={() => onStart("break_start")} icon={<Coffee size={size} aria-hidden />} label="PRESTÁVKA" />
              : <Tile tone="primary" disabled={busy} onClick={() => onStart("break_end")} icon={<Coffee size={size} aria-hidden />} label="KONIEC PRESTÁVKY" />}
            {elsewhere && <Tile tone="primary" disabled={busy} onClick={() => onStart("transfer", state.project.id)} icon={<LogIn size={size} aria-hidden />} label="PRIŠIEL SOM SEM" note={`Presun: ${state.project.name}`} />}
            <Tile tone="plain" disabled={busy} onClick={() => onView("move")} icon={<ArrowLeftRight size={size} aria-hidden />} label="IDEM NA INÚ STAVBU" />
          </>}
        </div>
      )}
      {my && (
        <nav aria-label="Moje údaje" className="grid grid-cols-2 gap-4 md:grid-cols-5">
          {([["leave", "Požiadať o voľno", CalendarPlus], ["requests", "Moje žiadosti", CalendarDays], ["hours", "Moja dochádzka", History], ["transfer", "Požiadať o preloženie", MapPin], ["newpin", "Zmeniť PIN", KeyRound]] as const).map(([v, label, Icon]) => (
            <button key={v} type="button" onClick={() => onView(v)} className="flex min-h-20 items-center justify-center gap-3 rounded-2xl bg-surface p-3 text-lg font-semibold shadow-sm ring-1 ring-slate-200 active:bg-slate-100 md:flex-col md:gap-1">
              <Icon size={28} className="shrink-0 text-accent-700" aria-hidden />{label}</button>
          ))}
        </nav>
      )}
    </div>
  );
}

function DoneScreen({ done, onClose }: { done: Done; onClose: () => void }) {
  return (
    <button type="button" onClick={onClose} className="flex flex-1 flex-col items-center justify-start gap-4 p-8 pt-[7vh] text-center">
      <Mark ok={done.tone !== "bad"} className="h-44 w-44 landscape:h-[26vh] landscape:w-[26vh]" />
      <span role={done.tone === "bad" ? "alert" : "status"} className="mt-2 text-5xl font-bold tracking-tight">{done.title}</span>
      {done.time && <span className="text-8xl font-bold tabular-nums">{done.time}</span>}
      {done.lines.map((l, i) => <span key={l} className={cx("max-w-3xl text-2xl", done.tone === "warn" && i > 0 ? "rounded-2xl bg-amber-50 px-6 py-3 text-warn-600 ring-1 ring-amber-200" : "text-slate-700")}>{l}</span>)}
      <span className="mt-4 text-lg text-slate-500">Ťuknutím pokračujte</span>
    </button>
  );
}

function Pair({ pending, onPaired }: { pending: number; onPaired: () => Promise<void> }) {
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function submit(e: React.FormEvent) {
    e.preventDefault(); setBusy(true); setError(null);
    try { await call("pair", { code: code.trim() }); await onPaired(); } catch (x) { setError(x instanceof Error ? x.message : "Skúste to znova."); } finally { setBusy(false); }
  }
  return (
    <form onSubmit={submit} className="m-auto flex w-full max-w-lg flex-col gap-5 rounded-3xl bg-surface p-8 shadow-sm">
      <p className="flex items-center gap-3 text-lg font-semibold text-slate-600"><Image src="/icons/icon-96.png" alt="" width={56} height={56} className="rounded-[22%]" />AI Construction Manager</p>
      <h1 className="text-3xl font-bold">Dochádzkový panel</h1>
      <p className="text-lg text-slate-600">Tablet ešte nie je spárovaný. V aplikácii otvorte <b>Dochádzka → Tablety</b>, pridajte tablet a prepíšte sem kód.</p>
      <label className="flex flex-col gap-2 text-lg font-semibold">Párovací kód
        <input value={code} onChange={(e) => setCode(e.target.value.toUpperCase())} required minLength={8} maxLength={9} autoCapitalize="characters" autoComplete="off" spellCheck={false}
          placeholder="ABCD-2345" className={cx(panelInput, "text-center text-3xl font-bold tracking-widest")} /></label>
      {error && <Note tone="bad">{error}</Note>}
      {pending > 0 && <Note tone="warn">V tablete čaká {pending} neodoslaných záznamov. Odošlú sa, keď tablet spárujete novým kódom toho istého tabletu.</Note>}
      <BigButton type="submit" tone="primary" disabled={busy}>{busy ? "Overujem…" : "Spárovať tablet"}</BigButton>
      <p className="text-base text-slate-500">Na tomto tablete sa neprihlasujte svojím účtom. Po spárovaní sa prípadné prihlásenie odhlási.</p>
    </form>
  );
}
