"use client";
import { useActionState, useState } from "react";
import { uploadDirect, UploadButton } from "@/components/direct-upload";
import { OperationForm } from "@/components/stock/operation-form";
import { FormMessage } from "@/components/form-message";
import { ResettingForm } from "@/components/resetting-form";
import { SubmitButton } from "@/components/submit-button";
import { Field, Input, Select, Textarea } from "@/components/ui";
import { newId } from "@/lib/stock-client";
import { COST_TYPES, COST_TYPE_LABEL } from "@/lib/types-economy";
import type { Option } from "@/lib/types-fleet";
import { INVENTORY_SCOPE, ITEM_TYPE, WAREHOUSE_KIND, type Catalog, type CatalogMaterial, type Inventory, type Material, type OperationKind, type StockLocation, type StockSettings, type Warehouse, type Zone } from "@/lib/types-stock";
import { approveInventory, cancelInventory, completeStockUpload, countLine, createLocation, createNeed, createZone, decideRequest, reopenInventory, reverseMovement, saveInventory, saveMaterial, saveStockSettings, saveWarehouse,
  startStockUpload, submitOperation, updateLocation } from "./actions";

const Opts = ({ list, none }: { list: Option[]; none?: string }) => <>{none !== undefined && <option value="">{none}</option>}{list.map((o) => <option key={o.id} value={o.id}>{o.label}</option>)}</>;
const Check = ({ name, label, on }: { name: string; label: string; on?: boolean }) => <label className="flex min-h-10 items-center gap-2 text-sm"><input key={String(on)} type="checkbox" name={name} defaultChecked={on} className="h-4 w-4" />{label}</label>;

/** Zápis operácie z webu; fotografia sa po zápise priloží k dokladu. */
export function WebOperation(p: { catalog: Catalog; material?: CatalogMaterial; warehouseId?: string; kinds?: OperationKind[] }) {
  return <OperationForm {...p} submit={async (op, photo) => {
    const r = await submitOperation(op);
    if (!r.ok || !photo) return r;
    const problem = await uploadDirect(photo, (n, t, s) => startStockUpload(op.material_id, "movement", op.id, n, t, s), completeStockUpload);
    return problem ? { ok: true, tone: "warn", message: `${r.message} Fotografiu sa nepodarilo priložiť: ${problem}` } : r;
  }} />;
}
export function StockFileUpload({ materialId, kind, label }: { materialId: string; kind: "photo" | "document"; label: string }) {
  return <UploadButton label={label} imagesOnly={kind === "photo"} complete={completeStockUpload} start={(n, t, s) => startStockUpload(materialId, kind, null, n, t, s)} />;
}

export function WarehouseForm({ warehouse: w, people, projects }: { warehouse?: Warehouse; people: Option[]; projects: Option[] }) {
  return (
    <ResettingForm action={saveWarehouse} keep={!!w} hidden={w ? { warehouse_id: w.id, version: w.version } : undefined} submit={w ? "Uložiť sklad" : "Založiť sklad"} variant="secondary">
      {(e) => <>
        <div className="grid grid-cols-3 gap-3"><Field label="Kód" name="code" error={e.code}><Input name="code" required maxLength={20} defaultValue={w?.code} /></Field>
          <div className="col-span-2"><Field label="Názov" name="name" error={e.name}><Input name="name" required minLength={2} maxLength={200} defaultValue={w?.name} /></Field></div></div>
        <Field label="Typ skladu" name="kind" error={e.kind}><Select key={w?.kind} name="kind" defaultValue={w?.kind ?? "main"}>{Object.entries(WAREHOUSE_KIND).filter(([k]) => k !== "custody").map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Select></Field>
        <Field label="Adresa" name="address" error={e.address}><Input name="address" maxLength={300} defaultValue={w?.address ?? ""} /></Field>
        <div className="grid grid-cols-2 gap-3"><Field label="GPS šírka" name="gps_lat" error={e.gps_lat}><Input name="gps_lat" inputMode="decimal" placeholder="48,1486" defaultValue={w?.gps_lat ?? ""} /></Field>
          <Field label="GPS dĺžka" name="gps_lng" error={e.gps_lng}><Input name="gps_lng" inputMode="decimal" placeholder="17,1077" defaultValue={w?.gps_lng ?? ""} /></Field></div>
        <Field label="Zodpovedný skladník" name="keeper_employee_id" error={e.keeper_employee_id}><Select key={w?.keeper_employee_id} name="keeper_employee_id" defaultValue={w?.keeper_employee_id ?? ""}><Opts list={people} none="— neurčený —" /></Select></Field>
        <Field label="Sklad stavby" name="project_id" error={e.project_id} hint="Manko a odpis v sklade stavby sa zapíšu do nákladov tej stavby."><Select key={w?.project_id} name="project_id" defaultValue={w?.project_id ?? ""}><Opts list={projects} none="firemný sklad" /></Select></Field>
        {w && <Check name="inactive" label="Zrušiť sklad (iba prázdny)" on={!w.is_active} />}
      </>}
    </ResettingForm>
  );
}
export function ZoneForm({ warehouseId }: { warehouseId: string }) {
  return <ResettingForm action={createZone} hidden={{ warehouse_id: warehouseId }} submit="Pridať zónu" variant="secondary">{(e) => <div className="grid grid-cols-3 gap-3">
    <Field label="Kód" name="code" error={e.code}><Input name="code" id="zone-code" required maxLength={20} /></Field><div className="col-span-2"><Field label="Názov zóny" name="name" error={e.name}><Input name="name" id="zone-name" required maxLength={100} /></Field></div></div>}</ResettingForm>;
}
export function LocationForm({ warehouseId, zones, location: l }: { warehouseId: string; zones: Zone[]; location?: StockLocation }) {
  return (
    <ResettingForm action={l ? updateLocation : createLocation} keep={!!l} hidden={l ? { location_id: l.id, version: l.version } : { warehouse_id: warehouseId }} submit={l ? "Uložiť pozíciu" : "Pridať pozíciu"} variant="secondary">
      {(e) => <>
        <div className="grid grid-cols-2 gap-3"><Field label="Kód pozície" name="code" error={e.code}><Input name="code" required maxLength={40} placeholder="A-01-02" defaultValue={l?.code} /></Field>
          <Field label="Regál" name="rack" error={e.rack}><Input name="rack" maxLength={40} defaultValue={l?.rack ?? ""} /></Field></div>
        <Field label="Zóna" name="zone_id" error={e.zone_id}><Select key={l?.zone_id} name="zone_id" defaultValue={l?.zone_id ?? ""}><Opts none="— bez zóny —" list={zones.filter((z) => z.warehouse_id === warehouseId && z.is_active).map((z) => ({ id: z.id, label: `${z.code} · ${z.name}` }))} /></Select></Field>
        <Field label="Poznámka" name="note" error={e.note}><Input name="note" maxLength={300} defaultValue={l?.note ?? ""} /></Field>
      </>}
    </ResettingForm>
  );
}
export function MaterialForm({ material: m, suppliers, locations, projects, categories }: { material?: Material; suppliers: Option[]; locations: Option[]; projects: Option[]; categories: string[] }) {
  return (
    <ResettingForm action={saveMaterial} keep={!!m} hidden={m ? { material_id: m.id, version: m.version } : undefined} submit={m ? "Uložiť kartu" : "Pridať položku"} variant="secondary">
      {(e) => <>
        <div className="grid grid-cols-3 gap-3"><Field label="Kód" name="code" error={e.code}><Input name="code" required maxLength={40} defaultValue={m?.code} /></Field>
          <div className="col-span-2"><Field label="Názov" name="name" error={e.name}><Input name="name" required minLength={2} maxLength={200} defaultValue={m?.name} /></Field></div></div>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Druh" name="item_type" error={e.item_type}><Select key={m?.item_type} name="item_type" defaultValue={m?.item_type ?? "consumable"}>{Object.entries(ITEM_TYPE).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Select></Field>
          <Field label="Kategória" name="category" error={e.category}><Input name="category" maxLength={100} list="stock-categories" defaultValue={m?.category ?? ""} /></Field>
        </div>
        <datalist id="stock-categories">{categories.map((c) => <option key={c} value={c} />)}</datalist>
        <div className="grid grid-cols-3 gap-3">
          <Field label="Merná jednotka" name="unit" error={e.unit}><Input name="unit" required maxLength={20} placeholder="ks" defaultValue={m?.unit} /></Field>
          <Field label="Minimum" name="min_quantity" error={e.min_quantity}><Input name="min_quantity" inputMode="decimal" placeholder="0" defaultValue={m ? String(Number(m.min_quantity)).replace(".", ",") : ""} /></Field>
          <Field label="Nákupná cena" name="purchase_price" error={e.purchase_price}><Input name="purchase_price" inputMode="decimal" defaultValue={m?.purchase_price ? String(Number(m.purchase_price)).replace(".", ",") : ""} /></Field>
        </div>
        <details open={!!m} className="text-sm"><summary className="cursor-pointer text-accent-700">Ďalšie údaje</summary><div className="mt-3 flex flex-col gap-3">
          <div className="grid grid-cols-2 gap-3"><Field label="Výrobca" name="manufacturer" error={e.manufacturer}><Input name="manufacturer" maxLength={200} defaultValue={m?.manufacturer ?? ""} /></Field>
            <Field label="Katalógové číslo" name="catalog_number" error={e.catalog_number}><Input name="catalog_number" maxLength={100} defaultValue={m?.catalog_number ?? ""} /></Field></div>
          <div className="grid grid-cols-2 gap-3"><Field label="Výrobné číslo (náradie)" name="serial_number" error={e.serial_number}><Input name="serial_number" maxLength={100} defaultValue={m?.serial_number ?? ""} /></Field>
            <Field label="Typ nákladu" name="cost_type" error={e.cost_type}><Select key={m?.cost_type} name="cost_type" defaultValue={m?.cost_type ?? "material"}>{COST_TYPES.map((c) => <option key={c} value={c}>{COST_TYPE_LABEL[c]}</option>)}</Select></Field></div>
          <Field label="Dodávateľ" name="supplier_id" error={e.supplier_id}><Select key={m?.supplier_id} name="supplier_id" defaultValue={m?.supplier_id ?? ""}><Opts list={suppliers} none="—" /></Select></Field>
          <Field label="Obvyklá pozícia" name="default_location_id" error={e.default_location_id} hint="Ponúkne sa pri príjme."><Select key={m?.default_location_id} name="default_location_id" defaultValue={m?.default_location_id ?? ""}><Opts list={locations} none="—" /></Select></Field>
          <Field label="Určené pre stavbu" name="project_id" error={e.project_id}><Select key={m?.project_id} name="project_id" defaultValue={m?.project_id ?? ""}><Opts list={projects} none="—" /></Select></Field>
          <Field label="Technické parametre" name="technical_params" error={e.technical_params}><Textarea name="technical_params" maxLength={4000} defaultValue={m?.technical_params ?? ""} /></Field>
          <Field label="Poznámka" name="note" error={e.note}><Input name="note" maxLength={2000} defaultValue={m?.note ?? ""} /></Field>
          <Check name="requires_approval" label="Citlivá položka: výdaj a presun vyžaduje schválenie" on={m?.requires_approval} />
          {m && <Check name="inactive" label="Vyradiť z katalógu (história ostane)" on={!m.is_active} />}
        </div></details>
      </>}
    </ResettingForm>
  );
}
export function ReverseForm({ movementId }: { movementId: string }) {
  const [state, action] = useActionState(reverseMovement, undefined);
  return (
    <details className="text-xs"><summary className="cursor-pointer text-accent-700">Storno</summary>
      <form action={action} className="mt-2 flex items-start gap-2"><input type="hidden" name="movement_id" value={movementId} />
        <input name="reason" required minLength={3} maxLength={500} placeholder="Dôvod storna" aria-label="Dôvod storna" className="min-h-9 w-40 rounded border border-slate-300 px-2" />
        <SubmitButton variant="secondary" className="min-h-9 px-2 text-xs" pendingText="…">Stornovať</SubmitButton></form>
      {state && !state.ok && <div className="mt-1"><FormMessage state={state} /></div>}
    </details>
  );
}
export function DecisionForm({ requestId }: { requestId: string }) {
  const [state, action] = useActionState(decideRequest, undefined);
  return (
    <form action={action} className="flex flex-col gap-2"><input type="hidden" name="request_id" value={requestId} />
      <Input name="note" id={`note-${requestId}`} maxLength={500} placeholder="Poznámka (pri zamietnutí povinná)" aria-label="Poznámka k rozhodnutiu" />
      <div className="flex gap-2"><SubmitButton name="approve" value="true">Schváliť</SubmitButton><SubmitButton name="approve" value="false" variant="secondary">Zamietnuť</SubmitButton></div>
      {state && !state.ok && <FormMessage state={state} />}
    </form>
  );
}

export function InventoryForm({ inventory: i, warehouses, zones, locations, materials, people, categories, today }: {
  inventory?: Inventory; warehouses: Option[]; zones: Zone[]; locations: StockLocation[]; materials: Option[]; people: Option[]; categories: string[]; today: string;
}) {
  const [wh, setWh] = useState(i?.warehouse_id ?? warehouses[0]?.id ?? "");
  const [scope, setScope] = useState(i?.scope ?? "full");
  const multi = "min-h-40 w-full rounded-lg border border-slate-300 p-2 text-sm";
  return (
    <ResettingForm action={saveInventory} keep hidden={i ? { inventory_id: i.id, version: i.version } : undefined} submit={i ? "Uložiť zmeny" : "Naplánovať inventúru"}>
      {(e) => <>
        <Field label="Názov" name="name" error={e.name}><Input name="name" required minLength={2} maxLength={200} defaultValue={i?.name ?? ""} placeholder="Ročná inventúra" /></Field>
        <div className="grid grid-cols-2 gap-3">
          <Field label="Sklad" name="warehouse_id" error={e.warehouse_id}><Select name="warehouse_id" value={wh} onChange={(x) => setWh(x.target.value)}><Opts list={warehouses} /></Select></Field>
          <Field label="Druh" name="kind"><Select name="kind" defaultValue={i?.kind ?? "regular"}><option value="regular">Riadna</option><option value="extraordinary">Mimoriadna</option></Select></Field>
        </div>
        <Field label="Rozsah" name="scope" error={e.scope ?? e._}><Select name="scope" value={scope} onChange={(x) => setScope(x.target.value)}>{Object.entries(INVENTORY_SCOPE).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Select></Field>
        {scope === "category" && <Field label="Kategória" name="scope_category"><Select name="scope_category" required defaultValue={i?.scope_category ?? ""}><Opts none="— vyberte —" list={categories.map((c) => ({ id: c, label: c }))} /></Select></Field>}
        {scope === "zone" && <Field label="Zóna" name="scope_zone_id"><Select name="scope_zone_id" required defaultValue={i?.scope_zone_id ?? ""}><Opts none="— vyberte —" list={zones.filter((z) => z.warehouse_id === wh).map((z) => ({ id: z.id, label: `${z.code} · ${z.name}` }))} /></Select></Field>}
        {scope === "location" && <Field label="Pozícia" name="scope_location_id"><Select name="scope_location_id" required defaultValue={i?.scope_location_id ?? ""}><Opts none="— vyberte —" list={locations.filter((l) => l.warehouse_id === wh).map((l) => ({ id: l.id, label: l.code }))} /></Select></Field>}
        {scope === "items" && <Field label="Položky" name="scope_materials" hint="Viac položiek označíte s klávesom Ctrl (na Macu Cmd)."><select id="scope_materials" name="scope_materials" multiple required defaultValue={i?.scope_materials ?? []} className={multi}><Opts list={materials} /></select></Field>}
        <div className="grid grid-cols-2 gap-3"><Field label="Začiatok" name="starts_on" error={e.starts_on}><Input name="starts_on" type="date" required defaultValue={i?.starts_on ?? today} /></Field>
          <Field label="Termín ukončenia" name="deadline" error={e.deadline}><Input name="deadline" type="date" required defaultValue={i?.deadline ?? today} /></Field></div>
        <Field label="Zodpovední pracovníci" name="workers" hint="Bez výberu môže počítať každý s oprávnením."><select id="workers" name="workers" multiple defaultValue={i?.workers.map((w) => w.id) ?? []} className={multi}><Opts list={people} /></select></Field>
        <Field label="Opakovať každých (mesiacov)" name="repeat_months" error={e.repeat_months}><Input name="repeat_months" type="number" min={1} max={60} defaultValue={i?.repeat_months ?? ""} placeholder="neopakovať" /></Field>
        <Check name="blind" label="Skryť pracovníkom evidovaný stav počas počítania" on={i?.blind} />
        <Field label="Poznámka" name="note" error={e.note}><Input name="note" maxLength={2000} defaultValue={i?.note ?? ""} /></Field>
      </>}
    </ResettingForm>
  );
}
/** Počet jedného riadka. Nové číslo zápisu vznikne po každom úspechu, takže dvojklik nezapíše dvakrát. */
export function CountForm({ inventoryId, materialId, locationId, counted }: { inventoryId: string; materialId: string; locationId: string | null; counted: string | null }) {
  const [cid, setCid] = useState(newId);
  const [state, action] = useActionState(async (s: Awaited<ReturnType<typeof countLine>> | undefined, fd: FormData) => {
    const r = await countLine(s, fd);
    if (r.ok) setCid(newId());
    return r;
  }, undefined);
  return (
    <form action={action} className="flex flex-wrap items-center justify-end gap-2">
      <input type="hidden" name="count_id" value={cid} /><input type="hidden" name="inventory_id" value={inventoryId} /><input type="hidden" name="material_id" value={materialId} />{locationId && <input type="hidden" name="location_id" value={locationId} />}
      <input name="quantity" required inputMode="decimal" aria-label="Napočítané množstvo" key={counted} defaultValue={counted === null ? "" : String(Number(counted)).replace(".", ",")} className="min-h-10 w-24 rounded-lg border border-slate-300 px-2 text-right text-sm" />
      <SubmitButton variant="secondary" className="min-h-10 px-3" pendingText="…">Zapísať</SubmitButton>
      {state && !state.ok && <div className="w-full"><FormMessage state={state} /></div>}
    </form>
  );
}
export function ExtraCountForm({ inventoryId, materials, locations }: { inventoryId: string; materials: Option[]; locations: Option[] }) {
  const [cid, setCid] = useState(newId);
  return (
    <ResettingForm submit="Zapísať nájdenú položku" variant="secondary" hidden={{ inventory_id: inventoryId, count_id: cid }} action={async (s, fd) => { const r = await countLine(s, fd); if (r.ok) setCid(newId()); return r; }}>
      {(e) => <>
        <Field label="Položka" name="material_id" error={e.material_id}><Select name="material_id" required defaultValue=""><Opts list={materials} none="— vyberte —" /></Select></Field>
        <div className="grid grid-cols-2 gap-3">{locations.length > 0 && <Field label="Pozícia" name="location_id" error={e.location_id}><Select name="location_id" defaultValue=""><Opts list={locations} none="bez pozície" /></Select></Field>}
          <Field label="Množstvo" name="quantity" error={e.quantity}><Input name="quantity" required inputMode="decimal" /></Field></div>
      </>}
    </ResettingForm>
  );
}
export function ApproveInventoryForm({ inventoryId, version, unchecked }: { inventoryId: string; version: number; unchecked: number }) {
  return <ResettingForm action={approveInventory} hidden={{ inventory_id: inventoryId, version }} submit="Schváliť rozdiely a opraviť stav">{(e) => <>
    {unchecked > 0 && <Check name="missing_as_zero" label={`Neskontrolované položky (${unchecked}) vyhlásiť za nenájdené. Bez označenia ostane ich stav nezmenený.`} />}
    <Field label="Poznámka" name="note" error={e.note}><Input name="note" id="approve-note" maxLength={1000} /></Field></>}</ResettingForm>;
}
export function ReopenForm({ inventoryId, lines }: { inventoryId: string; lines: Option[] }) {
  return <ResettingForm action={reopenInventory} hidden={{ inventory_id: inventoryId }} submit="Vrátiť na prepočítanie" variant="secondary">{(e) => <>
    <Field label="Položky na nové spočítanie" name="line_ids"><select id="line_ids" name="line_ids" multiple className="min-h-32 w-full rounded-lg border border-slate-300 p-2 text-sm"><Opts list={lines} /></select></Field>
    <Field label="Pokyn pre pracovníkov" name="note" error={e.note}><Input name="note" id="reopen-note" maxLength={1000} /></Field></>}</ResettingForm>;
}
export function CancelInventoryForm({ inventoryId }: { inventoryId: string }) {
  return <ResettingForm action={cancelInventory} hidden={{ inventory_id: inventoryId }} submit="Zrušiť inventúru" variant="danger">{(e) => <Field label="Dôvod" name="reason" error={e.reason}><Input name="reason" id="cancel-reason" required minLength={3} maxLength={500} /></Field>}</ResettingForm>;
}
export function SettingsForm({ s }: { s: StockSettings }) {
  const n = (v: string | null) => (v === null ? "" : String(Number(v)).replace(".", ","));
  return (
    <ResettingForm action={saveStockSettings} keep hidden={{ version: s.version }} submit="Uložiť pravidlá">
      {(e) => <>
        <Field label="Schvaľovať výdaj od hodnoty (€)" name="approval_value" error={e.approval_value} hint="Prázdne = podľa hodnoty sa neschvaľuje. Platí pre osoby bez oprávnenia schvaľovať."><Input name="approval_value" inputMode="decimal" defaultValue={n(s.approval_value)} /></Field>
        <Check name="approve_writeoff" label="Odpis vyžaduje schválenie" on={s.approve_writeoff} /><Check name="approve_complaint" label="Reklamácia vyžaduje schválenie" on={s.approve_complaint} />
        <Check name="separate_approver" label="Inventúru musí schváliť iná osoba, než ktorá počítala" on={s.separate_approver} />
        <Field label="Upozorniť na inventúrny rozdiel položky od (€)" name="inventory_diff_value" error={e.inventory_diff_value}><Input name="inventory_diff_value" inputMode="decimal" required defaultValue={n(s.inventory_diff_value)} /></Field>
        <Field label="Neobvyklý výdaj: násobok priemeru" name="unusual_factor" error={e.unusual_factor}><Input name="unusual_factor" inputMode="decimal" required defaultValue={n(s.unusual_factor)} /></Field>
        <Field label="Dlho nepoužité po (dňoch)" name="unused_days" error={e.unused_days}><Input name="unused_days" type="number" min={14} max={3650} required defaultValue={s.unused_days} /></Field>
        <Field label="Upozorniť na nepotvrdené prevzatie po (dňoch)" name="confirm_days" error={e.confirm_days} hint="Prázdne = neupozorňovať"><Input name="confirm_days" type="number" min={0} max={90} defaultValue={s.confirm_days ?? ""} /></Field>
        <Field label="Návrh nákupu na obdobie (dní)" name="horizon_days" error={e.horizon_days}><Input name="horizon_days" type="number" min={7} max={180} required defaultValue={s.horizon_days} /></Field>
      </>}
    </ResettingForm>
  );
}
export function NeedForm({ projectId, materials, activities }: { projectId: string; materials: Option[]; activities: Option[] }) {
  return (
    <ResettingForm action={createNeed} hidden={{ project_id: projectId }} submit="Naplánovať potrebu" variant="secondary">
      {(e) => <>
        <Field label="Položka" name="material_id" error={e.material_id}><Select name="material_id" required defaultValue=""><Opts list={materials} none="— vyberte —" /></Select></Field>
        <Field label="Množstvo" name="quantity" error={e.quantity}><Input name="quantity" required inputMode="decimal" /></Field>
        <Field label="Činnosť harmonogramu" name="activity_id" error={e.activity_id} hint="Termín sa prevezme zo začiatku činnosti a posunie sa s ňou."><Select name="activity_id" defaultValue=""><Opts list={activities} none="— bez činnosti —" /></Select></Field>
        <Field label="Alebo termín" name="needed_on" error={e.needed_on ?? e._}><Input name="needed_on" type="date" /></Field>
      </>}
    </ResettingForm>
  );
}
