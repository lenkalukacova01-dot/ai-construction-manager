"use client";
import { useActionState, useState } from "react";
import { addPortalChange, addPortalDocument, addPortalPhotos, createPortalLink, savePortal } from "@/app/(app)/portal-actions";
import { formatDate } from "@/lib/i18n";
import { DOC_CATEGORY_LABEL } from "@/lib/types-economy";
import type { Portal } from "@/lib/types-portal";
import { FormMessage } from "./form-message";
import { PlainForm } from "./plain-form";
import { SendPanel } from "./send-panel";
import { SubmitButton } from "./submit-button";
import { Button, Field, Input, Select, Textarea } from "./ui";

/** Úvodná správa, kontakt a podrobnosť harmonogramu. */
export function PortalSettingsForm({ projectId, s }: { projectId: string; s: Portal["settings"] }) {
  return (
    <PlainForm action={savePortal} hidden={{ project_id: projectId, version: s.version }} submit="Uložiť">
      {(e) => <>
        <Field label="Správa pre investora" name="message" error={e.message} hint="Zobrazí sa hore v portáli, napríklad čo sa deje tento týždeň.">
          <Textarea name="message" maxLength={2000} rows={3} defaultValue={s.message ?? ""} /></Field>
        <Field label="Harmonogram" name="detail">
          <Select name="detail" defaultValue={s.show_activities ? "all" : "milestones"}>
            <option value="all">Etapy, činnosti a míľniky</option><option value="milestones">Iba etapy a míľniky</option></Select></Field>
        <div className="grid gap-3 sm:grid-cols-3">
          <Field label="Kontaktná osoba" name="contact_name" error={e.contact_name}><Input name="contact_name" maxLength={200} defaultValue={s.contact_name ?? ""} /></Field>
          <Field label="Telefón" name="contact_phone" error={e.contact_phone}><Input name="contact_phone" type="tel" maxLength={30} defaultValue={s.contact_phone ?? ""} /></Field>
          <Field label="E-mail" name="contact_email" error={e.contact_email}><Input name="contact_email" type="email" maxLength={254} defaultValue={s.contact_email ?? ""} /></Field>
        </div>
      </>}
    </PlainForm>
  );
}

/** Výber fotiek z denníka. Do portálu ide iba to, čo človek označí. */
export function PortalPhotoPicker({ projectId, photos }: { projectId: string; photos: Portal["more_photos"] }) {
  const [state, action] = useActionState(addPortalPhotos, undefined);
  const [open, setOpen] = useState(false);
  if (photos.length === 0) return <p className="text-sm text-slate-500">V denníku nie sú ďalšie fotky.</p>;
  if (!open) return <Button type="button" variant="secondary" onClick={() => setOpen(true)}>Vybrať fotky z denníka</Button>;
  return (
    <form action={action} className="flex flex-col gap-3">
      <input type="hidden" name="project_id" value={projectId} />
      <ul className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {photos.map((p) => (
          <li key={p.id}>
            <label className="flex flex-col gap-1 rounded-lg border border-slate-200 p-1 text-xs has-checked:border-accent-600 has-checked:bg-accent-50">
              {/* eslint-disable-next-line @next/next/no-img-element -- krátkodobý podpísaný odkaz */}
              {p.url && <img src={p.url} alt="" loading="lazy" className="aspect-[4/3] w-full rounded object-cover" />}
              <span className="flex min-h-9 items-start gap-2 p-1"><input type="checkbox" name="photo_id" value={p.id} className="size-4 shrink-0" />
                <span className="min-w-0 [overflow-wrap:anywhere]">{p.caption ?? "Bez popisu"}<span className="block text-slate-500">{formatDate(p.taken_on)}</span></span></span>
            </label>
          </li>
        ))}
      </ul>
      <FormMessage state={state} />
      <div className="flex gap-2"><SubmitButton pendingText="Pridávam…">Pridať označené</SubmitButton><Button type="button" variant="ghost" onClick={() => setOpen(false)}>Zavrieť</Button></div>
    </form>
  );
}

export function PortalDocumentForm({ projectId, documents }: { projectId: string; documents: Portal["more_documents"] }) {
  const [state, action] = useActionState(addPortalDocument, undefined);
  if (documents.length === 0) return <p className="text-sm text-slate-500">Ďalšie dokumenty na výber nie sú.</p>;
  return (
    <form action={action} className="flex flex-col gap-3">
      <input type="hidden" name="project_id" value={projectId} />
      <Field label="Pridať dokument" name="document_id">
        <Select name="document_id">{documents.map((d) => <option key={d.id} value={d.id}>{DOC_CATEGORY_LABEL[d.category]}: {d.title}</option>)}</Select></Field>
      <div><SubmitButton variant="secondary" pendingText="Pridávam…">Pridať</SubmitButton></div>
      {state && !state.ok && <FormMessage state={state} />}
    </form>
  );
}

export function PortalChangeForm({ projectId, changes }: { projectId: string; changes: Portal["more_changes"] }) {
  const [state, action] = useActionState(addPortalChange, undefined);
  if (changes.length === 0) return null;
  return (
    <form action={action} className="flex flex-col gap-3">
      <input type="hidden" name="project_id" value={projectId} />
      <Field label="Dať na podpis" name="change_id" hint="Na výber sú zmenové listy schválené vo firme.">
        <Select name="change_id">{changes.map((c) => <option key={c.id} value={c.id}>{c.code} {c.title}</option>)}</Select></Field>
      <div><SubmitButton variant="secondary" pendingText="Pridávam…">Dať do portálu</SubmitButton></div>
      {state && !state.ok && <FormMessage state={state} />}
    </form>
  );
}

export function PortalLinkForm({ projectId, canSign }: { projectId: string; canSign: boolean }) {
  const [state, action] = useActionState(createPortalLink, undefined);
  const [copied, setCopied] = useState<string>();
  const url = state?.token && typeof window !== "undefined" ? `${window.location.origin}/share/portal/${state.token}` : null;
  return (
    <div className="flex flex-col gap-4">
      {url && state?.linkId && (
        <div className="flex flex-col gap-3 rounded-lg border border-accent-600 bg-accent-50 p-3">
          <FormMessage state={state} />
          <div className="flex gap-2">
            <Input readOnly aria-label="Odkaz na portál" value={url} onFocus={(e) => e.currentTarget.select()} />
            <Button type="button" variant="secondary" onClick={() => navigator.clipboard.writeText(url).then(() => setCopied(url), () => undefined)}>{copied === url ? "Skopírované" : "Kopírovať"}</Button>
          </div>
          <a href={url} target="_blank" rel="noreferrer" className="text-sm text-accent-700 underline">Pozrieť, čo investor uvidí</a>
          <SendPanel key={state.linkId} kind="portal_link" subjectId={state.linkId} token={state.token} openLabel="Poslať odkaz" />
        </div>
      )}
      <form action={action} className="flex flex-col gap-3">
        <input type="hidden" name="project_id" value={projectId} />
        <Field label="Pre koho" name="label" error={state?.errors?.label} hint="napr. Investor, technický dozor. Každému vytvorte vlastný odkaz."><Input name="label" required minLength={2} maxLength={120} /></Field>
        <Field label="Platnosť" name="valid_days">
          <Select name="valid_days" defaultValue="365"><option value="90">3 mesiace</option><option value="365">1 rok</option><option value="730">2 roky</option></Select></Field>
        {canSign && <label className="flex min-h-11 items-center gap-2 text-sm"><input type="checkbox" name="can_sign" className="size-4" /> Vidí zmenové listy s cenou a môže ich podpísať</label>}
        <p className="text-xs text-slate-500">Kto má odkaz, portál otvorí bez prihlásenia, kým odkaz nezrušíte.</p>
        <div><SubmitButton pendingText="Vytváram…">Vytvoriť odkaz</SubmitButton></div>
        {state && !state.ok && <FormMessage state={state} />}
      </form>
    </div>
  );
}
