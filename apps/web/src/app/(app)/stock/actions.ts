"use server";
import { revalidatePath } from "next/cache";
import { api, ApiError, type FormState } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import { bool, id, num, run, text, UUID } from "@/lib/form-data";
import type { StartUpload, UploadTicket } from "@/components/direct-upload";
import type { Operation, OperationResult } from "@/lib/types-stock";

const org = async () => (await getActiveMembership()).membership.organization_id;
const optId = (fd: FormData, key: string) => (text(fd, key) ? id(fd, key) : null);
const version = (fd: FormData) => Number(fd.get("version"));
const coord = (fd: FormData, key: string) => { const v = num(fd, key); return v === null ? null : Number(v); };

export async function submitOperation(op: Operation): Promise<OperationResult> {
  try {
    const r = await api<{ status: string; doc_no: string | null; approval_reason: string | null }>(`/organizations/${await org()}/stock/operations`, { method: "POST", body: { ...op, source: "web" } });
    revalidatePath("/", "layout");
    return r.status === "pending" ? { ok: true, tone: "warn", message: `Odoslané na schválenie. ${r.approval_reason ?? ""} Stav skladu sa zmení až po schválení.` } : { ok: true, message: `Zapísané, doklad ${r.doc_no}.` };
  } catch (e) {
    if (e instanceof ApiError) return { ok: false, message: e.fieldErrors[0]?.message ?? e.message };
    throw e;
  }
}

function warehouseBody(fd: FormData) {
  return { code: text(fd, "code") ?? "", name: text(fd, "name") ?? "", address: text(fd, "address"), kind: text(fd, "kind") ?? "main", gps_lat: coord(fd, "gps_lat"), gps_lng: coord(fd, "gps_lng"),
    keeper_employee_id: optId(fd, "keeper_employee_id"), project_id: optId(fd, "project_id") };
}
export async function saveWarehouse(_: FormState | undefined, fd: FormData): Promise<FormState> {
  if (text(fd, "warehouse_id")) return run(() => api(`/warehouses/${id(fd, "warehouse_id")}`, { method: "PATCH", body: { ...warehouseBody(fd), is_active: !bool(fd, "inactive"), version: version(fd) } }), "Sklad bol uložený.");
  const o = await org();
  return run(() => api(`/organizations/${o}/warehouses`, { method: "POST", body: warehouseBody(fd) }), "Sklad bol založený.");
}
export async function createZone(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/warehouses/${id(fd, "warehouse_id")}/zones`, { method: "POST", body: { code: text(fd, "code") ?? "", name: text(fd, "name") ?? "" } }), "Zóna bola pridaná.");
}
export async function createLocation(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/warehouses/${id(fd, "warehouse_id")}/locations`, { method: "POST", body: { code: text(fd, "code") ?? "", zone_id: optId(fd, "zone_id"), rack: text(fd, "rack"), note: text(fd, "note") } }), "Pozícia bola pridaná a dostala QR kód.");
}
export async function updateLocation(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/stock/locations/${id(fd, "location_id")}`, { method: "PATCH", body: { code: text(fd, "code") ?? "", zone_id: optId(fd, "zone_id"), rack: text(fd, "rack"), note: text(fd, "note"), version: version(fd) } }), "Pozícia bola uložená. QR kód ostáva rovnaký.");
}
export async function archiveLocation(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/stock/locations/${id(fd, "location_id")}`, { method: "PATCH", body: { is_active: false, version: version(fd) } }), "Pozícia bola zrušená.");
}

export async function saveMaterial(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const body = {
    code: text(fd, "code") ?? "", name: text(fd, "name") ?? "", unit: text(fd, "unit") ?? "", cost_type: text(fd, "cost_type") ?? "material", min_quantity: num(fd, "min_quantity") ?? "0",
    item_type: text(fd, "item_type") ?? "consumable", category: text(fd, "category"), manufacturer: text(fd, "manufacturer"), catalog_number: text(fd, "catalog_number"), serial_number: text(fd, "serial_number"),
    purchase_price: num(fd, "purchase_price"), supplier_id: optId(fd, "supplier_id"), project_id: optId(fd, "project_id"), default_location_id: optId(fd, "default_location_id"),
    technical_params: text(fd, "technical_params"), note: text(fd, "note"), requires_approval: bool(fd, "requires_approval"),
  };
  if (text(fd, "material_id")) return run(() => api(`/materials/${id(fd, "material_id")}`, { method: "PATCH", body: { ...body, is_active: !bool(fd, "inactive"), version: version(fd) } }), "Karta položky bola uložená. QR kód ostáva rovnaký.");
  const o = await org();
  return run(() => api(`/organizations/${o}/materials`, { method: "POST", body }), "Položka bola pridaná a dostala QR kód.");
}
export async function reverseMovement(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/stock-movements/${id(fd, "movement_id")}/reverse`, { method: "POST", body: { reason: text(fd, "reason") ?? "" } }), "Pohyb bol stornovaný.");
}
export async function decideRequest(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const approve = fd.get("approve") === "true";
  return run(() => api(`/stock/requests/${id(fd, "request_id")}/decide`, { method: "POST", body: { approve, note: text(fd, "note") } }), approve ? "Schválené a zapísané." : "Žiadosť bola zamietnutá.");
}
export async function cancelRequest(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/stock/requests/${id(fd, "request_id")}/cancel`, { method: "POST" }), "Žiadosť bola stiahnutá.");
}
export async function confirmReceipt(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/stock/receipts/${id(fd, "movement_id")}/confirm`, { method: "POST" }), "Prevzatie bolo potvrdené.");
}

export async function saveInventory(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const scope = text(fd, "scope") ?? "full";
  const ids = (key: string) => fd.getAll(key).map(String).filter((v) => UUID.test(v));
  const body = {
    warehouse_id: text(fd, "warehouse_id"), name: text(fd, "name") ?? "", kind: text(fd, "kind") ?? "regular", scope, scope_category: scope === "category" ? text(fd, "scope_category") : null,
    scope_materials: scope === "items" ? ids("scope_materials") : null, scope_zone_id: scope === "zone" ? optId(fd, "scope_zone_id") : null, scope_location_id: scope === "location" ? optId(fd, "scope_location_id") : null,
    starts_on: text(fd, "starts_on"), deadline: text(fd, "deadline"), workers: ids("workers"), blind: bool(fd, "blind"), repeat_months: text(fd, "repeat_months") ? Number(text(fd, "repeat_months")) : null, note: text(fd, "note"),
  };
  if (text(fd, "inventory_id")) return run(() => api(`/stock/inventories/${id(fd, "inventory_id")}`, { method: "PUT", body: { ...body, version: version(fd) } }), "Inventúra bola upravená.");
  const o = await org();
  return run(() => api(`/organizations/${o}/stock/inventories`, { method: "POST", body }), "Inventúra bola naplánovaná.");
}
const invPost = (fd: FormData, what: string, message: string, body?: unknown) => run(() => api(`/stock/inventories/${id(fd, "inventory_id")}/${what}`, { method: "POST", body }), message);
export async function startInventory(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return invPost(fd, "start", "Počítanie sa začalo.");
}
export async function countLine(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return invPost(fd, "counts", "Zapísané.", { id: id(fd, "count_id"), material_id: id(fd, "material_id"), location_id: optId(fd, "location_id"), quantity: num(fd, "quantity") ?? "", mode: "set", note: text(fd, "note") });
}
export async function submitInventory(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return invPost(fd, "submit", "Inventúra bola odoslaná na schválenie.");
}
export async function reopenInventory(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return invPost(fd, "reopen", "Inventúra bola vrátená na prepočítanie.", { line_ids: fd.getAll("line_ids").map(String).filter((v) => UUID.test(v)), note: text(fd, "note") });
}
export async function approveInventory(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return invPost(fd, "approve", "Rozdiely boli schválené a opravné pohyby zapísané.", { version: version(fd), missing_as_zero: bool(fd, "missing_as_zero"), note: text(fd, "note") });
}
export async function cancelInventory(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return invPost(fd, "cancel", "Inventúra bola zrušená.", { reason: text(fd, "reason") ?? "" });
}

export async function saveStockSettings(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const o = await org();
  return run(() => api(`/organizations/${o}/stock/settings`, {
    method: "PATCH",
    body: { approval_value: num(fd, "approval_value"), approve_writeoff: bool(fd, "approve_writeoff"), approve_complaint: bool(fd, "approve_complaint"), separate_approver: bool(fd, "separate_approver"),
      inventory_diff_value: num(fd, "inventory_diff_value") ?? "0", unusual_factor: num(fd, "unusual_factor") ?? "4", unused_days: Number(fd.get("unused_days")),
      confirm_days: text(fd, "confirm_days") ? Number(text(fd, "confirm_days")) : null, horizon_days: Number(fd.get("horizon_days")), version: version(fd) },
  }), "Pravidlá skladu boli uložené.");
}

export async function createNeed(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/projects/${id(fd, "project_id")}/material-needs`, {
    method: "POST", body: { material_id: id(fd, "material_id"), quantity: num(fd, "quantity") ?? "", activity_id: optId(fd, "activity_id"), needed_on: text(fd, "needed_on"), note: text(fd, "note") },
  }), "Potreba materiálu bola naplánovaná.");
}
export async function archiveNeed(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/stock/needs/${id(fd, "need_id")}?version=${version(fd)}`, { method: "DELETE" }), "Plánovaná potreba bola zrušená.");
}

export async function startStockUpload(materialId: string, kind: string, requestId: string | null, name: string, mime: string, size: number): ReturnType<StartUpload> {
  try {
    if (!UUID.test(materialId) || (requestId && !UUID.test(requestId))) return { ok: false, message: "Neplatná položka." };
    return { ok: true, ticket: await api<UploadTicket>(`/materials/${materialId}/files`, { method: "POST", body: { kind, request_id: requestId, file_name: name, mime_type: mime, size_bytes: size } }) };
  } catch (e) {
    if (e instanceof ApiError) return { ok: false, message: e.message };
    throw e;
  }
}
export async function completeStockUpload(fileId: string): Promise<FormState> {
  if (!UUID.test(fileId)) return { ok: false, message: "Neplatný súbor." };
  return run(() => api(`/stock/files/${fileId}/complete`, { method: "POST" }), "Súbor bol nahraný.");
}
export async function archiveStockFile(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/stock/files/${id(fd, "file_id")}/archive`, { method: "POST" }), "Súbor bol odstránený z karty.");
}

export type LabelFilter = Record<string, string | number | boolean | string[] | null>;
export type LabelPreview = { items: { id: string; code: string; name: string; unit?: string; place: string | null; qr: string | null }[]; count: number; pages: number; columns: number; rows: number };
export async function previewLabels(filter: LabelFilter): Promise<{ ok: true; preview: LabelPreview } | { ok: false; message: string }> {
  try {
    return { ok: true, preview: await api<LabelPreview>(`/organizations/${await org()}/stock/labels`, { method: "POST", body: filter }) };
  } catch (e) {
    if (e instanceof ApiError) return { ok: false, message: e.fieldErrors[0]?.message ?? e.message };
    throw e;
  }
}
