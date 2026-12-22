"use client";
import { useRef, useState } from "react";
import { useRouter } from "next/navigation";

export const UPLOAD_TYPES = ["application/pdf", "image/jpeg", "image/png", "image/webp", "image/heic"];
export type UploadTicket = { file_id: string; upload_url: string; method: string; headers: Record<string, string> };
export type StartUpload = (name: string, type: string, size: number) => Promise<{ ok: true; ticket: UploadTicket } | { ok: false; message: string }>;
export type CompleteUpload = (fileId: string) => Promise<{ ok?: boolean; message?: string }>;

/** Nahrá súbor priamo do úložiska; server ho potom overí. Vráti chybu alebo null. */
export async function uploadDirect(file: File, start: StartUpload, complete: CompleteUpload): Promise<string | null> {
  if (file.size > 25 * 1024 * 1024) return "Súbor je väčší ako 25 MB.";
  if (!UPLOAD_TYPES.includes(file.type)) return "Nahrajte PDF alebo obrázok.";
  try {
    const s = await start(file.name, file.type, file.size);
    if (!s.ok) return s.message;
    const put = await fetch(s.ticket.upload_url, { method: s.ticket.method, headers: s.ticket.headers, body: file });
    if (!put.ok) return "Úložisko súbor neprijalo. Skúste to znova.";
    const done = await complete(s.ticket.file_id);
    return done.ok ? null : done.message ?? "Súbor sa nepodarilo overiť.";
  } catch {
    return "Nahrávanie zlyhalo. Skontrolujte pripojenie.";
  }
}

export function UploadButton({ start, complete, label, imagesOnly }: { start: StartUpload; complete: CompleteUpload; label: string; imagesOnly?: boolean }) {
  const router = useRouter();
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function pick(file: File | undefined) {
    if (!file) return;
    setBusy(true);
    const problem = await uploadDirect(file, start, complete);
    setError(problem);
    setBusy(false);
    if (input.current) input.current.value = "";
    if (!problem) router.refresh();
  }
  return (
    <span className="inline-flex flex-col">
      <label className={`relative cursor-pointer whitespace-nowrap text-sm font-semibold text-accent-700 hover:underline ${busy ? "pointer-events-none opacity-60" : ""}`}>
        {busy ? "Nahrávam…" : label}
        <input ref={input} type="file" className="sr-only" accept={imagesOnly ? "image/*" : UPLOAD_TYPES.join(",")} disabled={busy} onChange={(e) => pick(e.target.files?.[0])} />
      </label>
      {error && <span role="alert" className="text-xs text-crit-600">{error}</span>}
    </span>
  );
}
