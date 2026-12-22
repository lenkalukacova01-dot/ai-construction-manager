"use client";
import { startTransition, useActionState, useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import type { FormState } from "@/lib/api";
import {
  addDiaryPhotos, addRevision, completePassportUpload, createAsset, findDiaryPhotos, savePassport, startPassportUpload, updateAsset,
} from "@/app/(app)/passport-actions";
import { formatDate } from "@/lib/i18n";
import { LABEL_FORMATS } from "@/lib/label-formats";
import { ASSET_KIND, FILE_CATEGORY, REVISION_RESULT, type AssetDetail, type AssetSummary, type DiaryPhoto, type Passport, type Revision } from "@/lib/types-passport";
import { uploadDirect } from "./direct-upload";
import { FormMessage } from "./form-message";
import { Alert, Button, cx, Field, Input, Select, Textarea } from "./ui";

function Form({ action, hidden, submit, reset, children }: {
  action: (s: FormState | undefined, fd: FormData) => Promise<FormState>; hidden: Record<string, string | number>; submit: string; reset?: boolean;
  children: (e: Record<string, string>) => ReactNode;
}) {
  const [state, formAction, pending] = useActionState(action, undefined);
  const ref = useRef<HTMLFormElement>(null);
  useEffect(() => { if (state?.ok && reset) ref.current?.reset(); }, [state, reset]);
  // Cez onSubmit, nie action: React by po chybe zo servera vymazal všetky vyplnené polia.
  function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const fd = new FormData(e.currentTarget);
    startTransition(() => formAction(fd));
  }
  return (
    <form ref={ref} onSubmit={onSubmit} className="flex flex-col gap-3">
      {Object.entries(hidden).map(([k, v]) => <input key={k} type="hidden" name={k} value={String(v)} />)}
      {children(state?.errors ?? {})}
      <FormMessage state={state?.errors?._ ? { ...state, message: state.errors._ } : state} />
      <div><Button type="submit" disabled={pending} aria-busy={pending}>{pending ? "Ukladám…" : submit}</Button></div>
    </form>
  );
}

export function PassportForm({ projectId, passport, defaults }: { projectId: string; passport: Passport | null; defaults?: { name: string; address: string | null } }) {
  const p = passport;
  return (
    <Form action={savePassport} hidden={{ project_id: projectId, ...(p ? { version: p.version } : {}) }} submit={p ? "Uložiť" : "Založiť pas budovy"}>
      {(e) => <>
        <Field label="Názov budovy" name="building_name" error={e.building_name}><Input name="building_name" required minLength={2} maxLength={200} defaultValue={p?.building_name ?? defaults?.name} /></Field>
        <Field label="Adresa" name="address" error={e.address}><Input name="address" maxLength={300} defaultValue={(p ? p.address : defaults?.address) ?? ""} /></Field>
        <Field label="Dátum odovzdania" name="handover_date" error={e.handover_date}><Input name="handover_date" type="date" defaultValue={p?.handover_date ?? ""} /></Field>
        <Field label="Text pre správcu budovy" name="intro" error={e.intro}><Textarea name="intro" maxLength={2000} defaultValue={p?.intro ?? ""} placeholder="napr. čo robiť pri poruche mimo pracovného času" /></Field>
        <fieldset className="flex flex-col gap-3 border-t border-slate-100 pt-3">
          <legend className="sr-only">Kontakt na servis</legend>
          <Field label="Kontakt na servis" name="contact_name" error={e.contact_name}><Input name="contact_name" maxLength={200} defaultValue={p?.contact_name ?? ""} placeholder="napr. Servis a reklamácie" /></Field>
          <Field label="Telefón" name="contact_phone" error={e.contact_phone}><Input name="contact_phone" type="tel" pattern="\+?[0-9 ]{6,20}" title="Číslice a medzery, voliteľne + na začiatku" defaultValue={p?.contact_phone ?? ""} /></Field>
          <Field label="E-mail" name="contact_email" error={e.contact_email}><Input name="contact_email" type="email" maxLength={200} defaultValue={p?.contact_email ?? ""} /></Field>
        </fieldset>
      </>}
    </Form>
  );
}

export function AssetForm({ projectId, asset }: { projectId?: string; asset?: AssetDetail }) {
  const a = asset;
  return (
    <Form action={a ? updateAsset : createAsset} hidden={a ? { asset_id: a.id, version: a.version } : { project_id: projectId ?? "" }} submit={a ? "Uložiť údaje" : "Pridať do pasu"}>
      {(e) => <>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Druh" name="kind" error={e.kind}><Select name="kind" defaultValue={a?.kind ?? "boiler"}>{Object.entries(ASSET_KIND).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select></Field>
          <Field label="Názov" name="name" error={e.name}><Input name="name" required minLength={2} maxLength={200} defaultValue={a?.name} placeholder="napr. Plynový kotol" /></Field>
          <Field label="Umiestnenie" name="location" error={e.location}><Input name="location" maxLength={200} defaultValue={a?.location ?? ""} placeholder="napr. Kotolňa, 1. PP" /></Field>
          <Field label="Výrobca" name="manufacturer" error={e.manufacturer}><Input name="manufacturer" maxLength={200} defaultValue={a?.manufacturer ?? ""} /></Field>
          <Field label="Typ / model" name="model" error={e.model}><Input name="model" maxLength={200} defaultValue={a?.model ?? ""} /></Field>
          <Field label="Výrobné číslo" name="serial_number" error={e.serial_number}><Input name="serial_number" maxLength={100} defaultValue={a?.serial_number ?? ""} /></Field>
          <Field label="V prevádzke od" name="installed_on" error={e.installed_on}><Input name="installed_on" type="date" defaultValue={a?.installed_on ?? ""} /></Field>
          <Field label="Záruka do" name="warranty_until" error={e.warranty_until}><Input name="warranty_until" type="date" defaultValue={a?.warranty_until ?? ""} /></Field>
          <Field label="Termín prvej revízie" name="first_revision_due" error={e.first_revision_due} hint="Platí, kým nezapíšete prvú vykonanú revíziu."><Input name="first_revision_due" type="date" defaultValue={a?.first_revision_due ?? ""} /></Field>
          <Field label="Podmienky záruky" name="warranty_note" error={e.warranty_note}><Input name="warranty_note" maxLength={1000} defaultValue={a?.warranty_note ?? ""} placeholder="napr. podmienkou je ročný servis" /></Field>
        </div>
        <Field label="Pokyny na obsluhu a údržbu" name="instructions" error={e.instructions}><Textarea name="instructions" maxLength={4000} defaultValue={a?.instructions ?? ""} /></Field>
        <Field label="Interná poznámka" name="internal_note" error={e.internal_note} hint="Vidí ju iba vaša firma, po naskenovaní kódu sa nezobrazí."><Textarea name="internal_note" maxLength={4000} defaultValue={a?.internal_note ?? ""} /></Field>
      </>}
    </Form>
  );
}

export function RevisionForm({ assetId, today }: { assetId: string; today: string }) {
  return (
    <Form action={addRevision} hidden={{ asset_id: assetId }} submit="Zapísať revíziu" reset>
      {(e) => <>
        <Field label="Čo sa vykonalo" name="title" error={e.title} hint="Pri opakovaní použite rovnaký názov, nový termín tak nahradí starý."><Input name="title" required minLength={2} maxLength={200} list="revision-titles" placeholder="napr. Odborná prehliadka" /></Field>
        <datalist id="revision-titles">{["Odborná prehliadka a skúška", "Revízia elektrickej inštalácie", "Ročný servis", "Kontrola komína", "Tlaková skúška"].map((x) => <option key={x} value={x} />)}</datalist>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Vykonané dňa" name="performed_on" error={e.performed_on}><Input name="performed_on" type="date" required max={today} defaultValue={today} /></Field>
          <Field label="Ďalší termín" name="next_due" error={e.next_due}><Input name="next_due" type="date" min={today} /></Field>
          <Field label="Vykonal (firma alebo technik)" name="performed_by" error={e.performed_by}><Input name="performed_by" maxLength={200} /></Field>
          <Field label="Výsledok" name="result" error={e.result}><Select name="result" defaultValue="ok">{Object.entries(REVISION_RESULT).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select></Field>
        </div>
        <Field label="Poznámka" name="note" error={e.note} hint="Zobrazí sa aj po naskenovaní kódu."><Textarea name="note" maxLength={2000} /></Field>
      </>}
    </Form>
  );
}

const ACCEPT = "image/jpeg,image/png,image/webp,application/pdf";

export function PassportUpload({ assetId, revisions }: { assetId: string; revisions: Revision[] }) {
  const router = useRouter();
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [category, setCategory] = useState("hidden");

  async function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const fd = new FormData(form);
    const files = fd.getAll("files").filter((f): f is File => f instanceof File && f.size > 0);
    if (!files.length) return setMsg({ ok: false, text: "Vyberte aspoň jeden súbor." });
    const meta = { category, caption: String(fd.get("caption") ?? "").trim(), isPublic: fd.get("is_public") === "on", revisionId: String(fd.get("revision_id") ?? "") || null };
    setMsg(null);
    const errors: string[] = [];
    let done = 0;
    for (const [i, file] of files.entries()) {
      setBusy(`Nahrávam ${i + 1}/${files.length}…`);
      const problem = ACCEPT.split(",").includes(file.type) ? await uploadDirect(file, (n, t, s) => startPassportUpload(assetId, meta, n, t, s), completePassportUpload)
        : "povolené sú fotky JPG, PNG, WEBP a súbory PDF.";
      if (problem) errors.push(`${file.name}: ${problem}`); else done++;
    }
    setBusy(null);
    if (done && !errors.length) { form.reset(); setCategory("hidden"); }
    setMsg(errors.length ? { ok: false, text: `Nahraté: ${done}. ${errors.join(" ")}` } : { ok: true, text: `Nahraté súbory: ${done}.` });
    router.refresh();
  }
  return (
    <form onSubmit={onSubmit} className="flex flex-col gap-3">
      <Field label="Fotky alebo PDF (najviac 25 MB)" name="files"><Input name="files" type="file" accept={ACCEPT} multiple required className="py-2" /></Field>
      <Field label="Čo je na súbore" name="category"><Select name="category" value={category} onChange={(e) => setCategory(e.target.value)}>{Object.entries(FILE_CATEGORY).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select></Field>
      {category === "revision" && revisions.length > 0 && (
        <Field label="K revízii" name="revision_id"><Select name="revision_id" defaultValue=""><option value="">nepriradené</option>{revisions.map((r) => <option key={r.id} value={r.id}>{r.title}, {formatDate(r.performed_on)}</option>)}</Select></Field>
      )}
      <Field label="Popis" name="caption"><Input name="caption" maxLength={300} placeholder="napr. stena za kotlom, prívod vody vľavo" /></Field>
      <label className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" name="is_public" defaultChecked className="h-4 w-4" />Zobraziť po naskenovaní QR kódu</label>
      {msg && <Alert tone={msg.ok ? "ok" : "crit"}>{msg.text}</Alert>}
      <div><Button type="submit" disabled={!!busy} aria-busy={!!busy}>{busy ?? "Nahrať"}</Button></div>
    </form>
  );
}

export function DiaryPicker({ assetId }: { assetId: string }) {
  const router = useRouter();
  const [q, setQ] = useState("");
  const [photos, setPhotos] = useState<DiaryPhoto[] | null>(null);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [isPublic, setPublic] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function search(e?: FormEvent) {
    e?.preventDefault();
    setBusy(true);
    const r = await findDiaryPhotos(assetId, q).catch(() => ({ ok: false as const, message: "Fotky sa nepodarilo načítať." }));
    setBusy(false);
    setError(r.ok ? null : r.message);
    if (r.ok) { setPhotos(r.photos); setPicked(new Set()); }
  }
  async function add() {
    setBusy(true);
    const r = await addDiaryPhotos(assetId, [...picked], isPublic).catch(() => ({ ok: false, message: "Fotky sa nepodarilo pridať." }));
    setBusy(false);
    if (!r.ok) return setError(r.message ?? "Fotky sa nepodarilo pridať.");
    setError(null); setPhotos(null); setPicked(new Set());
    router.refresh();
  }
  const toggle = (id: string) => { const n = new Set(picked); if (!n.delete(id)) n.add(id); setPicked(n); };
  return (
    <div className="flex flex-col gap-3">
      <form onSubmit={search} className="flex items-end gap-2">
        <div className="min-w-0 flex-1"><Field label="Hľadať v popise fotky alebo prác" name="diary-q"><Input id="diary-q" type="search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="napr. rozvody" /></Field></div>
        <Button variant="secondary" disabled={busy}>{busy ? "Hľadám…" : "Zobraziť"}</Button>
      </form>
      {error && <Alert>{error}</Alert>}
      {photos && photos.length === 0 && <p className="text-sm text-slate-500">V denníku nie sú ďalšie zodpovedajúce fotky.</p>}
      {photos && photos.length > 0 && <>
        <ul className="grid max-h-96 grid-cols-2 gap-2 overflow-y-auto sm:grid-cols-3">{photos.map((p) => (
          <li key={p.id}><label className={cx("block cursor-pointer overflow-hidden rounded-lg border-2 text-xs", picked.has(p.id) ? "border-accent-600" : "border-slate-200")}>
            <input type="checkbox" className="sr-only" checked={picked.has(p.id)} onChange={() => toggle(p.id)} />
            {/* eslint-disable-next-line @next/next/no-img-element -- krátkodobý podpísaný odkaz úložiska */}
            {p.url && <img src={p.url} alt="" loading="lazy" className="aspect-[4/3] w-full object-cover" />}
            <span className="block p-2"><strong>{formatDate(p.entry_date)}</strong><br />{p.caption ?? p.file_name}</span>
          </label></li>))}</ul>
        <label className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" checked={isPublic} onChange={(e) => setPublic(e.target.checked)} className="h-4 w-4" />Zobraziť po naskenovaní QR kódu</label>
        <div><Button type="button" onClick={add} disabled={busy || !picked.size}>Pridať vybrané ({picked.size})</Button></div>
      </>}
    </div>
  );
}

/** Tlač štítkov: formulár sa odošle bežným POST, prehliadač stiahne PDF. */
export function PassportLabels({ projectId, assets, only }: { projectId: string; assets: Pick<AssetSummary, "id" | "name" | "location">[]; only?: boolean }) {
  const [format, setFormat] = useState(only ? "a4_8" : "a4_24");
  return (
    <form method="post" action={`/passports/labels/${projectId}`} className="flex flex-col gap-3">
      {only ? <input type="hidden" name="asset_ids" value={assets[0].id} /> : (
        <fieldset className="flex max-h-60 flex-col overflow-y-auto text-sm">
          <legend className="mb-1 font-medium text-slate-700">Štítky</legend>
          <label className="flex min-h-9 items-center gap-2"><input type="checkbox" name="building" defaultChecked className="h-4 w-4" />Celá budova (napr. ku vchodu alebo do dokumentácie)</label>
          {assets.map((a) => <label key={a.id} className="flex min-h-9 items-center gap-2"><input type="checkbox" name="asset_ids" value={a.id} defaultChecked className="h-4 w-4" />{a.name}{a.location ? `, ${a.location}` : ""}</label>)}
        </fieldset>
      )}
      <Field label="Formát" name="format"><Select name="format" value={format} onChange={(e) => setFormat(e.target.value)}>{Object.entries(LABEL_FORMATS).map(([k, x]) => <option key={k} value={k}>{x.label}</option>)}</Select></Field>
      {format.startsWith("a4") && <Field label="Vynechať už použité štítky na hárku" name="skip"><Input name="skip" type="number" min={0} max={200} defaultValue={0} /></Field>}
      <div><Button variant="secondary">Stiahnuť štítky (PDF)</Button></div>
    </form>
  );
}
