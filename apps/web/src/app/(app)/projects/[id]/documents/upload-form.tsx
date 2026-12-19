"use client";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { completeDocumentUpload, startDocumentUpload } from "../economy-actions";
import { DOC_CATEGORIES, DOC_CATEGORY_LABEL } from "@/lib/types-economy";
import { Alert, Button, Field, Input, Select } from "@/components/ui";

const MAX = 100 * 1024 * 1024;

/** Nahrávanie priamo do úložiska cez krátkodobú podpísanú URL; server následne súbor overí. */
export function UploadForm({ projectId, documentId }: { projectId: string; documentId?: string }) {
  const router = useRouter();
  const [busy, setBusy] = useState<string | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  async function onSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = e.currentTarget;
    const fd = new FormData(form);
    const file = fd.get("file");
    if (!(file instanceof File) || file.size === 0) return setMsg({ ok: false, text: "Vyberte súbor." });
    if (file.size > MAX) return setMsg({ ok: false, text: "Súbor je väčší ako 100 MB." });
    setMsg(null);
    setBusy("Pripravujem nahrávanie…");
    try {
      const start = await startDocumentUpload({
        projectId, documentId, title: String(fd.get("title") ?? "").trim() || file.name.replace(/\.[^.]+$/, ""),
        category: String(fd.get("category") ?? "other"), fileName: file.name, mimeType: file.type, size: file.size,
        changeNote: String(fd.get("change_note") ?? "").trim() || undefined,
      });
      if (!start.ok) return setMsg({ ok: false, text: start.message });
      setBusy("Nahrávam súbor…");
      const put = await fetch(start.ticket.upload_url, { method: start.ticket.method, headers: start.ticket.headers, body: file });
      if (!put.ok) return setMsg({ ok: false, text: "Úložisko súbor neprijalo. Skúste to znova." });
      setBusy("Overujem súbor…");
      const done = await completeDocumentUpload(projectId, start.ticket.version_id);
      if (!done.ok) return setMsg({ ok: false, text: done.message ?? "Súbor sa nepodarilo overiť." });
      form.reset();
      setMsg({ ok: true, text: documentId ? "Nová verzia bola nahratá." : "Dokument bol nahratý." });
      router.refresh();
    } catch {
      setMsg({ ok: false, text: "Nahrávanie zlyhalo. Skontrolujte pripojenie a skúste to znova." });
    } finally {
      setBusy(null);
    }
  }

  return (
    <form onSubmit={onSubmit} className="flex flex-col gap-3">
      {msg && <Alert tone={msg.ok ? "ok" : "crit"}>{msg.text}</Alert>}
      {!documentId && <>
        <Field label="Názov dokumentu" name="title" hint="Ak nevyplníte, použije sa názov súboru."><Input name="title" maxLength={300} /></Field>
        <Field label="Kategória" name="category">
          <Select name="category" defaultValue="other">{DOC_CATEGORIES.map((c) => <option key={c} value={c}>{DOC_CATEGORY_LABEL[c]}</option>)}</Select>
        </Field>
      </>}
      {documentId && <Field label="Čo sa zmenilo" name="change_note"><Input name="change_note" maxLength={1000} /></Field>}
      <Field label="Súbor (najviac 100 MB)" name="file"><Input name="file" type="file" required className="py-2" /></Field>
      <Button type="submit" disabled={!!busy} aria-busy={!!busy}>{busy ?? (documentId ? "Nahrať novú verziu" : "Nahrať dokument")}</Button>
    </form>
  );
}
