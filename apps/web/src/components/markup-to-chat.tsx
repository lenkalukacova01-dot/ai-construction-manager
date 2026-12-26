"use client";
import { useState } from "react";
import Link from "next/link";
import { completeAttachment, sendMessage, startAttachment } from "@/app/(app)/chat-actions";
import { fetchDrawing, type DrawingFormat } from "@/lib/drawing-file";
import { useDrawingPage } from "./drawing-file";
import type { ConversationItem } from "@/lib/types-chat";
import { Alert, Button, Select, Textarea } from "./ui";

const MAX = 25 * 1024 * 1024;

/** Súbor s nákresom ako príloha správy (rovnaká cesta ako príloha v chate). Vráti chybu alebo null. */
async function sendFile(conv: string, base: string, format: DrawingFormat, page: number | null, body: string | null): Promise<string | null> {
  try {
    const file = await fetchDrawing(base, { format, page, resolved: true });
    if (file.size > MAX) return "Súbor je väčší ako 25 MB. Pošlite iba jednu stranu alebo formát JPG.";
    const t = await startAttachment(conv, { file_name: file.name, mime_type: file.type, size_bytes: file.size, body });
    if (!t.ok) return t.message;
    const put = await fetch(t.data.upload_url, { method: t.data.method, headers: t.data.headers, body: file });
    if (!put.ok) return "Úložisko prílohu neprijalo.";
    const fin = await completeAttachment(t.data.message_id);
    return fin.ok ? null : fin.message;
  } catch (e) {
    return e instanceof Error && !(e instanceof TypeError) && e.message ? e.message : "Súbor sa nepodarilo odoslať.";
  }
}

/** Poslanie výkresu so značkami do chatu: ako výkres v aplikácii (podľa prístupu kolegu) alebo ako súbor pre všetkých v konverzácii. */
export function MarkupToChat({ versionId, page: initialPage, base, canFile, conversations }: {
  versionId: string; page: number; base: string; canFile: boolean; conversations: ConversationItem[];
}) {
  const page = useDrawingPage(initialPage);
  const [as, setAs] = useState<"link" | DrawingFormat>("link");  const [sent, setSent] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <section className="flex flex-col gap-3 rounded-xl border border-slate-200 bg-surface p-4 text-sm">
      <h2 className="font-semibold">Poslať do chatu</h2>
      {conversations.length === 0 ? (
        <p className="text-slate-500">Zatiaľ nemáte žiadnu konverzáciu. <Link href="/chat" className="text-accent-700 underline">Založte ju v chate.</Link></p>
      ) : (
        <form className="flex flex-col gap-2" onSubmit={async (e) => {
          e.preventDefault();
          const form = e.currentTarget;
          const fd = new FormData(form);
          const conv = String(fd.get("conversation") ?? "");
          setBusy(true);
          setErr(null);
          const body = String(fd.get("body") ?? "").trim() || null;
          const target = fd.get("whole") === "on" ? null : page;
          let error: string | null;
          if (as === "link") {
            const r = await sendMessage(conv, { body, markup_version_id: versionId, markup_page: target });
            error = r.ok ? null : r.message;
          } else error = await sendFile(conv, base, as, target, body);
          setBusy(false);
          if (error) return setErr(error);
          setSent(conv);
          form.reset();
          setAs("link");
        }}>
          {err && <Alert tone="crit">{err}</Alert>}
          {sent && <Alert tone="ok">Odoslané. <Link href={`/chat/${sent}`} className="underline">Otvoriť konverzáciu</Link></Alert>}
          <Select name="conversation" aria-label="Konverzácia">{conversations.map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}</Select>
          {canFile && (
            <Select name="as" aria-label="Čo poslať" value={as} onChange={(e) => setAs(e.target.value as "link" | DrawingFormat)}>
              <option value="link">Výkres v aplikácii</option>
              <option value="pdf">Súbor PDF s nákresom</option>
              <option value="jpg">Obrázok JPG s nákresom</option>
              <option value="png">Obrázok PNG s nákresom</option>
            </Select>
          )}
          <Textarea name="body" rows={2} maxLength={4000} placeholder="Správa (nepovinné)" aria-label="Správa" />
          {(as === "link" || as === "pdf") && <label className="flex items-center gap-2"><input type="checkbox" name="whole" /> celý výkres (nie iba strana {page})</label>}
          <p className="text-xs text-slate-500">{as === "link" ? "Výkres otvorí iba ten, kto má k dokumentácii stavby prístup." : "Súbor uvidia všetci v konverzácii, aj bez prístupu k dokumentácii stavby."}</p>
          <Button type="submit" variant="secondary" disabled={busy} aria-busy={busy}>{busy ? "Posielam…" : "Poslať"}</Button>
        </form>
      )}
    </section>
  );
}
