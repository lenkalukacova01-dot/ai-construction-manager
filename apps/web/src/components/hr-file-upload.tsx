"use client";
import { useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { completeHrFileUpload, startHrFileUpload } from "@/app/(app)/hr-actions";

const MAX = 25 * 1024 * 1024;
const TYPES = ["application/pdf", "image/jpeg", "image/png", "image/webp", "image/heic"];

/** Nahratie skenu (PDF alebo fotka z mobilu) priamo do úložiska; server ho potom overí. */
export function HrFileUpload({ documentId }: { documentId: string }) {
  const router = useRouter();
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function onPick(file: File | undefined) {
    if (!file) return;
    setError(null);
    if (file.size > MAX) return setError("Sken je väčší ako 25 MB.");
    if (!TYPES.includes(file.type)) return setError("Nahrajte PDF alebo obrázok (JPG, PNG, WEBP, HEIC).");
    try {
      setBusy("Pripravujem…");
      const start = await startHrFileUpload(documentId, file.name, file.type, file.size);
      if (!start.ok) return setError(start.message);
      setBusy("Nahrávam…");
      const put = await fetch(start.ticket.upload_url, { method: start.ticket.method, headers: start.ticket.headers, body: file });
      if (!put.ok) return setError("Úložisko súbor neprijalo. Skúste to znova.");
      setBusy("Overujem…");
      const done = await completeHrFileUpload(start.ticket.file_id);
      if (!done.ok) return setError(done.message ?? "Sken sa nepodarilo overiť.");
      router.refresh();
    } catch {
      setError("Nahrávanie zlyhalo. Skontrolujte pripojenie a skúste to znova.");
    } finally {
      setBusy(null);
      if (input.current) input.current.value = "";
    }
  }

  return (
    <span className="inline-flex flex-col">
      <label className={`cursor-pointer text-xs font-semibold text-accent-700 hover:underline ${busy ? "pointer-events-none opacity-60" : ""}`}>
        {busy ?? "+ Pridať sken"}
        <input ref={input} type="file" className="sr-only" accept={TYPES.join(",")} disabled={!!busy}
          onChange={(e) => onPick(e.target.files?.[0])} aria-label="Pridať sken dokladu" />
      </label>
      {error && <span role="alert" className="text-xs text-crit-600">{error}</span>}
    </span>
  );
}
