"use server";
import { api, ApiError, type FormState } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import { bool, id, localDateTime, num, run, text, UUID } from "@/lib/form-data";

const org = async () => (await getActiveMembership()).membership.organization_id;
const optId = (fd: FormData, key: string) => (text(fd, key) ? id(fd, key) : null);

function vehicleBody(fd: FormData) {
  return {
    code: text(fd, "code") ?? "", name: text(fd, "name") ?? "", category: text(fd, "category") ?? "", manufacturer: text(fd, "manufacturer"), model: text(fd, "model"),
    year: text(fd, "year") ? Number(text(fd, "year")) : null, plate: text(fd, "plate"), serial_number: text(fd, "serial_number"), vin: text(fd, "vin"), fuel_type: text(fd, "fuel_type") ?? "diesel",
    tank_liters: num(fd, "tank_liters"), avg_consumption_km: num(fd, "avg_consumption_km"), avg_consumption_hour: num(fd, "avg_consumption_hour"), odometer_km: num(fd, "odometer_km") ?? "0",
    engine_hours: num(fd, "engine_hours") ?? "0", ownership: text(fd, "ownership") ?? "own", responsible_employee_id: optId(fd, "responsible_employee_id"), location_text: text(fd, "location_text"),
    tech_state: text(fd, "tech_state") ?? "ok", purchase_price: num(fd, "purchase_price"), purchase_date: text(fd, "purchase_date"), note: text(fd, "note"),
    tracking_enabled: bool(fd, "tracking_enabled"), track_outside_hours: bool(fd, "track_outside_hours"),
  };
}

export async function saveVehicle(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const version = text(fd, "version");
  if (version) return run(() => api(`/fleet/vehicles/${id(fd, "vehicle_id")}`, { method: "PATCH", body: { ...vehicleBody(fd), version: Number(version) } }), "Karta vozidla bola uložená.");
  const o = await org();
  return run(() => api(`/organizations/${o}/fleet/vehicles`, { method: "POST", body: vehicleBody(fd) }), "Vozidlo bolo pridané.");
}
export async function setVehicleActive(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/fleet/vehicles/${id(fd, "vehicle_id")}`, { method: "PATCH", body: { is_active: bool(fd, "active"), version: Number(fd.get("version")) } }), "Stav vozidla bol zmenený.");
}
export async function assignVehicle(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/fleet/vehicles/${id(fd, "vehicle_id")}/assign`, {
    method: "POST", body: { project_id: optId(fd, "project_id"), driver_employee_id: optId(fd, "driver_employee_id"), note: text(fd, "note") },
  }), "Pridelenie bolo uložené.");
}

export async function createTrip(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/fleet/vehicles/${id(fd, "vehicle_id")}/trips`, {
    method: "POST",
    body: {
      started_at: localDateTime(fd, "started_at"), ended_at: localDateTime(fd, "ended_at"), start_place: text(fd, "start_place"), end_place: text(fd, "end_place"),
      odometer_start: num(fd, "odometer_start"), odometer_end: num(fd, "odometer_end"), reported_km: num(fd, "reported_km"), project_id: optId(fd, "project_id"),
      purpose: text(fd, "purpose"), is_private: bool(fd, "is_private"),
    },
  }), "Jazda bola zapísaná.");
}
export async function updateTrip(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const manager = bool(fd, "manager");
  return run(() => api(`/fleet/trips/${id(fd, "trip_id")}`, {
    method: "PATCH",
    body: {
      version: Number(fd.get("version")), reason: text(fd, "reason"), purpose: text(fd, "purpose"), project_id: optId(fd, "project_id"), reported_km: num(fd, "reported_km"),
      start_place: text(fd, "start_place"), end_place: text(fd, "end_place"), is_private: bool(fd, "is_private"),
      ...(manager ? { corrected_km: num(fd, "corrected_km"), driver_employee_id: optId(fd, "driver_employee_id") } : {}),
    },
  }), "Jazda bola opravená.");
}
export async function cancelTrip(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/fleet/trips/${id(fd, "trip_id")}`, { method: "PATCH", body: { version: Number(fd.get("version")), status: "cancelled", reason: text(fd, "reason") } }), "Jazda bola zrušená.");
}

export async function addFuel(_: FormState | undefined, fd: FormData): Promise<FormState> {
  let alerts: string[] = [];
  const project = String(fd.get("project_id") ?? "auto");
  return run(async () => {
    const r = await api<{ id: string; alerts: { message: string }[] }>(`/fleet/vehicles/${id(fd, "vehicle_id")}/fuel`, {
      method: "POST",
      body: {
        fueled_at: localDateTime(fd, "fueled_at"), liters: num(fd, "liters") ?? "", price_per_liter: num(fd, "price_per_liter"), total_net: num(fd, "total_net"),
        station: text(fd, "station"), odometer_km: num(fd, "odometer_km"), engine_hours: num(fd, "engine_hours"), full_tank: bool(fd, "full_tank"),
        ...(text(fd, "fuel_type") ? { fuel_type: text(fd, "fuel_type") } : {}),
        document_number: text(fd, "document_number"), on_invoice: bool(fd, "on_invoice"), note: text(fd, "note"), client_id: text(fd, "client_id"),
        // „auto“ = stavba podľa pridelenia vozidla v čase tankovania; prázdne = réžia firmy.
        ...(project === "auto" ? {} : { project_id: UUID.test(project) ? project : null }),
      },
    });
    alerts = r.alerts.map((a) => a.message);
  }, () => "Tankovanie bolo zapísané." + (alerts.length ? " Na preverenie: " + alerts.join(" ") : ""));
}

export async function addCost(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/fleet/vehicles/${id(fd, "vehicle_id")}/costs`, {
    method: "POST",
    body: {
      kind: text(fd, "kind"), cost_date: text(fd, "cost_date"), amount: num(fd, "amount") ?? "", supplier_name: text(fd, "supplier_name"), document_number: text(fd, "document_number"),
      description: text(fd, "description") ?? "", on_invoice: bool(fd, "on_invoice"), project_id: optId(fd, "project_id"), budget_code: text(fd, "budget_code"),
    },
  }), "Náklad bol zapísaný.");
}
export async function cancelCost(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/fleet/costs/${id(fd, "cost_id")}/cancel`, { method: "POST", body: { reason: text(fd, "reason") ?? "" } }), "Náklad bol zrušený.");
}
export type Proposal = { items: { project_id: string; amount: string; weight: string }[]; unassigned: string };
export async function proposeAllocation(costId: string, basis: "km" | "hours"): Promise<{ ok: true; proposal: Proposal } | { ok: false; message: string }> {
  if (!UUID.test(costId)) return { ok: false, message: "Neplatný náklad." };
  try {
    return { ok: true, proposal: await api<Proposal>(`/fleet/costs/${costId}/allocation-proposal`, { query: { basis } }) };
  } catch (e) {
    if (e instanceof ApiError) return { ok: false, message: e.message };
    throw e;
  }
}
export async function allocateCost(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const projects = fd.getAll("alloc_project").map(String);
  const amounts = fd.getAll("alloc_amount").map((v) => String(v).replace(/[\s\u00a0]/g, "").replace(",", "."));
  const items = projects.map((p, i) => ({ project_id: p, amount: amounts[i] })).filter((i) => UUID.test(i.project_id) && i.amount !== "" && Number(i.amount) !== 0);
  return run(() => api(`/fleet/costs/${id(fd, "cost_id")}/allocations`, { method: "PUT", body: { version: Number(fd.get("version")), items } }), "Rozdelenie nákladu bolo uložené a premietlo sa do stavieb.");
}

export async function planMaintenance(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const n = (k: string) => (text(fd, k) ? Number(num(fd, k)) : null);
  return run(() => api(`/fleet/vehicles/${id(fd, "vehicle_id")}/maintenance`, {
    method: "POST",
    body: {
      kind: text(fd, "kind"), title: text(fd, "title") ?? "", due_date: text(fd, "due_date"), due_km: num(fd, "due_km"), due_hours: num(fd, "due_hours"),
      interval_months: n("interval_months"), interval_km: n("interval_km"), interval_hours: n("interval_hours"), fault_id: optId(fd, "fault_id"), note: text(fd, "note"),
    },
  }), "Termín bol naplánovaný.");
}
export async function completeMaintenance(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/fleet/maintenance/${id(fd, "maintenance_id")}/complete`, {
    method: "POST",
    body: {
      version: Number(fd.get("version")), done_date: text(fd, "done_date"), done_km: num(fd, "done_km"), done_hours: num(fd, "done_hours"), cost_net: num(fd, "cost_net"),
      supplier_name: text(fd, "supplier_name"), document_number: text(fd, "document_number"), on_invoice: bool(fd, "on_invoice"), project_id: optId(fd, "project_id"), note: text(fd, "note"),
    },
  }), "Servis bol zapísaný. Ak má opakovanie, ďalší termín je naplánovaný.");
}
export async function cancelMaintenance(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/fleet/maintenance/${id(fd, "maintenance_id")}`, { method: "PATCH", body: { version: Number(fd.get("version")), status: "cancelled" } }), "Termín bol zrušený.");
}

export async function reportFault(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/fleet/vehicles/${id(fd, "vehicle_id")}/faults`, {
    method: "POST", body: { title: text(fd, "title") ?? "", description: text(fd, "description"), severity: text(fd, "severity") ?? "medium" },
  }), "Porucha bola nahlásená správcovi vozového parku.");
}
export async function updateFault(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/fleet/faults/${id(fd, "fault_id")}`, {
    method: "PATCH", body: { version: Number(fd.get("version")), status: text(fd, "status"), resolution: text(fd, "resolution") },
  }), "Stav poruchy bol zmenený.");
}
export async function addWork(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/fleet/vehicles/${id(fd, "vehicle_id")}/work-logs`, {
    method: "POST",
    body: {
      project_id: id(fd, "project_id"), work_date: text(fd, "work_date"), hours: num(fd, "hours") ?? "", idle_hours: num(fd, "idle_hours") ?? "0",
      operator_employee_id: optId(fd, "operator_employee_id"), description: text(fd, "description"),
    },
  }), "Motohodiny boli zapísané.");
}
export async function archiveWork(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/fleet/work-logs/${id(fd, "log_id")}/archive`, { method: "POST", body: { is_active: false, version: Number(fd.get("version")) } }), "Zápis bol zrušený.");
}
export async function resolveAlert(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/fleet/alerts/${id(fd, "alert_id")}/resolve`, { method: "POST", body: { reason: text(fd, "reason") ?? "" } }), "Upozornenie bolo uzavreté.");
}

export async function saveSettings(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const o = await org();
  const n = (k: string) => Number(num(fd, k));
  return run(() => api(`/organizations/${o}/fleet/settings`, {
    method: "PATCH",
    body: {
      version: Number(fd.get("version")), tracking_enabled: bool(fd, "tracking_enabled"), purpose: text(fd, "purpose"), legal_basis: text(fd, "legal_basis"), workers_informed_on: text(fd, "workers_informed_on"),
      work_days: fd.getAll("work_days").map(Number), work_from: text(fd, "work_from"), work_to: text(fd, "work_to"), retention_days: n("retention_days"), trip_location_days: n("trip_location_days"),
      offline_minutes: n("offline_minutes"), trip_gap_minutes: n("trip_gap_minutes"), min_trip_km: num(fd, "min_trip_km"), km_tolerance_pct: num(fd, "km_tolerance_pct"),
      consumption_tolerance_pct: num(fd, "consumption_tolerance_pct"), fuel_drop_liters: num(fd, "fuel_drop_liters"), warn_days: n("warn_days"), warn_km: n("warn_km"), warn_hours: n("warn_hours"),
    },
  }), "Pravidlá boli uložené.");
}
export async function acknowledgeNotice(): Promise<FormState> {
  const o = await org();
  return run(() => api(`/organizations/${o}/fleet/notice-ack`, { method: "POST" }), "Ďakujeme, potvrdenie bolo uložené.");
}

/** Token sa zobrazí iba raz, hneď po vytvorení; server ho neskôr nevie vypísať. */
export type TokenState = FormState & { token?: string };
export async function saveDevice(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const o = await org();
  const body = { external_id: text(fd, "external_id") ?? "", name: text(fd, "name"), vehicle_id: optId(fd, "vehicle_id"), fuel_source: text(fd, "fuel_source") ?? "gps" };
  if (text(fd, "device_id")) {
    return run(() => api(`/fleet/devices/${id(fd, "device_id")}`, { method: "PATCH", body: { ...body, is_active: bool(fd, "is_active"), version: Number(fd.get("version")) } }), "Zariadenie bolo uložené.");
  }
  return run(() => api(`/organizations/${o}/fleet/devices`, { method: "POST", body }), "Zariadenie bolo pridané. Teraz mu vytvorte token alebo ho pripojte cez bránu.");
}
export async function rotateToken(_: TokenState | undefined, fd: FormData): Promise<TokenState> {
  let token = "";
  const r = await run(async () => { token = (await api<{ token: string }>(`/fleet/devices/${id(fd, "device_id")}/token`, { method: "POST" })).token; }, "Token bol vytvorený. Skopírujte si ho, znova sa nezobrazí.");
  return r.ok ? { ...r, token } : r;
}
export async function createGateway(_: TokenState | undefined, fd: FormData): Promise<TokenState> {
  const o = await org();
  let token = "";
  const r = await run(async () => {
    token = (await api<{ token: string }>(`/organizations/${o}/fleet/gateways`, { method: "POST", body: { name: text(fd, "name") ?? "", kind: text(fd, "kind") ?? "webhook" } })).token;
  }, "Brána bola vytvorená. Skopírujte si token, znova sa nezobrazí.");
  return r.ok ? { ...r, token } : r;
}
export async function setGatewayActive(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/fleet/gateways/${id(fd, "gateway_id")}`, { method: "PATCH", body: { is_active: bool(fd, "active"), version: Number(fd.get("version")) } }), "Brána bola upravená.");
}
export async function importPositions(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const file = fd.get("file");
  if (!(file instanceof File) || file.size === 0) return { ok: false, message: "Vyberte súbor CSV." };
  if (file.size > 4 * 1024 * 1024) return { ok: false, message: "CSV môže mať najviac 4 MB." };
  const body = new FormData();
  body.set("file", file);
  let msg = "";
  return run(async () => {
    const r = await api<{ accepted: number; duplicates: number; rejected: number; suppressed: number }>(`/fleet/devices/${id(fd, "device_id")}/import`, { method: "POST", body });
    msg = `Uložené: ${r.accepted}, duplicity: ${r.duplicates}, odmietnuté: ${r.rejected}, mimo prevádzkového času: ${r.suppressed}.`;
  }, () => msg);
}

export type StartUpload = { ok: true; ticket: { file_id: string; upload_url: string; method: string; headers: Record<string, string> } } | { ok: false; message: string };
export async function startFleetUpload(vehicleId: string, kind: string, refId: string | null, name: string, mime: string, size: number): Promise<StartUpload> {
  try {
    if (!UUID.test(vehicleId) || (refId && !UUID.test(refId))) return { ok: false, message: "Neplatné vozidlo." };
    return { ok: true, ticket: await api(`/fleet/vehicles/${vehicleId}/files`, { method: "POST", body: { kind, ref_id: refId, file_name: name, mime_type: mime, size_bytes: size } }) };
  } catch (e) {
    if (e instanceof ApiError) return { ok: false, message: e.message };
    throw e;
  }
}
export async function completeFleetUpload(fileId: string): Promise<FormState> {
  if (!UUID.test(fileId)) return { ok: false, message: "Neplatný súbor." };
  return run(() => api(`/fleet/files/${fileId}/complete`, { method: "POST" }), "Súbor bol nahraný.");
}
export async function archiveFleetFile(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return run(() => api(`/fleet/files/${id(fd, "file_id")}/archive`, { method: "POST" }), "Súbor bol odstránený z karty.");
}
