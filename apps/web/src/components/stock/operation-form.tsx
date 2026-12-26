"use client";
import { useMemo, useState } from "react";
import { allowedKinds, newId, parseQty, qty, round4, stockAt } from "@/lib/stock-client";
import { OPERATION, type Catalog, type CatalogMaterial, type Operation, type OperationKind, type OperationResult } from "@/lib/types-stock";
import { Alert, Button, Field, Input, Select, Textarea } from "@/components/ui";

const OUT: OperationKind[] = ["issue", "transfer", "writeoff", "complaint", "lend"];
const localDay = () => new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Bratislava" }).format(new Date());

export function MaterialPicker({ catalog, onPick, autoFocus }: { catalog: Catalog; onPick: (m: CatalogMaterial) => void; autoFocus?: boolean }) {
  const [q, setQ] = useState("");
  const found = useMemo(() => {
    const words = q.toLowerCase().split(/\s+/).filter(Boolean);
    return catalog.materials.filter((m) => words.every((w) => `${m.code} ${m.name} ${m.category ?? ""} ${m.catalog_number ?? ""}`.toLowerCase().includes(w))).slice(0, 12);
  }, [q, catalog.materials]);
  return (
    <div className="flex flex-col gap-2">
      <Field label="Položka" name="material-search"><Input id="material-search" type="search" value={q} autoFocus={autoFocus} onChange={(e) => setQ(e.target.value)} placeholder="Hľadať podľa kódu alebo názvu" /></Field>
      <ul className="divide-y divide-slate-100 rounded-lg border border-slate-200">
        {found.map((m) => (
          <li key={m.id}><button type="button" onClick={() => onPick(m)} className="flex min-h-11 w-full items-center gap-3 px-3 text-left text-sm hover:bg-slate-50">
            <span className="w-20 shrink-0 truncate font-mono text-xs">{m.code}</span><span className="flex-1">{m.name}</span><span className="tabular-nums text-slate-500">{qty(stockAt(catalog, m.id))} {m.unit}</span></button></li>
        ))}
        {found.length === 0 && <li className="px-3 py-3 text-sm text-slate-500">Nič sa nenašlo.</li>}
      </ul>
    </div>
  );
}

/** Zápis skladovej operácie: vyplnenie → súhrn s výsledným stavom → potvrdenie. Jedno potvrdenie = jeden zápis aj pri opakovanom odoslaní. */
export function OperationForm({ catalog, material: preset, warehouseId, locationId, kinds, submit, onDone }: {
  catalog: Catalog; material?: CatalogMaterial; warehouseId?: string; locationId?: string; kinds?: OperationKind[];
  submit: (op: Operation, photo: File | null, label: string) => Promise<OperationResult>; onDone?: (r: OperationResult) => void;
}) {
  const [picked, setPicked] = useState<CatalogMaterial | undefined>(preset);
  const material = preset ?? picked;
  const options = allowedKinds(catalog.permissions, material ? material.item_type === "consumable" : undefined).filter((k) => !kinds || kinds.includes(k));
  const [kindState, setKind] = useState<OperationKind | null>(null);
  const kind = kindState && options.includes(kindState) ? kindState : options[0];
  const firstWh = warehouseId ?? (material && catalog.places.find((p) => p.material_id === material.id)?.warehouse_id) ?? catalog.warehouses[0]?.id ?? "";
  const [whState, setWh] = useState<string | null>(null);
  const wh = whState ?? firstWh;
  const [f, setF] = useState<Record<string, string>>({});
  const [photo, setPhoto] = useState<File | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [review, setReview] = useState<Operation | null>(null);
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<OperationResult | null>(null);
  const set = (k: string) => (e: { target: { value: string } }) => setF({ ...f, [k]: e.target.value });

  if (result) {
    return (
      <div className="flex flex-col gap-3">
        <Alert tone={!result.ok ? "crit" : result.tone === "warn" ? "warn" : "ok"}>{result.message}</Alert>
        <Button type="button" variant="secondary" onClick={() => { setResult(null); setReview(null); setF({}); setPhoto(null); if (!preset) setPicked(undefined); }}>Ďalší zápis</Button>
      </div>
    );
  }
  if (!material) return <MaterialPicker catalog={catalog} onPick={setPicked} />;
  if (!kind) return <p className="text-sm text-slate-500">Na zápis pohybov nemáte oprávnenie.</p>;

  const out = OUT.includes(kind);
  const isLoanBack = kind === "lend_return";
  const locs = catalog.locations.filter((l) => l.warehouse_id === wh);
  // Naskenovaná pozícia, pri príjme inak obvyklá pozícia položky; používateľ ju môže zmeniť.
  const preferred = [locationId, kind === "receive" ? material.default_location_id : null].find((x) => x && locs.some((l) => l.id === x) && (!out || stockAt(catalog, material.id, wh, x) > 0));
  const loc = f.location_id ?? preferred ?? "";
  const toWh = f.to_warehouse_id || wh;
  const toLocs = catalog.locations.filter((l) => l.warehouse_id === toWh && !(toWh === wh && l.id === loc));
  const inWh = stockAt(catalog, material.id, wh);
  const locQty = (id: string | null) => stockAt(catalog, material.id, wh, id);
  const whName = (id: string) => { const w = catalog.warehouses.find((x) => x.id === id); return w ? `${w.code} · ${w.name}` : ""; };
  const locName = (id?: string) => catalog.locations.find((l) => l.id === id)?.code;
  const label = `${OPERATION[kind]}: ${material.name}`;

  function toReview() {
    const q = parseQty(f.quantity ?? "");
    const price = f.unit_price ? parseQty(f.unit_price) : undefined;
    if (!q || Number(q) <= 0) return setError("Zadajte kladné množstvo, najviac 4 desatinné miesta.");
    if (price === null) return setError("Neplatná cena.");
    if (kind === "receive" && !price && !material!.purchase_price) return setError("Zadajte nákupnú cenu, položka ju nemá uloženú.");
    if (["issue", "return"].includes(kind) && !f.project_id) return setError("Vyberte stavbu.");
    if (["lend", "lend_return"].includes(kind) && !f.person_employee_id) return setError("Vyberte osobu.");
    if (["writeoff", "complaint"].includes(kind) && (f.reason ?? "").trim().length < 3) return setError("Uveďte dôvod.");
    if (kind === "transfer" && toWh === wh && !f.to_location_id) return setError("Vyberte iný cieľový sklad alebo pozíciu.");
    if (out && Number(q) > inWh) return setError(`V sklade je podľa evidencie iba ${qty(inWh)} ${material!.unit}.`);
    if (out && loc && Number(q) > locQty(loc)) return setError(`Na pozícii je iba ${qty(locQty(loc))} ${material!.unit}.`);
    setError(null);
    const pick = (k: string, on = true) => (on && f[k]?.trim() ? { [k]: f[k].trim() } : {});
    setReview({
      id: newId(), kind, warehouse_id: wh, material_id: material!.id, quantity: q, ...(loc ? { location_id: loc } : {}), ...(kind === "transfer" ? { to_warehouse_id: toWh, ...pick("to_location_id") } : {}),
      ...pick("project_id", ["issue", "return", "transfer", "lend"].includes(kind)), ...pick("budget_code", ["issue", "return"].includes(kind)), ...(kind === "receive" && price ? { unit_price: price } : {}),
      ...pick("person_employee_id", ["issue", "lend", "lend_return", "transfer"].includes(kind)), ...pick("vehicle_id", kind !== "writeoff"), ...pick("supplier_name", ["receive", "complaint"].includes(kind)),
      ...pick("document_number"), ...pick("reason"), ...pick("note"), ...pick("date"), occurred_at: new Date().toISOString(),
    });
  }
  async function confirm() {
    if (!review || busy) return;
    setBusy(true);
    const r = await submit(review, photo, `${label} ${qty(review.quantity)} ${material!.unit}`);
    setBusy(false);
    if (!r.ok) return setError(r.message);        // číslo operácie ostáva, opakované odoslanie nič nezdvojí
    setError(null);
    setResult(r);
    onDone?.(r);
  }

  if (review) {
    const q = Number(review.quantity);
    const same = kind === "transfer" && toWh === wh;
    const after = same ? inWh : round4(inWh + (out ? -q : q));
    const row = (a: string, b?: string | null) => b ? <div className="flex justify-between gap-4 py-1.5"><dt className="text-slate-500">{a}</dt><dd className="text-right font-medium">{b}</dd></div> : null;
    return (
      <div className="flex flex-col gap-4">
        <h3 className="font-semibold">Skontrolujte a potvrďte</h3>
        <dl className="divide-y divide-slate-100 text-sm">
          {row("Operácia", OPERATION[kind])}{row("Položka", `${material.code} · ${material.name}`)}{row("Množstvo", `${qty(q)} ${material.unit}`)}
          {row(kind === "transfer" ? "Zo skladu" : "Sklad", [whName(wh), locName(review.location_id)].filter(Boolean).join(" / "))}
          {kind === "transfer" && row("Do skladu", [whName(toWh), locName(review.to_location_id)].filter(Boolean).join(" / "))}
          {row("Stavba", catalog.projects.filter((p) => p.id === review.project_id).map((p) => `${p.project_number} · ${p.name}`)[0])}
          {row("Osoba", catalog.people.find((p) => p.id === review.person_employee_id)?.name)}{row("Vozidlo", catalog.vehicles.filter((v) => v.id === review.vehicle_id).map((v) => `${v.code} · ${v.name}`)[0])}
          {row("Dôvod", review.reason)}{row("Doklad", review.document_number)}{row("Dodávateľ", review.supplier_name)}{row("Poznámka", review.note)}{row("Fotografia", photo?.name)}
        </dl>
        <div className="rounded-lg bg-slate-50 p-4 text-center">
          <p className="text-xs text-slate-500">Stav v sklade {catalog.warehouses.find((w) => w.id === wh)?.code}</p>
          <p className="text-2xl font-bold tabular-nums">{qty(inWh)} → {qty(after)} {material.unit}</p>
          {kind === "transfer" && !same && <p className="mt-1 text-sm text-slate-600">Cieľový sklad: {qty(stockAt(catalog, material.id, toWh))} → {qty(round4(stockAt(catalog, material.id, toWh) + q))} {material.unit}</p>}
          {out && !same && after < Number(material.min_quantity) && <p className="mt-1 text-sm text-warn-600">Stav klesne pod minimum {qty(material.min_quantity)} {material.unit}.</p>}
          {kind === "issue" && <p className="mt-1 text-xs text-slate-500">Hodnota materiálu sa zapíše do nákladov stavby.</p>}
          {kind === "transfer" && <p className="mt-1 text-xs text-slate-500">Presun nevytvára náklad.</p>}
        </div>
        {error && <Alert>{error}</Alert>}
        <div className="grid grid-cols-2 gap-3"><Button type="button" variant="secondary" disabled={busy} onClick={() => { setReview(null); setError(null); }}>Upraviť</Button><Button type="button" disabled={busy} onClick={confirm}>{busy ? "Zapisujem…" : "Potvrdiť"}</Button></div>
      </div>
    );
  }

  return (
    <form className="flex flex-col gap-3" onSubmit={(e) => { e.preventDefault(); toReview(); }}>
      {!preset && <div className="flex items-center justify-between rounded-lg bg-slate-50 px-3 py-2 text-sm"><span><strong>{material.code}</strong> · {material.name}</span><button type="button" className="text-accent-700" onClick={() => setPicked(undefined)}>Zmeniť</button></div>}
      <div role="group" aria-label="Operácia" className="flex flex-wrap gap-2">
        {options.map((k) => <button key={k} type="button" aria-pressed={k === kind} onClick={() => { setKind(k); setError(null); }}
          className={`min-h-10 rounded-full px-3 text-sm ${k === kind ? "bg-accent-600 font-semibold text-on-accent" : "bg-slate-100 text-slate-700 hover:bg-slate-200"}`}>{OPERATION[k]}</button>)}
      </div>
      <Field label={kind === "transfer" ? "Zo skladu" : isLoanBack ? "Vrátiť do skladu" : "Sklad"} name="op-wh">
        <Select id="op-wh" value={wh} onChange={(e) => { setWh(e.target.value); { const next = { ...f }; delete next.location_id; setF(next); } }}>{catalog.warehouses.map((w) => <option key={w.id} value={w.id}>{w.code} · {w.name} ({qty(stockAt(catalog, material.id, w.id))} {material.unit})</option>)}</Select>
      </Field>
      {locs.length > 0 && <Field label="Pozícia" name="op-loc">
        <Select id="op-loc" value={loc} onChange={set("location_id")}>
          <option value="">{out ? `bez pozície (${qty(locQty(null))} ${material.unit})` : "bez pozície"}</option>
          {locs.filter((l) => !out || locQty(l.id) > 0).map((l) => <option key={l.id} value={l.id}>{l.code} ({qty(locQty(l.id))} {material.unit})</option>)}
        </Select>
      </Field>}
      {kind === "transfer" && <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Do skladu" name="op-to"><Select id="op-to" value={toWh} onChange={(e) => setF({ ...f, to_warehouse_id: e.target.value, to_location_id: "" })}>{catalog.warehouses.map((w) => <option key={w.id} value={w.id}>{w.code} · {w.name}</option>)}</Select></Field>
        <Field label="Cieľová pozícia" name="op-toloc"><Select id="op-toloc" value={f.to_location_id ?? ""} onChange={set("to_location_id")}><option value="">bez pozície</option>{toLocs.map((l) => <option key={l.id} value={l.id}>{l.code}</option>)}</Select></Field>
      </div>}
      <div className="grid grid-cols-2 gap-3">
        <Field label={`Množstvo (${material.unit})`} name="op-qty"><Input id="op-qty" inputMode="decimal" autoComplete="off" required value={f.quantity ?? ""} onChange={set("quantity")} /></Field>
        {kind === "receive" ? <Field label="Cena/MJ bez DPH" name="op-price"><Input id="op-price" inputMode="decimal" value={f.unit_price ?? ""} onChange={set("unit_price")} placeholder={material.purchase_price ? qty(material.purchase_price) : "povinná"} /></Field>
          : <Field label="Dátum" name="op-date"><Input id="op-date" type="date" max={localDay()} value={f.date ?? localDay()} onChange={set("date")} /></Field>}
      </div>
      {["issue", "return", "transfer", "lend"].includes(kind) && <Field label={["issue", "return"].includes(kind) ? "Stavba" : "Stavba (nepovinné)"} name="op-project">
        <Select id="op-project" value={f.project_id ?? ""} onChange={set("project_id")}><option value="">— vyberte —</option>{catalog.projects.map((p) => <option key={p.id} value={p.id}>{p.project_number} · {p.name}</option>)}</Select></Field>}
      {["issue", "lend", "lend_return", "transfer"].includes(kind) && <Field label={kind === "issue" ? "Prevezme (potvrdí v aplikácii)" : kind === "transfer" ? "Zodpovedná osoba" : "Osoba"} name="op-person">
        <Select id="op-person" value={f.person_employee_id ?? ""} onChange={set("person_employee_id")}><option value="">— vyberte —</option>{catalog.people.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</Select></Field>}
      <Field label={["writeoff", "complaint"].includes(kind) ? "Dôvod" : "Dôvod (nepovinné)"} name="op-reason"><Input id="op-reason" maxLength={500} value={f.reason ?? ""} onChange={set("reason")} /></Field>
      <details className="text-sm"><summary className="cursor-pointer text-accent-700">Doklad, vozidlo, poznámka, fotografia</summary>
        <div className="mt-3 flex flex-col gap-3">
          {kind === "receive" && <Field label="Dátum" name="op-date2"><Input id="op-date2" type="date" max={localDay()} value={f.date ?? localDay()} onChange={set("date")} /></Field>}
          {["receive", "complaint"].includes(kind) && <Field label="Dodávateľ" name="op-sup"><Input id="op-sup" maxLength={300} value={f.supplier_name ?? ""} onChange={set("supplier_name")} /></Field>}
          <Field label="Číslo dokladu" name="op-doc"><Input id="op-doc" maxLength={100} value={f.document_number ?? ""} onChange={set("document_number")} /></Field>
          {["issue", "return"].includes(kind) && <Field label="Položka rozpočtu" name="op-code"><Input id="op-code" maxLength={40} value={f.budget_code ?? ""} onChange={set("budget_code")} /></Field>}
          {catalog.vehicles.length > 0 && kind !== "writeoff" && <Field label="Prevážané vozidlom" name="op-veh"><Select id="op-veh" value={f.vehicle_id ?? ""} onChange={set("vehicle_id")}><option value="">—</option>{catalog.vehicles.map((v) => <option key={v.id} value={v.id}>{v.code} · {v.name}</option>)}</Select></Field>}
          <Field label="Poznámka" name="op-note"><Textarea id="op-note" maxLength={1000} value={f.note ?? ""} onChange={set("note")} /></Field>
          <Field label="Fotografia alebo doklad" name="op-photo"><Input id="op-photo" type="file" accept="image/*,application/pdf" className="py-2" onChange={(e) => setPhoto(e.target.files?.[0] ?? null)} /></Field>
        </div>
      </details>
      {error && <Alert>{error}</Alert>}
      <Button>Pokračovať na súhrn</Button>
    </form>
  );
}
