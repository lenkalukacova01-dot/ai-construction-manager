"use client";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { completePhotoUpload, startPhotoUpload } from "@/app/(app)/diary-actions";
import { Alert, Button, Field, Input } from "./ui";

const MAX = 15 * 1024 * 1024;
const TYPES = ["image/jpeg", "image/png"];

/** Nahratie jednej alebo viacerých fotiek priamo do úložiska; server každú overí. */
export function PhotoUpload({ projectId, entryId, signed }: { projectId: string; entryId: string; signed: boolean }) {
  const router = useRouter();
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  async function onSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const fd = new FormData(form);
    const files = fd.getAll("files").filter((f): f is File => f instanceof File && f.size > 0);
    if (files.length === 0) return setMsg({ ok: false, text: "Vyberte aspoň jednu fotku." });
    const bad = files.find((f) => !TYPES.includes(f.type) || f.size > MAX);
    if (bad) return setMsg({ ok: false, text: `${bad.name}: povolené sú iba JPEG a PNG do 15 MB.` });
    const caption = String(fd.get("caption") ?? "").trim();
    setMsg(null);
    let done = 0;
    const errors: string[] = [];
    for (const file of files) {
      setBusy(`Nahrávam ${done + 1}/${files.length}…`);
      try {
        const start = await startPhotoUpload({ entryId, fileName: file.name, mimeType: file.type, size: file.size, caption });
        if (!start.ok) { errors.push(`${file.name}: ${start.message}`); continue; }
        const put = await fetch(start.ticket.upload_url, { method: start.ticket.method, headers: start.ticket.headers, body: file });
        if (!put.ok) { errors.push(`${file.name}: úložisko súbor neprijalo.`); continue; }
        const fin = await completePhotoUpload(projectId, start.ticket.photo_id);
        if (!fin.ok) { errors.push(`${file.name}: ${fin.message ?? "súbor sa nepodarilo overiť."}`); continue; }
        done++;
      } catch {
        errors.push(`${file.name}: nahrávanie zlyhalo.`);
      }
    }
    setBusy(null);
    if (done) form.reset();
    setMsg(errors.length ? { ok: false, text: `Nahraté: ${done}. Chyby: ${errors.join(" ")}` } : { ok: true, text: `Nahraté fotky: ${done}.` });
    router.refresh();
  }

  return (
    <form onSubmit={onSubmit} className="flex flex-col gap-3">
      {msg && <Alert tone={msg.ok ? "ok" : "crit"}>{msg.text}</Alert>}
      {signed && <p className="text-xs text-slate-500">Záznam je podpísaný. Nové fotky sa uložia s označením „pridané po podpise“ a už sa nebudú dať zmazať.</p>}
      <Field label="Fotky (JPEG alebo PNG, najviac 15 MB)" name="files"><Input name="files" type="file" accept="image/jpeg,image/png" multiple required className="py-2" /></Field>
      <Field label="Popis (pre všetky vybrané)" name="caption"><Input name="caption" maxLength={300} placeholder="napr. výstuž stropu pred betonážou" /></Field>
      <div><Button type="submit" variant="secondary" disabled={!!busy} aria-busy={!!busy}>{busy ?? "Nahrať fotky"}</Button></div>
    </form>
  );
}
