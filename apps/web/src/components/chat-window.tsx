"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  addMembers, completeAttachment, deleteMessage, editMessage, leaveConversation, markRead, olderMessages, poll, sendMessage, setMuted, startAttachment,
} from "@/app/(app)/chat-actions";
import { formatBytes, formatDateTime } from "@/lib/i18n";
import type { ChatMessage, Colleague, ConversationDetail } from "@/lib/types-chat";
import { Alert, Button, cx } from "./ui";

const TYPES = ["image/jpeg", "image/png", "application/pdf"];
const MAX = 25 * 1024 * 1024;
const POLL_MS = 4000;

function merge(list: ChatMessage[], incoming: ChatMessage[]): ChatMessage[] {
  const map = new Map(list.map((m) => [m.id, m]));
  for (const m of incoming) map.set(m.id, m);
  return [...map.values()].sort((a, b) => a.created_at.localeCompare(b.created_at));
}

export function ChatWindow({ meId, initialDetail, initialMessages, candidates }: {
  meId: string; initialDetail: ConversationDetail; initialMessages: ChatMessage[]; candidates: Colleague[];
}) {
  const [detail, setDetail] = useState(initialDetail);
  const [messages, setMessages] = useState(initialMessages);
  const [text, setText] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [editing, setEditing] = useState<string | null>(null);
  const [hasOlder, setHasOlder] = useState(initialMessages.length >= 50);
  const [showMembers, setShowMembers] = useState(false);
  const bottom = useRef<HTMLDivElement>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const lastSeen = useRef<string | null>(null);
  const convId = detail.id;

  const scrollDown = () => setTimeout(() => bottom.current?.scrollIntoView({ block: "end" }), 30);

  const refresh = useCallback(async () => {
    const after = lastSeen.current;
    const r = await poll(convId, after);
    if (!r.ok) return;
    setDetail(r.data.detail);
    if (r.data.messages.length) {
      setMessages((list) => merge(list, r.data.messages));
      if (r.data.messages.some((m) => !m.mine) && document.visibilityState === "visible") void markRead(convId);
      scrollDown();
    }
  }, [convId]);

  useEffect(() => {
    lastSeen.current = messages.reduce<string | null>((acc, m) => {
      const t = [m.created_at, m.edited_at, m.deleted_at].filter(Boolean).sort().pop()!;
      return !acc || t > acc ? t : acc;
    }, null);
  }, [messages]);

  useEffect(() => {
    void markRead(convId);
    scrollDown();
    const t = setInterval(() => { if (document.visibilityState === "visible") void refresh(); }, POLL_MS);
    const onVis = () => { if (document.visibilityState === "visible") void refresh(); };
    document.addEventListener("visibilitychange", onVis);
    return () => { clearInterval(t); document.removeEventListener("visibilitychange", onVis); };
  }, [convId, refresh]);

  async function send(e: React.FormEvent) {
    e.preventDefault();
    const body = text.trim();
    if (!body && !file) return;
    setBusy(true);
    setErr(null);
    try {
      if (editing) {
        const r = await editMessage(editing, body);
        if (!r.ok) return setErr(r.message);
        setMessages((l) => merge(l, [r.data]));
        setEditing(null);
      } else if (file) {
        if (!TYPES.includes(file.type) || file.size > MAX) return setErr("Príloha musí byť JPEG, PNG alebo PDF do 25 MB.");
        const t = await startAttachment(convId, { file_name: file.name, mime_type: file.type, size_bytes: file.size, body: body || null });
        if (!t.ok) return setErr(t.message);
        const put = await fetch(t.data.upload_url, { method: t.data.method, headers: t.data.headers, body: file });
        if (!put.ok) return setErr("Úložisko prílohu neprijalo.");
        const fin = await completeAttachment(t.data.message_id);
        if (!fin.ok) return setErr(fin.message);
        setMessages((l) => merge(l, [fin.data]));
        setFile(null);
        if (fileInput.current) fileInput.current.value = "";
      } else {
        const r = await sendMessage(convId, { body });
        if (!r.ok) return setErr(r.message);
        setMessages((l) => merge(l, [r.data]));
      }
      setText("");
      scrollDown();
    } catch {
      setErr("Správu sa nepodarilo odoslať.");
    } finally {
      setBusy(false);
    }
  }

  async function remove(m: ChatMessage) {
    if (!window.confirm("Zmazať správu? Ostatní uvidia „správa bola odstránená“.")) return;
    const r = await deleteMessage(m.id);
    if (r.ok) setMessages((l) => merge(l, [r.data]));
    else setErr(r.message);
  }

  async function loadOlder() {
    const first = messages[0];
    if (!first) return;
    const r = await olderMessages(convId, first.created_at);
    if (!r.ok) return setErr(r.message);
    setHasOlder(r.data.length >= 50);
    setMessages((l) => merge(l, r.data));
  }

  const others = detail.members.filter((m) => m.user_id !== meId);
  const lastMine = [...messages].reverse().find((m) => m.mine && m.kind === "text" && !m.deleted_at);
  const seenBy = lastMine ? others.filter((o) => o.last_read_at >= lastMine.created_at) : [];

  return (
    <section className="flex h-[calc(100dvh-11rem)] min-h-[420px] flex-col rounded-xl border border-slate-200 bg-surface">
      <header className="flex flex-wrap items-center gap-2 border-b border-slate-200 px-4 py-3">
        <div className="min-w-0 flex-1">
          <h1 className="truncate font-semibold">{detail.title}</h1>
          <p className="text-xs text-slate-500">
            {detail.kind === "group" ? `${detail.member_count} členov${detail.project_number ? ` · stavba ${detail.project_number}` : ""}` : "Súkromná konverzácia"}
          </p>
        </div>
        {detail.kind === "group" && <Button type="button" variant="secondary" onClick={() => setShowMembers((s) => !s)}>Členovia</Button>}
        <Button type="button" variant="secondary" onClick={async () => { const r = await setMuted(convId, !detail.muted); if (r.ok) setDetail({ ...detail, muted: r.data }); }}>
          {detail.muted ? "Zapnúť e-maily" : "Stlmiť e-maily"}
        </Button>
        {detail.kind === "group" && (
          <Button type="button" variant="danger" onClick={async () => { if (window.confirm("Opustiť skupinu?")) { const r = await leaveConversation(convId); if (r && !r.ok) setErr(r.message); } }}>Opustiť</Button>
        )}
      </header>
      {showMembers && (
        <div className="border-b border-slate-200 px-4 py-3 text-sm">
          <ul className="flex flex-wrap gap-2">{detail.members.map((m) => <li key={m.user_id} className="rounded-full bg-slate-100 px-3 py-1">{m.name}{m.role === "admin" ? " (správca)" : ""}</li>)}</ul>
          {detail.is_admin && candidates.length > 0 && (
            <form className="mt-2 flex flex-wrap items-center gap-2" onSubmit={async (e) => {
              e.preventDefault();
              const ids = new FormData(e.currentTarget).getAll("add").map(String);
              if (!ids.length) return;
              const r = await addMembers(convId, ids);
              if (r.ok) setDetail(r.data); else setErr(r.message);
            }}>
              {candidates.filter((c) => !detail.members.some((m) => m.user_id === c.user_id)).map((c) => (
                <label key={c.user_id} className="flex items-center gap-1"><input type="checkbox" name="add" value={c.user_id} /> {c.full_name}</label>
              ))}
              <Button type="submit" variant="secondary">Pridať</Button>
            </form>
          )}
        </div>
      )}

      <div className="flex-1 overflow-y-auto px-4 py-3" aria-live="polite">
        {hasOlder && <div className="mb-3 text-center"><Button type="button" variant="secondary" onClick={loadOlder}>Staršie správy</Button></div>}
        <ol className="flex flex-col gap-2">
          {messages.map((m, i) => {
            const prev = messages[i - 1];
            const showName = !m.mine && detail.kind === "group" && (prev?.sender_id !== m.sender_id || prev?.kind === "system");
            if (m.kind === "system") {
              return <li key={m.id} className="text-center text-xs text-slate-500">{m.sender_name} {m.body} · {formatDateTime(m.created_at)}</li>;
            }
            return (
              <li key={m.id} className={cx("group flex flex-col", m.mine ? "items-end" : "items-start")}>
                {showName && <span className="mb-0.5 ml-2 text-xs text-slate-500">{m.sender_name}</span>}
                <div className={cx("max-w-[85%] rounded-2xl px-3 py-2 text-sm sm:max-w-[70%]", m.deleted_at ? "bg-slate-50 italic text-slate-400"
                  : m.mine ? "bg-accent-600 text-on-accent" : "bg-slate-100 text-slate-900")}>
                  {m.deleted_at ? "Správa bola odstránená" : (
                    <>
                      {m.attachment_mime?.startsWith("image/") && m.attachment_url && (
                        <a href={m.attachment_url} target="_blank" rel="noreferrer">
                          {/* eslint-disable-next-line @next/next/no-img-element */}
                          <img src={m.attachment_url} alt={m.attachment_name ?? "Fotka"} className="mb-1 max-h-64 rounded-lg" />
                        </a>
                      )}
                      {m.attachment_mime === "application/pdf" && m.attachment_url && (
                        <a href={m.attachment_url} target="_blank" rel="noreferrer" className="mb-1 flex items-center gap-2 underline">📄 {m.attachment_name} ({formatBytes(m.attachment_size)})</a>
                      )}
                      {m.pending && <p className="text-xs opacity-80">Príloha sa nahráva…</p>}
                      {m.markup && (m.markup.accessible ? (
                        <a className="mb-1 block rounded-lg bg-surface/90 px-2 py-1.5 text-slate-900 underline"
                          href={`/projects/${m.markup.project_id}/documents/${m.markup.document_id}/markup?version=${m.markup.version_id}${m.markup.page ? `&page=${m.markup.page}` : ""}`}>
                          📐 {m.markup.title} · v{m.markup.version_no}{m.markup.page ? `, strana ${m.markup.page}` : ""}
                        </a>
                      ) : <p className="mb-1 text-xs opacity-80">📐 Výkres so značkami (nemáte k nemu prístup)</p>)}
                      {m.body && <p className="whitespace-pre-wrap break-words">{m.body}</p>}
                    </>
                  )}
                </div>
                <span className="mx-2 mt-0.5 flex gap-2 text-[11px] text-slate-400">
                  {formatDateTime(m.created_at)}{m.edited_at && !m.deleted_at ? " · upravené" : ""}
                  {m.mine && !m.deleted_at && (
                    <span className="hidden gap-2 group-hover:flex group-focus-within:flex">
                      {m.body !== null && <button type="button" className="underline" onClick={() => { setEditing(m.id); setText(m.body ?? ""); }}>upraviť</button>}
                      <button type="button" className="underline" onClick={() => remove(m)}>zmazať</button>
                    </span>
                  )}
                </span>
                {lastMine?.id === m.id && seenBy.length > 0 && (
                  <span className="mx-2 text-[11px] text-slate-500">{detail.kind === "direct" ? "Videné" : `Videli: ${seenBy.map((s) => s.name).join(", ")}`}</span>
                )}
              </li>
            );
          })}
        </ol>
        <div ref={bottom} />
      </div>

      <form onSubmit={send} className="flex flex-col gap-2 border-t border-slate-200 p-3">
        {err && <Alert tone="crit">{err}</Alert>}
        {editing && <p className="text-xs text-slate-500">Upravujete správu · <button type="button" className="underline" onClick={() => { setEditing(null); setText(""); }}>zrušiť</button></p>}
        {file && <p className="text-xs text-slate-600">Príloha: {file.name} ({formatBytes(file.size)}) · <button type="button" className="underline" onClick={() => { setFile(null); if (fileInput.current) fileInput.current.value = ""; }}>odobrať</button></p>}
        <div className="flex items-end gap-2">
          {!editing && (
            <label className="flex h-11 w-11 shrink-0 cursor-pointer items-center justify-center rounded-lg border border-slate-300 text-lg hover:bg-slate-50" title="Pripojiť fotku alebo PDF">
              📎<span className="sr-only">Pripojiť fotku alebo PDF</span>
              <input ref={fileInput} type="file" accept="image/jpeg,image/png,application/pdf" className="sr-only" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
            </label>
          )}
          <textarea aria-label="Správa" value={text} maxLength={4000} rows={1} placeholder="Napíšte správu…"
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); e.currentTarget.form?.requestSubmit(); } }}
            className="min-h-11 flex-1 resize-none rounded-lg border border-slate-300 px-3 py-2.5 text-sm" />
          <Button type="submit" disabled={busy || (!text.trim() && !file)} aria-busy={busy}>{editing ? "Uložiť" : "Poslať"}</Button>
        </div>
      </form>
    </section>
  );
}
