"use client";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { Mic, Square, Trash2 } from "lucide-react";
import { dictationTarget, proposeDictation, saveDictation, transcribeDictation } from "@/app/(app)/diary-voice-actions";
import { canRecognize, canRecord, startRecognition, startRecorder } from "@/lib/dictation";
import { PRIORITIES, PRIORITY_LABEL, WEATHER, WEATHER_LABEL } from "@/lib/types-diary";
import type { VoiceInfo, VoiceLanguage, VoiceProposal, VoiceTarget } from "@/lib/types-diary-voice";
import { Alert, Button, Field, Input, Select, Textarea, cx } from "./ui";

type Person = { user_id: string; full_name: string };
type Phase = "idle" | "starting" | "listening" | "transcribing" | "proposing" | "saving";
type TaskRow = { key: number; title: string; due_date: string; priority: string; assignee_id: string };
type MaterialRow = { key: number; name: string; quantity: string; unit: string; needed_on: string; assignee_id: string };
type Draft = { text: Record<(typeof TEXTS)[number][0], string>; workers: string; weather: string; min: string; max: string; tasks: TaskRow[]; materials: MaterialRow[] };

const TEXTS = [["work_description", "Vykonané práce"], ["materials", "Materiál a dodávky"], ["machinery", "Mechanizmy"],
  ["inspections", "Kontroly a zápisy dozoru"], ["events", "Udalosti, prekážky, úrazy"]] as const;
const LANG = { sk: { label: "Slovensky", code: "sk-SK" }, uk: { label: "Українською", code: "uk-UA" } } as const;
const SAY = {
  sk: { start: "Začať diktovať", stop: "Hotovo", hint: "Povedzte napríklad: „Dnes šiesti ľudia, hotová výstuž, chýba betón.“" },
  uk: { start: "Почати диктувати", stop: "Готово", hint: "Скажіть, наприклад: «Сьогодні шість людей, арматура готова, бракує бетону». Запис у щоденнику буде словацькою." },
} as const;
const MIC_ERROR = "Mikrofón nie je dostupný. Povoľte ho pre túto stránku v nastavení prehliadača, alebo text napíšte.";
const dec = (v: string | null) => (v === null ? "" : String(Number(v)).replace(".", ","));
const num = (v: string) => v.replace(/[\s\u00a0]/g, "").replace(",", ".") || null;
const orNull = (v: string) => v.trim() || null;

let rowKey = 0;
function toDraft(p: VoiceProposal): Draft {
  return {
    text: Object.fromEntries(TEXTS.map(([k]) => [k, p[k] ?? ""])) as Draft["text"],
    workers: p.workers_count?.toString() ?? "", weather: p.weather ?? "", min: dec(p.temperature_min), max: dec(p.temperature_max),
    tasks: p.tasks.map((t) => ({ key: ++rowKey, title: t.title, due_date: t.due_date ?? "", priority: t.priority, assignee_id: "" })),
    materials: p.material_requests.map((m) => ({ key: ++rowKey, name: m.name, quantity: dec(m.quantity), unit: m.unit ?? "", needed_on: m.needed_on ?? "", assignee_id: "" })),
  };
}

/** Diktovanie denníka: reč → text (dá sa opraviť) → návrh zápisu, úloh a materiálu → uloženie po potvrdení. */
export function DiaryVoice({ projectId, info, people, visible }: { projectId: string; info: VoiceInfo; people: Person[]; visible: boolean }) {
  const today = new Date().toISOString().slice(0, 10);
  const [lang, setLang] = useState<VoiceLanguage>("sk");
  const [phase, setPhase] = useState<Phase>("idle");
  const [day, setDay] = useState(today);
  const [transcript, setTranscript] = useState("");
  const [interim, setInterim] = useState("");
  const [seconds, setSeconds] = useState(0);
  const [failed, setFailed] = useState<{ wav: Blob; lang: VoiceLanguage } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [proposal, setProposal] = useState<VoiceProposal | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [target, setTarget] = useState<VoiceTarget | null>(null);
  const [saved, setSaved] = useState<{ entryId: string; mode: string; tasks: number } | null>(null);
  const session = useRef<{ stop: () => void; cancel: () => void } | null>(null);
  const server = info.transcription === "server";
  const busy = phase !== "idle";

  useEffect(() => () => session.current?.cancel(), []);
  useEffect(() => {
    if (!visible) session.current?.stop();
  }, [visible]);
  useEffect(() => {
    if (phase !== "listening") return;
    const t = setInterval(() => setSeconds((s) => s + 1), 1000);
    return () => clearInterval(t);
  }, [phase]);
  useEffect(() => {
    if (server && phase === "listening" && seconds >= info.max_seconds) session.current?.stop();
  }, [server, phase, seconds, info.max_seconds]);

  const append = (t: string) => setTranscript((x) => (x.trim() ? x.trimEnd() + (/[.!?]$/.test(x.trimEnd()) ? " " : ". ") : "") + t);

  async function transcribe(wav: Blob, l: VoiceLanguage) {
    setPhase("transcribing");
    setError(null);
    const fd = new FormData();
    fd.set("language", l);
    fd.set("file", wav, "diktat.wav");
    const r = await transcribeDictation(projectId, fd).catch(() => ({ ok: false as const, message: "Nahrávku sa nepodarilo odoslať. Skontrolujte signál.", status: 0 }));
    setPhase("idle");
    if (r.ok) { setFailed(null); append(r.data.text); return; }
    // Nahrávka bez reči sa nedá opraviť opakovaním, pri výpadku áno.
    setFailed(r.status === 422 ? null : { wav, lang: l });
    setError(r.message);
  }

  async function start() {
    setError(null); setSaved(null); setSeconds(0);
    if (server ? !canRecord() : !canRecognize()) {
      return setError("Tento prehliadač nevie diktovať. Použite Chrome alebo Safari, alebo mikrofón na klávesnici telefónu priamo v textovom poli.");
    }
    setPhase("starting");
    try {
      if (server) {
        const rec = await startRecorder();
        let done = false;
        session.current = {
          cancel: () => { done = true; rec.cancel(); },
          stop: () => {
            if (done) return;
            done = true;
            session.current = null;
            setPhase("transcribing");
            rec.stop().then((wav) => transcribe(wav, lang), () => { setPhase("idle"); setError("Nahrávku sa nepodarilo spracovať. Skúste to znova."); });
          },
        };
      } else {
        session.current = startRecognition(LANG[lang].code, {
          final: append, interim: setInterim,
          end: (e) => {
            session.current = null;
            setPhase("idle");
            if (e === "network") setError("Rozpoznávanie reči potrebuje internet. Skontrolujte signál, doterajší text zostal.");
            else if (e === "language-not-supported") setError("Tento prehliadač nevie rozpoznať zvolený jazyk.");
            else if (e) setError(MIC_ERROR);
          },
        });
      }
      setPhase("listening");
    } catch {
      setPhase("idle");
      setError(MIC_ERROR);
    }
  }

  async function loadTarget(d: string) {
    const r = await dictationTarget(projectId, d).catch(() => null);
    setTarget(r?.ok ? r.data : null);
    if (!r?.ok) setError(r?.message ?? "Nepodarilo sa overiť denník za tento deň. Skontrolujte signál.");
    return !!r?.ok;
  }

  async function propose() {
    setPhase("proposing"); setError(null);
    const r = await proposeDictation(projectId, { text: transcript, language: lang, entry_date: day })
      .catch(() => ({ ok: false as const, message: "Server je nedostupný. Skontrolujte signál, text zostal v okne." }));
    if (r.ok) {
      if (await loadTarget(day)) { setProposal(r.data); setDraft(toDraft(r.data)); }
    } else setError(r.message);
    setPhase("idle");
  }

  async function save() {
    if (!draft || !target) return;
    setPhase("saving"); setError(null);
    const r = await saveDictation(projectId, {
      entry_date: day, mode: target.mode, version: target.version,
      work_description: orNull(draft.text.work_description), materials: orNull(draft.text.materials), machinery: orNull(draft.text.machinery),
      inspections: orNull(draft.text.inspections), events: orNull(draft.text.events),
      workers_count: draft.workers === "" ? null : Number(draft.workers), weather: draft.weather || null,
      temperature_min: num(draft.min), temperature_max: num(draft.max),
      tasks: draft.tasks.map((t) => ({ title: t.title.trim(), due_date: t.due_date || null, priority: t.priority, assignee_id: t.assignee_id || null })),
      material_requests: draft.materials.map((m) => ({ name: m.name.trim(), quantity: num(m.quantity), unit: orNull(m.unit), needed_on: m.needed_on || null, assignee_id: m.assignee_id || null })),
    }).catch(() => ({ ok: false as const, status: 0, message: "Uloženie sa nepotvrdilo. Skontrolujte signál a pred ďalším pokusom aj zoznam záznamov." }));
    if (r.ok) {
      setSaved({ entryId: r.data.entry_id, mode: r.data.mode, tasks: r.data.tasks_created });
      setDraft(null); setProposal(null); setTranscript(""); setTarget(null);
    } else {
      if (r.status === 409) await loadTarget(day);
      setError(r.message);
    }
    setPhase("idle");
  }

  const patch = (p: Partial<Draft>) => setDraft((d) => (d ? { ...d, ...p } : d));
  const setTask = (key: number, p: Partial<TaskRow>) => setDraft((d) => (d ? { ...d, tasks: d.tasks.map((t) => (t.key === key ? { ...t, ...p } : t)) } : d));
  const setMaterial = (key: number, p: Partial<MaterialRow>) => setDraft((d) => (d ? { ...d, materials: d.materials.map((m) => (m.key === key ? { ...m, ...p } : m)) } : d));
  const assignee = (value: string, onChange: (v: string) => void, label: string) => (
    <Select id="" aria-label={label} value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">— nepridelené —</option>
      {people.map((p) => <option key={p.user_id} value={p.user_id}>{p.full_name}</option>)}
    </Select>
  );

  if (draft) {
    const count = draft.tasks.length + draft.materials.length;
    return (
      <form className="flex flex-col gap-4" onSubmit={(e) => { e.preventDefault(); void save(); }}>
        <Alert tone="info">Toto je návrh. Skontrolujte ho a opravte, do denníka sa zapíše až po uložení.</Alert>
        {proposal?.message && <Alert tone="warn">{proposal.message}</Alert>}
        {proposal?.warnings.map((w) => <Alert key={w} tone="warn">{w}</Alert>)}
        <details className="rounded-lg bg-slate-50 px-4 py-2 text-sm">
          <summary className="cursor-pointer font-medium text-slate-700">Čo ste nadiktovali</summary>
          <p className="mt-2 whitespace-pre-line text-slate-700" lang={lang}>{transcript}</p>
        </details>
        <div className="grid gap-3 sm:grid-cols-4">
          <Field label="Dátum" name="v_date">
            <Input id="v_date" type="date" required max={today} value={day} disabled={busy} onChange={(e) => { setDay(e.target.value); setTarget(null); if (e.target.value) { setError(null); void loadTarget(e.target.value); } }} />
          </Field>
          <Field label="Počasie" name="v_weather">
            <Select id="v_weather" value={draft.weather} onChange={(e) => patch({ weather: e.target.value })}>
              <option value="">—</option>{WEATHER.map((w) => <option key={w} value={w}>{WEATHER_LABEL[w]}</option>)}
            </Select>
          </Field>
          <Field label="Teplota min / max °C" name="v_min">
            <div className="flex gap-2">
              <Input id="v_min" inputMode="decimal" placeholder="min" value={draft.min} onChange={(e) => patch({ min: e.target.value })} />
              <Input id="v_max" inputMode="decimal" placeholder="max" aria-label="Maximálna teplota" value={draft.max} onChange={(e) => patch({ max: e.target.value })} />
            </div>
          </Field>
          <Field label="Počet pracovníkov" name="v_workers">
            <Input id="v_workers" type="number" min={0} max={10000} value={draft.workers} onChange={(e) => patch({ workers: e.target.value })} />
          </Field>
        </div>
        {target?.mode === "append" && (
          <Alert tone="info">Za tento deň už záznam existuje. Text sa pripojí na jeho koniec{target.workers_count !== null && draft.workers !== "" && Number(draft.workers) !== target.workers_count ? ` a počet pracovníkov sa zmení z ${target.workers_count} na ${draft.workers}` : ""}.</Alert>
        )}
        {target?.mode === "addendum" && <Alert tone="warn">Záznam za tento deň je už podpísaný. Text sa zapíše ako doplnok, ktorý sa nedá zmeniť ani zmazať.</Alert>}
        <div className="grid gap-3 md:grid-cols-2">
          {TEXTS.map(([k, label], i) => (
            <div key={k} className={i === 0 ? "md:col-span-2" : undefined}>
              <Field label={label} name={`v_${k}`}>
                <Textarea id={`v_${k}`} required={k === "work_description" && target?.mode === "create"} maxLength={i === 0 ? 10000 : 5000} value={draft.text[k]}
                  onChange={(e) => patch({ text: { ...draft.text, [k]: e.target.value } })} />
              </Field>
            </div>
          ))}
        </div>
        {info.can_create_tasks && (
          <>
            <fieldset className="flex flex-col gap-3">
              <legend className="mb-2 text-sm font-semibold text-slate-900">Chýbajúci materiál ({draft.materials.length})</legend>
              {draft.materials.map((m) => (
                <div key={m.key} className="grid grid-cols-2 gap-2 rounded-lg border border-slate-200 p-3 md:grid-cols-[2fr_90px_80px_150px_1.2fr_44px]">
                  <Input id="" className="col-span-2 md:col-span-1" aria-label="Materiál" required minLength={2} maxLength={120} value={m.name} onChange={(e) => setMaterial(m.key, { name: e.target.value })} />
                  <Input id="" aria-label="Množstvo" placeholder="množstvo" inputMode="decimal" value={m.quantity} onChange={(e) => setMaterial(m.key, { quantity: e.target.value })} />
                  <Input id="" aria-label="Jednotka" placeholder="jedn." maxLength={20} value={m.unit} onChange={(e) => setMaterial(m.key, { unit: e.target.value })} />
                  <Input id="" type="date" aria-label="Potrebné do" value={m.needed_on} onChange={(e) => setMaterial(m.key, { needed_on: e.target.value })} />
                  {assignee(m.assignee_id, (v) => setMaterial(m.key, { assignee_id: v }), "Kto materiál zabezpečí")}
                  <Button type="button" variant="ghost" className="px-0" aria-label={`Odstrániť ${m.name}`} onClick={() => patch({ materials: draft.materials.filter((x) => x.key !== m.key) })}><Trash2 className="h-4 w-4" aria-hidden /></Button>
                </div>
              ))}
              {draft.materials.length < 10 && <div><Button type="button" variant="secondary" onClick={() => patch({ materials: [...draft.materials, { key: ++rowKey, name: "", quantity: "", unit: "", needed_on: "", assignee_id: "" }] })}>Pridať materiál</Button></div>}
            </fieldset>
            <fieldset className="flex flex-col gap-3">
              <legend className="mb-2 text-sm font-semibold text-slate-900">Úlohy ({draft.tasks.length})</legend>
              {draft.tasks.map((t) => (
                <div key={t.key} className="grid grid-cols-2 gap-2 rounded-lg border border-slate-200 p-3 md:grid-cols-[2fr_150px_120px_1.2fr_44px]">
                  <Input id="" className="col-span-2 md:col-span-1" aria-label="Úloha" required minLength={3} maxLength={200} value={t.title} onChange={(e) => setTask(t.key, { title: e.target.value })} />
                  <Input id="" type="date" aria-label="Termín" value={t.due_date} onChange={(e) => setTask(t.key, { due_date: e.target.value })} />
                  <Select id="" aria-label="Priorita" value={t.priority} onChange={(e) => setTask(t.key, { priority: e.target.value })}>{PRIORITIES.map((p) => <option key={p} value={p}>{PRIORITY_LABEL[p]}</option>)}</Select>
                  {assignee(t.assignee_id, (v) => setTask(t.key, { assignee_id: v }), "Riešiteľ")}
                  <Button type="button" variant="ghost" className="px-0" aria-label={`Odstrániť ${t.title}`} onClick={() => patch({ tasks: draft.tasks.filter((x) => x.key !== t.key) })}><Trash2 className="h-4 w-4" aria-hidden /></Button>
                </div>
              ))}
              {draft.tasks.length < 10 && <div><Button type="button" variant="secondary" onClick={() => patch({ tasks: [...draft.tasks, { key: ++rowKey, title: "", due_date: "", priority: "normal", assignee_id: "" }] })}>Pridať úlohu</Button></div>}
            </fieldset>
            <p className="text-xs text-slate-500">Chýbajúci materiál sa zapíše medzi úlohy ako „Objednať materiál“. Objednávka sa sama nevytvorí ani neodošle.</p>
          </>
        )}
        {error && <Alert>{error}</Alert>}
        <div className="flex flex-wrap gap-2">
          <Button type="submit" disabled={busy || !target}>{phase === "saving" ? "Ukladám…" : count ? `Uložiť do denníka a úloh (${count})` : "Uložiť do denníka"}</Button>
          <Button type="button" variant="secondary" disabled={busy} onClick={() => { setDraft(null); setProposal(null); setError(null); }}>Späť k diktátu</Button>
        </div>
      </form>
    );
  }

  const listening = phase === "listening";
  return (
    <div className="flex flex-col gap-4">
      {saved && (
        <Alert tone="ok">
          {saved.mode === "addendum" ? "Doplnok je zapísaný" : saved.mode === "append" ? "Záznam je doplnený" : "Záznam je vytvorený"}{saved.tasks > 0 && `, nové úlohy: ${saved.tasks}`}.{" "}
          <Link className="font-semibold underline" href={`/projects/${projectId}/diary/${saved.entryId}`}>Otvoriť záznam</Link>
        </Alert>
      )}
      {info.languages.length > 1 && (
        <div role="group" aria-label="Jazyk diktovania" className="flex gap-2">
          {info.languages.map((l) => (
            <button key={l} type="button" lang={l} aria-pressed={lang === l} disabled={busy} onClick={() => setLang(l)}
              className={cx("min-h-11 rounded-lg border px-4 text-sm font-semibold", lang === l ? "border-accent-600 bg-accent-50 text-accent-700" : "border-slate-300 text-slate-700 hover:bg-slate-50")}>{LANG[l].label}</button>
          ))}
        </div>
      )}
      <div className="flex flex-col items-start gap-2 sm:flex-row sm:items-center sm:gap-4">
        <Button type="button" lang={lang} variant={listening ? "danger" : "primary"} className="min-h-14 w-full px-6 text-base sm:w-auto" disabled={busy && !listening}
          onClick={() => (listening ? session.current?.stop() : void start())}>
          {listening ? <Square className="h-5 w-5" aria-hidden /> : <Mic className="h-5 w-5" aria-hidden />}
          {listening ? SAY[lang].stop : phase === "transcribing" ? "Prepisujem…" : SAY[lang].start}
        </Button>
        <p className="text-sm text-slate-600" aria-live="polite" lang={lang}>
          {listening ? `● ${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}${server ? ` / ${Math.floor(info.max_seconds / 60)}:${String(info.max_seconds % 60).padStart(2, "0")}` : ""}` : SAY[lang].hint}
        </p>
      </div>
      <Field label="Nadiktovaný text" name="v_transcript" hint="Text môžete opraviť, dopísať alebo pokračovať v diktovaní.">
        <Textarea id="v_transcript" lang={lang} rows={5} maxLength={8000} value={transcript} readOnly={listening} onChange={(e) => setTranscript(e.target.value)} />
      </Field>
      {interim && <p className="text-sm italic text-slate-500">{interim}</p>}
      {error && <Alert>{error}</Alert>}
      <div className="flex flex-wrap gap-2">
        <Button type="button" variant={transcript.trim() && !listening ? "primary" : "secondary"} disabled={busy || transcript.trim().length < 3} onClick={() => void propose()}>
          {phase === "proposing" ? "Pripravujem návrh…" : "Pripraviť zápis"}
        </Button>
        {failed && <Button type="button" variant="secondary" disabled={busy} onClick={() => void transcribe(failed.wav, failed.lang)}>Skúsiť prepis znova</Button>}
      </div>
      <p className="text-xs text-slate-500">
        {server ? `Nahrávku prepíše ${info.provider_label}. ` : "Reč prepisuje váš prehliadač, zvuk pri tom môže poslať svojmu výrobcovi (napr. Google alebo Apple). "}
        {info.ai && !server && `Text rozdelí do kolónok ${info.provider_label}. `}
        Aplikácia nahrávku neukladá.{!info.ai && " Diktovanie po ukrajinsky s prekladom sa sprístupní po zapnutí AI."}
      </p>
    </div>
  );
}
