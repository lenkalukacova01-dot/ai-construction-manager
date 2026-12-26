"use client";
import { useState } from "react";
import Link from "next/link";
import { sendMessage } from "@/app/(app)/chat-actions";
import type { ConversationItem } from "@/lib/types-chat";
import { Alert, Button, Select, Textarea } from "./ui";

/** Poslanie výkresu so značkami do chatu. Kolega bez prístupu k výkresu uvidí iba informáciu, nie výkres. */
export function MarkupToChat({ versionId, page, conversations }: { versionId: string; page: number; conversations: ConversationItem[] }) {
  const [sent, setSent] = useState<string | null>(null);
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
          const fd = new FormData(e.currentTarget);
          const conv = String(fd.get("conversation") ?? "");
          setBusy(true);
          setErr(null);
          const r = await sendMessage(conv, { body: String(fd.get("body") ?? "").trim() || null, markup_version_id: versionId,
            markup_page: fd.get("whole") === "on" ? null : page });
          setBusy(false);
          if (!r.ok) return setErr(r.message);
          setSent(conv);
          e.currentTarget.reset();
        }}>
          {err && <Alert tone="crit">{err}</Alert>}
          {sent && <Alert tone="ok">Odoslané. <Link href={`/chat/${sent}`} className="underline">Otvoriť konverzáciu</Link></Alert>}
          <Select name="conversation" aria-label="Konverzácia">{conversations.map((c) => <option key={c.id} value={c.id}>{c.title}</option>)}</Select>
          <Textarea name="body" rows={2} maxLength={4000} placeholder="Správa (nepovinné)" aria-label="Správa" />
          <label className="flex items-center gap-2"><input type="checkbox" name="whole" /> celý výkres (nie iba strana {page})</label>
          <p className="text-xs text-slate-500">Výkres otvorí iba ten, kto má k dokumentácii stavby prístup.</p>
          <Button type="submit" variant="secondary" disabled={busy}>Poslať</Button>
        </form>
      )}
    </section>
  );
}
