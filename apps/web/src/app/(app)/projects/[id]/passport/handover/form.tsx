"use client";
import { useState } from "react";
import { DOC_CATEGORY_LABEL } from "@/lib/types-economy";
import type { Handover } from "@/lib/types-handover";
import { Alert, Button } from "@/components/ui";

const mb = (n: number) => (n === 0 ? "" : `${new Intl.NumberFormat("sk-SK", { maximumFractionDigits: 1 }).format(Math.max(n / 1048576, 0.1))} MB`);

/** Výber obsahu balíka. Zmluvy, interné súbory a zmenové listy sú vopred vypnuté. */
export function HandoverForm({ projectId, data: d }: { projectId: string; data: Handover }) {
  const [cats, setCats] = useState<string[]>(d.documents.filter((x) => x.files > 0 && x.category !== "contract" && x.category !== "other").map((x) => x.category));
  const [internal, setInternal] = useState(false);
  const [inspections, setInspections] = useState(d.inspections > 0);
  const [changes, setChanges] = useState(false);
  const docs = d.documents.filter((x) => cats.includes(x.category));
  const size = d.public_size + (internal ? d.internal_size : 0) + docs.reduce((a, x) => a + x.size_bytes, 0);
  const empty = d.assets === 0 && docs.length === 0 && !inspections && !changes;
  const big = size > d.max_bytes;
  const row = (key: string, name: string, value: string | undefined, label: string, note: string, checked: boolean, on: (v: boolean) => void, disabled = false) => (
    <li key={key}>
      <label className={`flex min-h-11 items-center gap-3 py-1 text-sm ${disabled ? "text-slate-400" : ""}`}>
        <input type="checkbox" className="size-4" name={name} value={value} checked={checked} disabled={disabled} onChange={(e) => on(e.target.checked)} />
        <span className="flex-1">{label}</span><span className="text-right text-slate-500 tabular-nums">{note}</span>
      </label>
    </li>
  );
  return (
    <form action={`/exports/handover/${projectId}`} method="get" className="flex flex-col gap-5">
      <div>
        <h3 className="mb-1 text-sm font-semibold text-slate-900">Pas budovy</h3>
        <p className="text-sm text-slate-600">{d.assets === 0 ? "V pase zatiaľ nie sú žiadne zariadenia." : `Zoznam zariadení a revízií v Exceli (${d.assets}) a súbory viditeľné cez QR kód (${d.public_files}${d.public_size ? `, ${mb(d.public_size)}` : ""}) sú v balíku vždy.`}</p>
        {d.internal_files > 0 && <ul>{row("internal", "internal_files", undefined, "Aj súbory, ktoré cez QR kód vidieť nie je", `${d.internal_files} · ${mb(d.internal_size)}`, internal, setInternal)}</ul>}
      </div>
      <div>
        <h3 className="mb-1 text-sm font-semibold text-slate-900">Dokumenty stavby</h3>
        <ul className="divide-y divide-slate-100">
          {d.documents.map((x) => row(x.category, "category", x.category, DOC_CATEGORY_LABEL[x.category], x.files ? `${x.files} · ${mb(x.size_bytes)}` : "žiadne",
            cats.includes(x.category), (v) => setCats(v ? [...cats, x.category] : cats.filter((c) => c !== x.category)), x.files === 0))}
        </ul>
        <p className="mt-1 text-xs text-slate-500">Vždy ide aktuálna verzia dokumentu. Faktúry a korešpondencia sa do balíka nedávajú.</p>
      </div>
      <div>
        <h3 className="mb-1 text-sm font-semibold text-slate-900">Z aplikácie do PDF</h3>
        <ul className="divide-y divide-slate-100">
          {row("ins", "inspections", undefined, "Dokončené protokoly z kontrol", String(d.inspections), inspections, setInspections, d.inspections === 0)}
          {row("co", "changes", undefined, "Schválené zmenové listy (s cenami pre objednávateľa)", String(d.changes), changes, setChanges, d.changes === 0)}
        </ul>
      </div>
      {big && <Alert tone="warn">Výber má viac ako {mb(d.max_bytes)}. Stiahnite dokumentáciu po častiach.</Alert>}
      <div className="flex flex-wrap items-center gap-3">
        <Button type="submit" disabled={empty || big}>Stiahnuť odovzdávaciu dokumentáciu</Button>
        <span className="text-sm text-slate-500">{size > 0 && `Prílohy spolu ${mb(size)}. `}Pred odovzdaním si obsah skontrolujte.</span>
      </div>
    </form>
  );
}
