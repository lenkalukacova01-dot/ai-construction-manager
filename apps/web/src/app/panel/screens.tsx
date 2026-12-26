"use client";
import { useEffect, useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { cx } from "@/components/ui";
import { call, type Queued } from "@/lib/panel-store";
import { hm, ISSUE_LABEL, KIND_LABEL, LEAVE_TYPES, type PanelEmployee, type PanelLeave, type PanelMy, type PanelRefusal, type PanelState } from "@/lib/types-panel";
import { PinPad } from "./panel-app";
import { BigButton, dmy, hhmm, Note, panelInput, Screen } from "./ui";

type Props = {
  state: PanelState; person: { employee: PanelEmployee; pin: string; my: PanelMy | null }; online: boolean;
  reload: (month?: string) => Promise<void>; back: () => void; sent: (title: string, line: string) => void;
};
const errorText = (e: unknown) => (e instanceof Error ? e.message : "Skúste to znova.");

/** Akcia pracovníka; odmietnutie (napr. zablokovaný PIN) sa ukáže ako chyba. */
function useAction(p: Props) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function run(body: Record<string, unknown>, then: () => unknown) {
    setBusy(true); setError(null);
    try {
      const r = await call<{ status: "ok" } | PanelRefusal>("actions", { employee_id: p.person.employee.id, pin: p.person.pin, ...body });
      if (r.status !== "ok") { setError(r.message); return; }
      await then();
    } catch (e) { setError(errorText(e)); } finally { setBusy(false); }
  }
  return { busy, error, run, setError };
}

const iso = (y: number, m: number, d: number) => `${y}-${String(m + 1).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
const weekday = (v: string) => (new Date(v + "T12:00:00Z").getUTCDay() + 6) % 7;
const addDays = (v: string, n: number) => new Date(Date.parse(v + "T12:00:00Z") + n * 86_400_000).toISOString().slice(0, 10);
const todayIn = (tz: string) => new Date().toLocaleDateString("en-CA", { timeZone: tz });
const STATUS: Record<PanelLeave["status"], [string, string]> = {
  pending: ["Čaká na schválenie", "bg-amber-100 text-warn-600"], approved: ["Schválené", "bg-green-100 text-ok-600"],
  rejected: ["Zamietnuté", "bg-red-100 text-crit-600"], cancelled: ["Zrušené", "bg-slate-200 text-slate-700"],
};
function Status({ s }: { s: PanelLeave["status"] }) { return <span className={cx("rounded-full px-4 py-1.5 text-base font-semibold", STATUS[s][1])}>{STATUS[s][0]}</span>; }

/** Mesačný kalendár: prvé ťuknutie je začiatok, druhé koniec. */
function Calendar({ from, to, onPick, min, my }: { from: string | null; to: string | null; onPick: (d: string) => void; min: string; my?: PanelMy | null }) {
  const [ym, setYm] = useState(() => { const [y, m] = (from ?? min).split("-").map(Number); return { y, m: m - 1 }; });
  const days = new Date(Date.UTC(ym.y, ym.m + 1, 0)).getUTCDate(), lead = weekday(iso(ym.y, ym.m, 1));
  const move = (n: number) => setYm(({ y, m }) => { const d = new Date(Date.UTC(y, m + n, 1)); return { y: d.getUTCFullYear(), m: d.getUTCMonth() }; });
  const nav = "grid h-14 w-14 place-items-center rounded-2xl ring-1 ring-slate-200 active:bg-slate-100";
  return (
    <div className="rounded-3xl bg-surface p-5 shadow-sm ring-1 ring-slate-200">
      <div className="mb-3 flex items-center justify-between">
        <button type="button" aria-label="Predchádzajúci mesiac" onClick={() => move(-1)} className={nav}><ChevronLeft size={28} /></button>
        <p className="text-xl font-bold capitalize" aria-live="polite">{new Date(Date.UTC(ym.y, ym.m, 1)).toLocaleDateString("sk-SK", { month: "long", year: "numeric", timeZone: "UTC" })}</p>
        <button type="button" aria-label="Ďalší mesiac" onClick={() => move(1)} className={nav}><ChevronRight size={28} /></button>
      </div>
      <div className="grid grid-cols-7 gap-1 text-center">
        {["Po", "Ut", "St", "Št", "Pi", "So", "Ne"].map((d) => <span key={d} className="py-1 text-base font-semibold text-slate-500">{d}</span>)}
        {Array.from({ length: lead }, (_, i) => <span key={`x${i}`} />)}
        {Array.from({ length: days }, (_, i) => {
          const d = iso(ym.y, ym.m, i + 1);
          const free = weekday(d) > 4, holiday = my?.holidays.find((h) => h.day === d);
          const leave = my?.leaves.find((l) => (l.status === "pending" || l.status === "approved") && l.date_from <= d && l.date_to >= d);
          const on = !!from && d >= from && d <= (to ?? from);
          return (
            <button key={d} type="button" disabled={d < min} onClick={() => onPick(d)} aria-pressed={on}
              aria-label={`${dmy(d)}${holiday ? `, sviatok ${holiday.name}` : ""}${leave ? `, ${STATUS[leave.status][0]}` : ""}`}
              className={cx("flex h-14 flex-col items-center justify-center rounded-xl text-lg font-semibold disabled:text-slate-300", on ? "bg-accent-600 text-on-accent" : holiday ? "bg-red-50 text-crit-600" : free ? "bg-slate-100 text-slate-500" : "active:bg-accent-50")}>
              {i + 1}{leave && <span className={cx("h-1.5 w-6 rounded-full", leave.status === "approved" ? "bg-green-600" : "bg-orange-500")} />}
            </button>
          );
        })}
      </div>
      <p className="mt-3 flex flex-wrap gap-x-5 text-base text-slate-600"><span>Sivé: víkend</span><span className="text-crit-600">Červené: sviatok</span>
        {my && <><span className="text-ok-600">Zelená čiara: schválené voľno</span><span className="text-warn-600">Oranžová čiara: čaká</span></>}</p>
    </div>
  );
}
function useRange() {
  const [from, setFrom] = useState<string | null>(null);
  const [to, setTo] = useState<string | null>(null);
  const pick = (d: string) => { if (!from || to || d < from) { setFrom(d); setTo(null); } else setTo(d); };
  return { from, to, pick };
}

export function LeaveForm(p: Props) {
  const { state, person } = p, my = person.my!;
  const r = useRange();
  const [type, setType] = useState("vacation");
  const [half, setHalf] = useState(false);
  const [note, setNote] = useState("");
  const [id] = useState(() => crypto.randomUUID());
  const { busy, error, run } = useAction(p);
  const end = r.to ?? r.from, single = r.from === end;
  let days = 0;
  if (r.from && end) for (let d = r.from; d <= end; d = addDays(d, 1)) if (weekday(d) < 5 && !my.holidays.some((h) => h.day === d)) days++;
  if (half && single) days = days / 2;
  const overlap = my.leaves.find((l) => (l.status === "pending" || l.status === "approved") && r.from && end && l.date_from <= end && l.date_to >= r.from);
  const crosses = !!r.from && !!end && r.from.slice(0, 4) !== end.slice(0, 4);
  const v = my.vacation, left = v ? v.entitlement - v.used - v.pending : null;
  return (
    <Screen title="Požiadať o voľno" onBack={p.back}>
      <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="Druh voľna">
        {LEAVE_TYPES.map(([k, label]) => <button key={k} type="button" role="radio" aria-checked={type === k} onClick={() => setType(k)}
          className={cx("min-h-14 rounded-2xl px-5 text-lg font-semibold ring-1", type === k ? "bg-slate-900 text-slate-50 ring-slate-900" : "bg-surface ring-slate-200")}>{label}</button>)}
      </div>
      <div className="grid gap-5 landscape:grid-cols-[3fr_2fr]">
        <Calendar from={r.from} to={r.to} onPick={r.pick} min={type === "sick" || type === "doctor" ? addDays(todayIn(state.timezone), -31) : todayIn(state.timezone)} my={my} />
        <div className="flex flex-col gap-4">
          <div className="rounded-3xl bg-surface p-5 shadow-sm ring-1 ring-slate-200">
            {!r.from ? <p className="text-xl">Ťuknite na prvý deň, potom na posledný.</p> : <>
              <p className="text-2xl font-bold">{dmy(r.from)}{!single && ` – ${dmy(end!)}`}</p>
              <p className="mt-1 text-xl text-slate-600">Pracovné dni: <b>{String(days).replace(".", ",")}</b></p>
              {single && <label className="mt-3 flex min-h-12 items-center gap-3 text-lg"><input type="checkbox" checked={half} onChange={(e) => setHalf(e.target.checked)} className="h-7 w-7" />Iba poldeň</label>}
            </>}
            {type === "vacation" && left !== null && <p className="mt-3 text-lg text-slate-600">Zostatok dovolenky {v!.year}: <b>{String(left).replace(".", ",")}</b> dní{v!.pending > 0 && " (po odpočítaní čakajúcich)"}</p>}
          </div>
          <label className="flex flex-col gap-2 text-lg font-semibold">Poznámka (nepovinná)
            <textarea value={note} onChange={(e) => setNote(e.target.value)} maxLength={1000} rows={2} className={cx(panelInput, "py-3")} /></label>
          {type !== "vacation" && <p className="text-base text-slate-600">Zdravotné údaje sem nepíšte.</p>}
          {overlap && <Note tone="bad">V tomto období už máte žiadosť ({STATUS[overlap.status][0].toLowerCase()}).</Note>}
          {crosses && <Note tone="bad">Voľno cez prelom roka rozdeľte na dve žiadosti.</Note>}
          {r.from && days === 0 && <Note tone="bad">Vo vybranom období nie je pracovný deň.</Note>}
          {error && <Note tone="bad">{error}</Note>}
          <BigButton tone="primary" disabled={busy || !r.from || days === 0 || !!overlap || crosses} onClick={() => run({
            action: "leave", id, leave_type: type, date_from: r.from, date_to: end, half_day: half && single, note: note.trim() || undefined,
          }, () => p.sent("Žiadosť odoslaná", "Výsledok uvidíte v časti Moje žiadosti."))}>{busy ? "Odosielam…" : "Odoslať žiadosť"}</BigButton>
        </div>
      </div>
    </Screen>
  );
}

export function Requests(p: Props) {
  const my = p.person.my!;
  const { busy, error, run } = useAction(p);
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const label = (t: string) => LEAVE_TYPES.find((x) => x[0] === t)?.[1] ?? "Voľno";
  const card = "rounded-3xl bg-surface p-5 shadow-sm ring-1 ring-slate-200";
  return (
    <Screen title="Moje žiadosti" onBack={p.back}>
      {error && <Note tone="bad">{error}</Note>}
      {my.leaves.length + my.transfers.length === 0 && <Note>Zatiaľ nemáte žiadnu žiadosť.</Note>}
      <ul className="flex flex-col gap-4">
        {my.leaves.map((l) => (
          <li key={l.id} className={card}>
            <div className="flex flex-wrap items-center gap-4">
              <div className="flex-1"><p className="text-xl font-bold">{label(l.leave_type)} · {dmy(l.date_from)}{l.date_to !== l.date_from && ` – ${dmy(l.date_to)}`}</p>
                <p className="text-lg text-slate-600">Pracovné dni: {String(l.days).replace(".", ",")}{l.decided_by && ` · rozhodol(a) ${l.decided_by}`}</p></div>
              <Status s={l.status} />
              {l.status === "pending" && <BigButton tone="plain" disabled={busy} onClick={() => run({ action: "leave_cancel", id: l.id }, p.reload)}>Stiahnuť</BigButton>}
            </div>
            {l.rejection_reason && <p className="mt-3 text-lg text-crit-600">Dôvod: {l.rejection_reason}</p>}
            {l.question && l.status === "pending" && (
              <div className="mt-4 flex flex-col gap-3 rounded-2xl bg-amber-50 p-4 text-lg">
                <p><b>Vedúci sa pýta:</b> {l.question}</p>
                {l.answer ? <p><b>Vaša odpoveď:</b> {l.answer}</p> : (
                  <div className="flex flex-wrap gap-3">
                    <input aria-label="Vaša odpoveď" value={answers[l.id] ?? ""} maxLength={1000} onChange={(e) => setAnswers({ ...answers, [l.id]: e.target.value })} className={cx(panelInput, "flex-1")} />
                    <BigButton tone="primary" disabled={busy || !answers[l.id]?.trim()} onClick={() => run({ action: "leave_answer", id: l.id, answer: answers[l.id] }, p.reload)}>Odoslať</BigButton>
                  </div>
                )}
              </div>
            )}
          </li>
        ))}
        {my.transfers.map((t) => (
          <li key={t.id} className={card}>
            <div className="flex flex-wrap items-center gap-4">
              <div className="flex-1"><p className="text-xl font-bold">Preloženie: {t.to_project}</p><p className="text-lg text-slate-600">od {dmy(t.starts_on)}{t.ends_on && ` do ${dmy(t.ends_on)}`}</p></div>
              <Status s={t.status} />
              {t.status === "pending" && <BigButton tone="plain" disabled={busy} onClick={() => run({ action: "transfer_cancel", id: t.id }, p.reload)}>Stiahnuť</BigButton>}
            </div>
            {t.rejection_reason && <p className="mt-3 text-lg text-crit-600">Dôvod: {t.rejection_reason}</p>}
          </li>
        ))}
      </ul>
    </Screen>
  );
}

export function Hours(p: Props) {
  const my = p.person.my!, tz = p.state.timezone;
  const [error, setError] = useState<string | null>(null);
  const [y, m] = my.month.split("-").map(Number);
  const go = (n: number) => { const d = new Date(Date.UTC(y, m - 1 + n, 1)); setError(null); p.reload(d.toISOString().slice(0, 7)).catch((e) => setError(errorText(e))); };
  const total = my.shifts.filter((s) => s.status === "closed").reduce((a, s) => a + s.minutes, 0);
  return (
    <Screen title="Moja dochádzka" onBack={p.back} actions={<div className="flex items-center gap-2">
      <BigButton tone="plain" className="px-4" aria-label="Predchádzajúci mesiac" onClick={() => go(-1)}><ChevronLeft size={28} /></BigButton>
      <span className="min-w-28 text-center text-xl font-bold">{m}/{y}</span>
      <BigButton tone="plain" className="px-4" aria-label="Ďalší mesiac" onClick={() => go(1)}><ChevronRight size={28} /></BigButton></div>}>
      {error && <Note tone="bad">{error}</Note>}
      <p className="text-2xl">Spolu: <b>{hm(total)}</b></p>
      {my.review > 0 && <Note tone="warn">Niektoré záznamy čakajú na kontrolu vedúcim: {my.review}</Note>}
      {my.shifts.length === 0 ? <Note>V tomto mesiaci nie je žiadna smena.</Note> : (
        <ul className="divide-y divide-slate-100 rounded-3xl bg-surface px-5 shadow-sm ring-1 ring-slate-200">
          {my.shifts.map((s) => (
            <li key={s.id} className="flex flex-wrap items-center gap-x-6 gap-y-1 py-4 text-lg">
              <span className="w-32 font-bold">{dmy(s.work_date)}</span>
              <span className="tabular-nums">{hhmm(s.started_at, tz)} – {hhmm(s.ended_at, tz)}</span>
              <span className="min-w-0 flex-1 truncate text-slate-600">{s.projects}</span>
              {s.break_minutes > 0 && <span className="text-slate-600">prestávka {hm(s.break_minutes)}</span>}
              <span className={cx("font-bold", s.issue && "text-warn-600")}>{s.issue ? ISSUE_LABEL[s.issue] : s.status === "open" ? "prebieha" : hm(s.minutes)}</span>
            </li>
          ))}
        </ul>
      )}
      <p className="text-lg text-slate-600">Ak niečo nesedí, povedzte to vedúcemu stavby. Opravu zapíše s dôvodom.</p>
    </Screen>
  );
}

function ProjectList({ state, except, onPick }: { state: PanelState; except: (string | null)[]; onPick: (id: string) => void }) {
  const list = state.projects.filter((x) => !except.includes(x.id));
  if (!list.length) return <Note>Firma nemá inú otvorenú stavbu.</Note>;
  return (
    <ul className="grid gap-4 landscape:grid-cols-2">
      {list.map((x) => (
        <li key={x.id}><button type="button" onClick={() => onPick(x.id)} className="w-full rounded-3xl bg-surface p-5 text-left shadow-sm ring-1 ring-slate-200 active:bg-accent-50">
          <span className="block text-xl font-bold">{x.name}</span>
          <span className="mt-1 block text-lg text-slate-600">{[x.number, x.address, x.manager && `vedie ${x.manager}`].filter(Boolean).join(" · ")}</span></button></li>
      ))}
    </ul>
  );
}
export function TransferNow(p: Props & { busy: boolean; onPick: (id: string) => void }) {
  const [to, setTo] = useState<string | null>(null);
  const target = p.state.projects.find((x) => x.id === to);
  return (
    <Screen title={target ? "Potvrďte presun" : "Kam idete?"} onBack={() => (target ? setTo(null) : p.back())}>
      {!target ? <ProjectList state={p.state} except={[p.person.employee.project_id]} onPick={setTo} /> : (
        <div className="flex flex-col gap-5 rounded-3xl bg-surface p-6 shadow-sm ring-1 ring-slate-200">
          <p className="text-2xl">Od tejto chvíle sa vám hodiny počítajú na stavbu: <b>{target.name}</b>. Na novej stavbe už príchod nezapisujte.</p>
          <div className="flex flex-wrap gap-4"><BigButton tone="primary" disabled={p.busy} onClick={() => p.onPick(target.id)}>Potvrdiť presun</BigButton><BigButton tone="plain" onClick={p.back}>Zrušiť</BigButton></div>
        </div>
      )}
    </Screen>
  );
}
export function TransferForm(p: Props) {
  const [to, setTo] = useState<string | null>(null);
  const [until, setUntil] = useState(false);
  const [reason, setReason] = useState("");
  const [id] = useState(() => crypto.randomUUID());
  const r = useRange();
  const { busy, error, run } = useAction(p);
  const target = p.state.projects.find((x) => x.id === to);
  return (
    <Screen title={target ? `Preloženie: ${target.name}` : "Na ktorú stavbu chcete ísť?"} onBack={() => (target ? setTo(null) : p.back())}>
      {!target ? <ProjectList state={p.state} except={[]} onPick={setTo} /> : (
        <div className="grid gap-5 landscape:grid-cols-[3fr_2fr]">
          <Calendar from={r.from} to={until ? r.to : null} min={todayIn(p.state.timezone)} onPick={r.pick} />
          <div className="flex flex-col gap-4">
            <p className="text-xl">{r.from ? <b>Od {dmy(r.from)}{until && r.to && ` do ${dmy(r.to)}`}</b> : "Ťuknite na prvý deň na novej stavbe."}</p>
            <label className="flex min-h-12 items-center gap-3 text-lg"><input type="checkbox" checked={until} onChange={(e) => setUntil(e.target.checked)} className="h-7 w-7" />Iba na určitý čas (vyberte aj posledný deň)</label>
            <label className="flex flex-col gap-2 text-lg font-semibold">Dôvod (nepovinný)<input value={reason} onChange={(e) => setReason(e.target.value)} maxLength={500} className={panelInput} /></label>
            {error && <Note tone="bad">{error}</Note>}
            <BigButton tone="primary" disabled={busy || !r.from || (until && !r.to)} onClick={() => run({
              action: "transfer", id, to_project_id: to, starts_on: r.from, ends_on: until ? r.to : undefined, reason: reason.trim() || undefined,
            }, () => p.sent("Žiadosť odoslaná", "Rozhodne o nej vedúci cieľovej stavby."))}>{busy ? "Odosielam…" : "Odoslať žiadosť"}</BigButton>
          </div>
        </div>
      )}
    </Screen>
  );
}

export function ChangePin(p: Props) {
  const [first, setFirst] = useState<string | null>(null);
  const { busy, error, run, setError } = useAction(p);
  return <PinPad key={first ? 2 : 1} title={first ? "Zopakujte nový PIN" : "Zvoľte si nový PIN"} busy={busy} message={error} onBack={p.back} onEnter={(pin) => {
    if (!first) { setError(null); setFirst(pin); return; }
    if (pin !== first) { setFirst(null); setError("PIN kódy sa nezhodujú. Začnite znova."); return; }
    void run({ action: "pin", new_pin: pin }, () => p.sent("PIN je zmenený", "Odteraz používajte nový PIN.")).then(() => setFirst(null));
  }} />;
}

export function Info({ state, queue, onBack }: { state: PanelState; queue: Queued[]; onBack: () => void }) {
  const [canCache, setCanCache] = useState<boolean | null>(null);
  useEffect(() => { ("caches" in window ? caches.open("acm-panel-v1").then((c) => c.match("/panel")).then((x) => !!x) : Promise.resolve(false)).then(setCanCache).catch(() => setCanCache(false)); }, []);
  const name = (id: string) => { const e = state.employees.find((x) => x.id === id); return e ? `${e.last_name} ${e.first_name}` : "Pracovník"; };
  return (
    <Screen title="Ochrana údajov a tablet" onBack={onBack}>
      <section className="flex flex-col gap-3 rounded-3xl bg-surface p-6 text-lg shadow-sm ring-1 ring-slate-200">
        <h2 className="text-xl font-bold">Čo tablet zaznamenáva</h2>
        <p>Vaše meno, čas príchodu, odchodu, prestávok a presunu, stavbu a to, či sa potvrdil PIN. Údaje vidí vedúci stavby, HR a účtovník vašej firmy. Váš PIN si môže zobraziť iba vlastník firmy a každé zobrazenie sa zapíše.</p>
        <p>{state.photo ? `Pri príchode a odchode tablet odfotí tvár. Účel: ${state.photo_purpose}. Fotka sa po ${state.photo_retention_days} dňoch sama zmaže a každé jej zobrazenie sa zapíše. Tvár sa automaticky nerozpoznáva.` : "Tablet nefotí."}</p>
        {state.privacy_notice && <p className="whitespace-pre-line">{state.privacy_notice}</p>}
      </section>
      <section className="flex flex-col gap-2 rounded-3xl bg-surface p-6 text-lg shadow-sm ring-1 ring-slate-200">
        <h2 className="text-xl font-bold">Tento tablet</h2>
        <p>{state.device_name} · {state.project.name}</p>
        <p>Práca bez signálu: {canCache === null ? "zisťujem…" : canCache ? "pripravená" : "zatiaľ nepripravená, nechajte panel otvorený s pripojením"}</p>
        <p>Neodoslané záznamy: {queue.length}</p>
        <ul>{queue.map((q) => <li key={q.id} className={cx("py-1", q.error && "text-crit-600")}>{name(q.body.employee_id)} · {KIND_LABEL[q.body.kind]} · {dmy(q.body.occurred_at)} {hhmm(q.body.occurred_at, state.timezone)}{q.error && ` · ${q.error}`}</li>)}</ul>
        <p className="text-base text-slate-500">Tablet sa odpája alebo presúva na inú stavbu v aplikácii: Dochádzka → Tablety.</p>
      </section>
    </Screen>
  );
}
