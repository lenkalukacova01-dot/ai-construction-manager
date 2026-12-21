"use client";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { completeDocumentUpload, startDocumentUpload } from "../economy-actions";
import { DOC_CATEGORIES, DOC_CATEGORY_LABEL, type DocCategory } from "@/lib/types-economy";
import { Alert, Button, Select } from "@/components/ui";

const MAX = 100 * 1024 * 1024;

function plain(s: string) {
  return s.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[_-]+/g, " ");
}

/** Prvý odhad kategórie podľa názvu súboru; po prečítaní textu ho server ešte spresní v návrhu. */
export function guessCategory(file: File): DocCategory {
  const n = plain(file.name);
  const ext = n.split(".").pop() ?? "";
  if (["dwg", "dxf"].includes(ext) || /vykres|podorys|pohlad|\brez\b|situacia|detail/.test(n)) return "drawing";
  if (/technick|sprava|statik|posudok|\bts\b/.test(n)) return "technical_report";
  if (/zmluv|dodatok|\bzod\b/.test(n)) return "contract";
  if (/povolen|rozhodnut|kolaud/.test(n)) return "permit";
  if (/faktur|doklad/.test(n)) return "invoice";
  if (/protokol|zapis|preberac/.test(n)) return "protocol";
  if (file.type.startsWith("image/")) return "photo";
  return "other";
}

type Row = { file: File; category: DocCategory; state: "wait" | "busy" | "ok" | "error"; message?: string };

export function BulkUpload({ projectId }: { projectId: string }) {
  const router = useRouter();
  const [rows, setRows] = useState<Row[]>([]);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);

  const pick = (files: FileList | null) => {
    setMsg(null);
    setRows(Array.from(files ?? []).map((file) => ({ file, category: guessCategory(file), state: "wait" })));
  };
  const update = (i: number, patch: Partial<Row>) => setRows((rs) => rs.map((r, j) => (j === i ? { ...r, ...patch } : r)));

  async function uploadAll() {
    setBusy(true);
    setMsg(null);
    let ok = 0;
    for (let i = 0; i < rows.length; i++) {
      const r = rows[i];
      if (r.state === "ok") continue;
      if (r.file.size > MAX) { update(i, { state: "error", message: "väčší ako 100 MB" }); continue; }
      update(i, { state: "busy", message: undefined });
      try {
        const start = await startDocumentUpload({
          projectId, title: r.file.name.replace(/\.[^.]+$/, ""), category: r.category, fileName: r.file.name,
          mimeType: r.file.type, size: r.file.size,
        });
        if (!start.ok) { update(i, { state: "error", message: start.message }); continue; }
        const put = await fetch(start.ticket.upload_url, { method: start.ticket.method, headers: start.ticket.headers, body: r.file });
        if (!put.ok) { update(i, { state: "error", message: "úložisko súbor neprijalo" }); continue; }
        const done = await completeDocumentUpload(projectId, start.ticket.version_id);
        if (!done.ok) { update(i, { state: "error", message: done.message ?? "súbor sa nepodarilo overiť" }); continue; }
        update(i, { state: "ok" });
        ok++;
      } catch {
        update(i, { state: "error", message: "nahrávanie zlyhalo" });
      }
    }
    setBusy(false);
    setMsg({ ok: ok > 0, text: ok > 0 ? `Nahraté súbory: ${ok}. Pokračujte krokom 2 – návrh prípravy stavby.` : "Žiadny súbor sa nenahral." });
    router.refresh();
  }

  return (
    <div className="flex flex-col gap-3">
      {msg && <Alert tone={msg.ok ? "ok" : "crit"}>{msg.text}</Alert>}
      <label className="flex flex-col gap-1 text-sm">
        <span className="font-medium text-slate-900">Vyberte všetky podklady naraz</span>
        <input type="file" multiple disabled={busy} onChange={(e) => pick(e.target.files)}
          className="text-sm file:mr-3 file:rounded-lg file:border file:border-slate-300 file:bg-white file:px-3 file:py-2 file:text-sm file:font-semibold" />
        <span className="text-xs text-slate-500">Rozpočet (XLSX alebo CSV), technické správy, výkresy (PDF, DWG, DXF), zmluvy, povolenia, fotky. Každý súbor najviac 100 MB.</span>
      </label>
      {rows.length > 0 && (
        <>
          <ul className="divide-y divide-slate-100 rounded-lg border border-slate-200 text-sm">
            {rows.map((r, i) => (
              <li key={i} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
                <span className="min-w-0 break-all">{r.file.name}</span>
                <span className="flex items-center gap-2">
                  <Select aria-label={`Kategória pre ${r.file.name}`} value={r.category} disabled={busy || r.state === "ok"}
                    onChange={(e) => update(i, { category: e.target.value as DocCategory })} className="min-h-9 py-1">
                    {DOC_CATEGORIES.map((c) => <option key={c} value={c}>{DOC_CATEGORY_LABEL[c]}</option>)}
                  </Select>
                  <span className={r.state === "error" ? "text-crit-600" : r.state === "ok" ? "text-emerald-700" : "text-slate-500"}>
                    {r.state === "ok" ? "nahraté" : r.state === "busy" ? "nahrávam…" : r.state === "error" ? `chyba: ${r.message}` : ""}
                  </span>
                </span>
              </li>
            ))}
          </ul>
          <Button type="button" className="self-start" disabled={busy || rows.every((r) => r.state === "ok")} onClick={uploadAll}>
            {busy ? "Nahrávam…" : `Nahrať všetko (${rows.filter((r) => r.state !== "ok").length})`}
          </Button>
        </>
      )}
    </div>
  );
}
