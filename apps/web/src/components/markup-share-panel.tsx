"use client";
import { useState } from "react";
import { createMarkupShare, revokeMarkupShare } from "@/app/(app)/markup-actions";
import { formatDateTime } from "@/lib/i18n";
import type { MarkupShare, MarkupShareCreated } from "@/lib/types-markup";
import { useDrawingPage } from "./drawing-file";
import { Alert, Badge, Button, Field, Input, Select, Textarea } from "./ui";

/** Zdieľanie výkresu so značkami: odkaz (aj pre sociálne siete cez systémové zdieľanie), e-mail na adresy a upozornenie kolegom. */
export function MarkupSharePanel({ versionId, page: initialPage, pageCount, members, shares: initial, canShare }: {
  versionId: string; page: number; pageCount: number; members: { user_id: string; name: string }[]; shares: MarkupShare[]; canShare: boolean;
}) {
  const page = useDrawingPage(initialPage);
  const [shares, setShares] = useState(initial);
  const [created, setCreated] = useState<{ url: string; label: string; emailed: number; skipped: number } | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);

  async function submit(fd: FormData) {
    setBusy(true);
    setMsg(null);
    setCopied(false);
    const emails = String(fd.get("emails") ?? "").split(/[\s,;]+/).map((e) => e.trim()).filter(Boolean);
    const r = await createMarkupShare(versionId, {
      label: String(fd.get("label") ?? "").trim(), valid_days: Number(fd.get("valid_days") ?? 7),
      page: fd.get("only_page") === "on" ? page : null, message: String(fd.get("message") ?? "").trim() || null,
      emails, user_ids: fd.getAll("users").map(String),
    });
    setBusy(false);
    if (!r.ok) return setMsg(r.message);
    const s: MarkupShareCreated = r.data;
    setCreated({ url: `${window.location.origin}${s.path}`, label: s.label, emailed: s.emailed, skipped: s.skipped });
    const row: MarkupShare = {
      id: s.id, version_id: s.version_id, version_no: s.version_no, page: s.page, label: s.label, message: s.message, recipients: s.recipients,
      expires_at: s.expires_at, revoked_at: s.revoked_at, access_count: s.access_count, last_accessed_at: s.last_accessed_at,
      created_at: s.created_at, created_by_name: s.created_by_name, active: s.active,
    };
    setShares((all) => [row, ...all]);
  }

  async function revoke(id: string) {
    if (!window.confirm("Zrušiť odkaz? Kto ho dostal, výkres už neotvorí.")) return;
    const r = await revokeMarkupShare(id);
    if (!r.ok) return setMsg(r.message);
    setShares((all) => all.map((x) => (x.id === id ? r.data : x)));
  }

  async function nativeShare(url: string, label: string) {
    try {
      await navigator.share({ title: `Výkres so značkami – ${label}`, url });
    } catch { /* používateľ zdieľanie zrušil */ }
  }

  const enc = encodeURIComponent;
  return (
    <section className="flex flex-col gap-3 rounded-xl border border-slate-200 bg-surface p-4 text-sm">
      <h2 className="font-semibold">Poslať odkaz na výkres</h2>
      <p className="text-xs text-slate-500">Príjemca otvorí výkres s nákresom bez prihlásenia a stiahne si ho ako PDF, JPG alebo PNG.</p>
      {msg && <Alert tone="crit">{msg}</Alert>}
      {created && (
        <div className="flex flex-col gap-2 rounded-lg border border-accent-600 bg-accent-50 p-3">
          <label htmlFor="markup_share_url" className="font-semibold">Odkaz na výkres</label>
          <div className="flex gap-2">
            <Input id="markup_share_url" readOnly value={created.url} onFocus={(e) => e.currentTarget.select()} />
            <Button type="button" variant="secondary" onClick={async () => { await navigator.clipboard.writeText(created.url); setCopied(true); }}>{copied ? "Skopírované" : "Kopírovať"}</Button>
          </div>
          <div className="flex flex-wrap gap-2">
            {typeof navigator !== "undefined" && "share" in navigator && (
              <Button type="button" onClick={() => nativeShare(created.url, created.label)}>Zdieľať…</Button>
            )}
            <a className="rounded-lg border border-slate-300 bg-surface px-3 py-2" target="_blank" rel="noreferrer" href={`https://wa.me/?text=${enc(created.url)}`}>WhatsApp</a>
            <a className="rounded-lg border border-slate-300 bg-surface px-3 py-2" target="_blank" rel="noreferrer" href={`https://www.facebook.com/sharer/sharer.php?u=${enc(created.url)}`}>Facebook</a>
            <a className="rounded-lg border border-slate-300 bg-surface px-3 py-2" target="_blank" rel="noreferrer" href={`https://www.linkedin.com/sharing/share-offsite/?url=${enc(created.url)}`}>LinkedIn</a>
            <a className="rounded-lg border border-slate-300 bg-surface px-3 py-2" href={`mailto:?subject=${enc(`Výkres so značkami – ${created.label}`)}&body=${enc(created.url)}`}>Vlastný e-mail</a>
          </div>
          <p className="text-xs text-slate-600">
            E-mailom odoslané: {created.emailed}{created.skipped ? `, vynechaní kolegovia bez prístupu k výkresu: ${created.skipped}` : ""}.
            Kto má odkaz, uvidí výkres bez prihlásenia. Na sociálnych sieťach ho zdieľajte iba vtedy, ak výkres nie je dôverný.
          </p>
        </div>
      )}
      {canShare ? (
        <form className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); void submit(new FormData(e.currentTarget)); }}>
          <Field label="Pre koho" name="label" hint="napr. Statik, technický dozor"><Input name="label" required minLength={2} maxLength={120} /></Field>
          <Field label="E-mailové adresy (aj mimo firmy)" name="emails" hint="oddeľte čiarkou, najviac 20"><Input name="emails" placeholder="statik@firma.sk, tdi@firma.sk" /></Field>
          {members.length > 0 && (
            <fieldset className="flex flex-col gap-1">
              <legend className="mb-1 font-medium">Upozorniť kolegov v aplikácii</legend>
              <div className="flex max-h-32 flex-col gap-1 overflow-auto">
                {members.map((m) => <label key={m.user_id} className="flex items-center gap-2"><input type="checkbox" name="users" value={m.user_id} /> {m.name}</label>)}
              </div>
            </fieldset>
          )}
          <Field label="Správa" name="message"><Textarea name="message" rows={2} maxLength={1000} /></Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="Platnosť" name="valid_days">
              <Select name="valid_days" defaultValue="7"><option value="1">1 deň</option><option value="7">7 dní</option><option value="14">14 dní</option><option value="30">30 dní</option></Select>
            </Field>
            {pageCount > 1 && <label className="mt-6 flex items-center gap-2"><input type="checkbox" name="only_page" /> iba strana {page}</label>}
          </div>
          <Button type="submit" disabled={busy} aria-busy={busy}>{busy ? "Vytváram…" : "Vytvoriť odkaz a odoslať"}</Button>
        </form>
      ) : (
        <p className="text-slate-500">Zdieľať výkresy mimo firmy môže stavbyvedúci, projektový manažér alebo majiteľ.</p>
      )}
      {shares.length > 0 && (
        <div className="border-t border-slate-100 pt-3">
          <h3 className="mb-2 font-medium">Vytvorené odkazy</h3>
          <ul className="flex flex-col gap-2">
            {shares.map((s) => (
              <li key={s.id} className="flex items-start justify-between gap-2">
                <div>
                  <p>{s.label} {s.active ? <Badge tone="ok">platí</Badge> : <Badge>{s.revoked_at ? "zrušený" : "vypršal"}</Badge>}</p>
                  <p className="text-xs text-slate-500">v{s.version_no}{s.page ? `, strana ${s.page}` : ""} · do {formatDateTime(s.expires_at)} · otvorený {s.access_count}×</p>
                </div>
                {s.active && canShare && <Button type="button" variant="secondary" onClick={() => revoke(s.id)}>Zrušiť</Button>}
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
