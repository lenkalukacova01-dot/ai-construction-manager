"use client";
import { useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { completeFleetUpload, startFleetUpload } from "./actions";

const TYPES = ["application/pdf", "image/jpeg", "image/png", "image/webp", "image/heic"];

/** Fotka, dokument alebo bloček k vozidlu: nahrá sa priamo do úložiska, server ho potom overí. */
export function FleetFileUpload({ vehicleId, kind, refId = null, label }: { vehicleId: string; kind: "photo" | "document" | "receipt" | "fault"; refId?: string | null; label: string }) {
  const router = useRouter();
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function pick(file: File | undefined) {
    if (!file) return;
    setError(null);
    if (file.size > 25 * 1024 * 1024) return setError("Súbor je väčší ako 25 MB.");
    if (!TYPES.includes(file.type)) return setError("Nahrajte PDF alebo obrázok.");
    setBusy(true);
    try {
      const s = await startFleetUpload(vehicleId, kind, refId, file.name, file.type, file.size);
      if (!s.ok) return setError(s.message);
      const put = await fetch(s.ticket.upload_url, { method: s.ticket.method, headers: s.ticket.headers, body: file });
      if (!put.ok) return setError("Úložisko súbor neprijalo. Skúste to znova.");
      const done = await completeFleetUpload(s.ticket.file_id);
      if (!done.ok) return setError(done.message ?? "Súbor sa nepodarilo overiť.");
      router.refresh();
    } catch {
      setError("Nahrávanie zlyhalo. Skontrolujte pripojenie.");
    } finally {
      setBusy(false);
      if (input.current) input.current.value = "";
    }
  }
  return (
    <span className="inline-flex flex-col">
      <label className={`relative cursor-pointer text-sm font-semibold text-accent-700 hover:underline ${busy ? "pointer-events-none opacity-60" : ""}`}>
        {busy ? "Nahrávam…" : label}
        <input ref={input} type="file" className="sr-only" accept={kind === "document" || kind === "receipt" ? TYPES.join(",") : "image/*"} disabled={busy} onChange={(e) => pick(e.target.files?.[0])} />
      </label>
      {error && <span role="alert" className="text-xs text-crit-600">{error}</span>}
    </span>
  );
}
