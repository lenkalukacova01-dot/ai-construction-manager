"use client";
import { useState } from "react";
import { Alert, Button, Card, Field, Input, Select, cx } from "@/components/ui";
import type { Option } from "@/lib/types-fleet";
import { ITEM_TYPE, type StockLocation, type Zone } from "@/lib/types-stock";
import { previewLabels, type LabelFilter, type LabelPreview } from "../actions";

/** Bežné formáty hárkov a kotúčov; rozmer sa dá vždy zadať aj ručne. */
const FORMATS: Record<string, { label: string; v: Record<string, string> }> = {
  a4_24: { label: "A4, 24 etikiet 70 × 37 mm", v: { printer: "a4", width: "70", height: "37", margin_top: "0", margin_left: "0", gap_x: "0", gap_y: "0" } },
  a4_40: { label: "A4, 40 etikiet 52,5 × 29,7 mm", v: { printer: "a4", width: "52.5", height: "29.7", margin_top: "0", margin_left: "0", gap_x: "0", gap_y: "0" } },
  a4_21: { label: "A4, 21 etikiet 63,5 × 38,1 mm", v: { printer: "a4", width: "63.5", height: "38.1", margin_top: "15", margin_left: "7.2", gap_x: "2.5", gap_y: "0" } },
  a4_8: { label: "A4, 8 etikiet 105 × 74 mm", v: { printer: "a4", width: "105", height: "74", margin_top: "0", margin_left: "0", gap_x: "0", gap_y: "0" } },
  t_50: { label: "Termotlačiareň 50 × 30 mm", v: { printer: "thermal", width: "50", height: "30" } },
  t_62: { label: "Termotlačiareň 62 × 29 mm", v: { printer: "thermal", width: "62", height: "29" } },
  t_100: { label: "Termotlačiareň 100 × 50 mm", v: { printer: "thermal", width: "100", height: "50" } },
};
const NUMS = ["width", "height", "margin_top", "margin_left", "gap_x", "gap_y", "skip", "copies"];

export function LabelsTool({ warehouses, zones, locations, categories, manufacturers, addresses, initial, ids }: {
  warehouses: Option[]; zones: Zone[]; locations: StockLocation[]; categories: string[]; manufacturers: string[]; addresses: string[]; initial: Record<string, string>; ids: string[];
}) {
  const [f, setF] = useState<Record<string, string>>({ stock_state: "all", format: "a4_24", skip: "0", copies: "1", ...FORMATS.a4_24.v, ...initial });
  const [only, setOnly] = useState(ids);
  const [border, setBorder] = useState(false);
  const [p, setP] = useState<LabelPreview | null>(null);
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  // Zmena filtra zneplatní náhľad, aby sa nevytlačilo niečo iné, než je zobrazené.
  const patch = (v: Record<string, string>) => { setF({ ...f, ...v }); setP(null); };
  const set = (k: string) => (e: { target: { value: string } }) => patch({ [k]: e.target.value });

  function filter(chosen?: string[]): LabelFilter {
    const out: LabelFilter = { target: f.target, printer: f.printer, border };
    for (const k of NUMS) if (f[k]) out[k] = Number(f[k].replace(",", "."));
    const list = chosen ?? (only.length ? only : null);
    if (list) return { ...out, ids: list, ...(f.warehouse_id && f.target === "materials" && !only.length ? { warehouse_id: f.warehouse_id } : {}) };
    for (const k of ["q", "warehouse_id", "zone_id", "rack", "location_id", "address", ...(f.target === "materials" ? ["item_type", "category", "manufacturer", "stock_state"] : [])]) if (f[k]) out[k] = f[k];
    return out;
  }
  async function preview() {
    setBusy(true); setError(null);
    const r = await previewLabels(filter()).catch(() => ({ ok: false as const, message: "Náhľad sa nepodarilo načítať." }));
    setBusy(false);
    if (!r.ok) { setP(null); return setError(r.message); }
    setP(r.preview); setPicked(new Set(r.preview.items.map((i) => i.id)));
  }
  const toggle = (id: string) => { const n = new Set(picked); if (!n.delete(id)) n.add(id); setPicked(n); };
  const locs = locations.filter((l) => (!f.warehouse_id || l.warehouse_id === f.warehouse_id) && (!f.zone_id || l.zone_id === f.zone_id) && (!f.rack || l.rack === f.rack));
  const racks = [...new Set(locations.filter((l) => !f.warehouse_id || l.warehouse_id === f.warehouse_id).map((l) => l.rack).filter((r): r is string => !!r))];
  const sel = (k: string, label: string, options: Option[], all = "všetky") => <Field label={label} name={`l-${k}`}><Select id={`l-${k}`} value={f[k] ?? ""} onChange={set(k)}><option value="">{all}</option>{options.map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}</Select></Field>;
  const same = (list: string[]) => list.map((x) => ({ id: x, label: x }));
  const numField = (k: string, label: string) => <Field label={label} name={`l-${k}`}><Input id={`l-${k}`} inputMode="decimal" value={f[k] ?? ""} onChange={(e) => patch({ [k]: e.target.value, ...(k === "copies" || k === "skip" ? {} : { format: "custom" }) })} /></Field>;
  const copies = Math.max(1, Number(f.copies) || 1);
  const count = picked.size * copies;
  const perPage = p ? p.columns * p.rows : 1;
  const pages = f.printer === "thermal" ? count : count ? Math.ceil((count + (Number(f.skip) || 0)) / perPage) : 0;

  return (
    <div className="grid gap-6 xl:grid-cols-3">
      <Card title="Čo tlačiť">
        <div className="flex flex-col gap-3">
          {only.length > 0 ? <Alert tone="info">Vybraná položka z karty. <button type="button" className="font-semibold underline" onClick={() => { setOnly([]); setP(null); }}>Zvoliť podľa filtra</button></Alert> : <>
            <Field label="Etikety pre" name="l-target"><Select id="l-target" value={f.target} onChange={set("target")}><option value="materials">položky</option><option value="locations">pozície v sklade</option></Select></Field>
            <Field label="Názov alebo kód" name="l-q"><Input id="l-q" type="search" value={f.q ?? ""} onChange={set("q")} /></Field>
            {f.target === "materials" && <>{sel("category", "Kategória", same(categories))}{sel("item_type", "Druh", Object.entries(ITEM_TYPE).map(([id, label]) => ({ id, label })))}{sel("manufacturer", "Výrobca", same(manufacturers), "všetci")}</>}
            {sel("warehouse_id", "Sklad", warehouses)}{addresses.length > 0 && sel("address", "Adresa skladu", same(addresses))}
            {zones.length > 0 && sel("zone_id", "Zóna", zones.filter((z) => !f.warehouse_id || z.warehouse_id === f.warehouse_id).map((z) => ({ id: z.id, label: `${z.code} · ${z.name}` })))}
            {racks.length > 0 && sel("rack", "Regál", same(racks))}{locs.length > 0 && sel("location_id", "Pozícia", locs.map((l) => ({ id: l.id, label: `${l.warehouse_code} / ${l.code}` })))}
            {f.target === "materials" && <Field label="Stav zásoby" name="l-stock_state"><Select id="l-stock_state" value={f.stock_state} onChange={set("stock_state")}><option value="all">všetky</option><option value="in_stock">na sklade</option><option value="empty">nulový stav</option><option value="below_minimum">pod minimom</option></Select></Field>}
          </>}
          <hr className="border-slate-100" />
          <Field label="Formát" name="l-format"><Select id="l-format" value={f.format} onChange={(e) => patch({ format: e.target.value, ...(FORMATS[e.target.value]?.v ?? {}) })}>{Object.entries(FORMATS).map(([k, x]) => <option key={k} value={k}>{x.label}</option>)}<option value="custom">vlastný rozmer</option></Select></Field>
          <div className="grid grid-cols-2 gap-3">{numField("width", "Šírka (mm)")}{numField("height", "Výška (mm)")}{numField("copies", "Kópie z každej")}{f.printer === "a4" && numField("skip", "Vynechať použité")}</div>
          <details className="text-sm"><summary className="cursor-pointer text-accent-700">Okraje a tlačiareň</summary><div className="mt-3 flex flex-col gap-3">
            <Field label="Tlačiareň" name="l-printer"><Select id="l-printer" value={f.printer} onChange={(e) => patch({ printer: e.target.value, format: "custom" })}><option value="a4">hárok A4</option><option value="thermal">termotlačiareň (1 etiketa = 1 strana)</option></Select></Field>
            {f.printer === "a4" && <div className="grid grid-cols-2 gap-3">{numField("margin_top", "Horný okraj")}{numField("margin_left", "Ľavý okraj")}{numField("gap_x", "Medzera vodorovne")}{numField("gap_y", "Medzera zvisle")}</div>}
            <label className="flex min-h-10 items-center gap-2"><input type="checkbox" checked={border} onChange={(e) => setBorder(e.target.checked)} className="h-4 w-4" />Obrys na strihanie</label>
          </div></details>
          {error && <Alert>{error}</Alert>}
          <Button type="button" onClick={preview} disabled={busy}>{busy ? "Načítavam…" : "Zobraziť náhľad"}</Button>
        </div>
      </Card>
      <div className="min-w-0 xl:col-span-2">
        <Card title="Náhľad" actions={p && p.items.length > 0 && <form method="post" action="/stock/labels/pdf" className="flex items-center gap-3"><input type="hidden" name="filter" value={JSON.stringify(filter([...picked]))} /><span className="text-sm text-slate-600" role="status">{count} etikiet, {pages} strán</span><Button disabled={!count}>Stiahnuť PDF</Button></form>}>
          {!p ? <p className="py-10 text-center text-sm text-slate-500">Zvoľte filter a zobrazte náhľad.</p> : p.items.length === 0 ? <p className="py-10 text-center text-sm text-slate-500">Filtru nič nezodpovedá.</p> : <>
            <div className="mb-3 flex gap-4 text-sm"><button type="button" className="text-accent-700" onClick={() => setPicked(new Set(p.items.map((i) => i.id)))}>Označiť všetky</button><button type="button" className="text-accent-700" onClick={() => setPicked(new Set())}>Zrušiť výber</button></div>
            <ul className="grid gap-3 sm:grid-cols-2 2xl:grid-cols-3">{p.items.map((i) => (
              <li key={i.id}><label className={cx("flex cursor-pointer items-center gap-3 rounded-lg border p-2", picked.has(i.id) ? "border-accent-600" : "border-slate-200 opacity-50")}>
                <input type="checkbox" className="h-4 w-4" checked={picked.has(i.id)} onChange={() => toggle(i.id)} />
                {/* eslint-disable-next-line @next/next/no-img-element -- vygenerovaný SVG obrázok */}
                {i.qr && <img src={i.qr} alt="" className="h-16 w-16" />}
                <span className="min-w-0 text-xs"><strong className="line-clamp-2 text-sm">{i.name}</strong><span className="font-mono">{i.code}</span>{i.unit && ` · ${i.unit}`}<br />{i.place}</span></label></li>))}</ul>
          </>}
        </Card>
        <p className="mt-3 text-xs text-slate-500">Pri tlači v prehliadači nastavte mierku 100 %, aby etikety sedeli na hárok. QR kód sa pri premenovaní ani presune položky nemení.</p>
      </div>
    </div>
  );
}
