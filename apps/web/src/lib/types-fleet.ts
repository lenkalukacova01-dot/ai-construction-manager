export type VehicleState = "moving" | "idle" | "off" | "offline";
export type Vehicle = {
  id: string; code: string; name: string; category: string; manufacturer: string | null; model: string | null; year: number | null; plate: string | null;
  serial_number: string | null; vin: string | null; fuel_type: string; tank_liters: string | null; avg_consumption_km: string | null; avg_consumption_hour: string | null;
  odometer_km: string; engine_hours: string; ownership: string; responsible_employee_id: string | null; responsible_name: string | null;
  driver_employee_id: string | null; driver_name: string | null; project_id: string | null; project_number: string | null; project_name: string | null;
  location_text: string | null; tech_state: string; purchase_date: string | null; currency: string; note: string | null; tracking_enabled: boolean;
  track_outside_hours: boolean; is_active: boolean; version: number;
};
export type FleetFile = { id: string; kind: string; title: string | null; file_name: string; mime_type: string; size_bytes: number; created_at: string };
export type VehicleDetail = Vehicle & {
  purchase_price: string | null; can_locate: boolean; can_cost: boolean; is_own: boolean; can_manage: boolean; files: FleetFile[];
  assignments: { id: string; project_id: string | null; project_number: string | null; project_name: string | null; driver_name: string | null; valid_from: string; valid_to: string | null; note: string | null }[];
};
export type LiveVehicle = {
  vehicle_id: string; state: VehicleState; paused: boolean; recorded_at: string | null; lat: number | null; lng: number | null; speed_kmh: number | null; heading: number | null;
  ignition: boolean | null; fuel_liters: string | null; code: string; name: string; plate: string | null; category: string; project_id: string | null;
  project_number: string | null; project_name: string | null; driver_employee_id: string | null; driver_name: string | null;
};
export type RoutePoint = { recorded_at: string; lat: number; lng: number; speed_kmh: number | null; ignition: boolean | null };
export type Trip = {
  id: string; vehicle_id: string; vehicle_code: string | null; vehicle_name: string | null; source: "gps" | "manual"; status: string; started_at: string; ended_at: string;
  start_lat: number | null; start_lng: number | null; end_lat: number | null; end_lng: number | null; start_place: string | null; end_place: string | null;
  distance_km: string; gps_km: string | null; odometer_start: string | null; odometer_end: string | null; odometer_km: string | null; reported_km: string | null; corrected_km: string | null;
  max_speed_kmh: string | null; avg_speed_kmh: string | null; duration_seconds: number; signal_gap: boolean; driver_employee_id: string | null; driver_name: string | null;
  project_id: string | null; project_number: string | null; project_name: string | null; purpose: string | null; is_private: boolean; edited: boolean; km_mismatch: boolean; version: number;
};
export type TripDetail = Trip & { route: RoutePoint[]; corrections: { reason: string; changes: Record<string, unknown>; created_at: string; author: string | null }[] };
export type KmRow = { period: string; vehicle_id: string; vehicle_code: string; vehicle_name: string; trips: number; km: string; gps_km: string | null; odometer_km: string | null; reported_km: string | null; private_km: string | null; duration_seconds: number };
export type Fuel = {
  id: string; vehicle_id: string; vehicle_code: string; vehicle_name: string; fueled_at: string; station: string | null; fuel_type: string; liters: string; price_per_liter: string; total_net: string;
  currency: string; odometer_km: string | null; engine_hours: string | null; full_tank: boolean; document_number: string | null; on_invoice: boolean; project_number: string | null; note: string | null;
  status: string; cancel_reason: string | null; driver_name: string | null; km: string | null; liters_100km: string | null; liters_hour: string | null; cost_id: string | null; sensor_liters: string | null; receipt_file_id: string | null;
};
export type FuelLevel = { readings: { recorded_at: string; liters: string }[]; events: { id: string; kind: "rise" | "drop"; started_at: string; ended_at: string; liters: string; level_after: string; fuel_record_id: string | null }[] };
export type FleetCost = {
  id: string; vehicle_id: string; vehicle_code: string; vehicle_name: string; kind: string; cost_date: string; amount: string; currency: string; supplier_name: string | null; document_number: string | null;
  description: string; on_invoice: boolean; status: string; cancel_reason: string | null; version: number;
  allocations: { project_id: string; project_number: string | null; project_name: string | null; amount: string; budget_code: string | null }[];
};
export type Maintenance = {
  id: string; vehicle_id: string; vehicle_code: string; vehicle_name: string; kind: string; title: string; status: "planned" | "done" | "cancelled"; due_date: string | null; due_km: string | null; due_hours: string | null;
  interval_months: number | null; interval_km: number | null; interval_hours: number | null; done_date: string | null; done_km: string | null; done_hours: string | null; supplier_name: string | null; document_number: string | null;
  cost_net: string | null; currency: string; note: string | null; version: number; due_state: string;
};
export type Fault = {
  id: string; vehicle_id: string; vehicle_code: string; vehicle_name: string; title: string; description: string | null; severity: "low" | "medium" | "critical"; status: "open" | "in_service" | "resolved";
  resolution: string | null; created_at: string; reported_by: string | null; version: number; file_ids: string[];
};
export type WorkLog = { id: string; vehicle_id: string; vehicle_code: string; vehicle_name: string; project_number: string | null; project_name: string | null; work_date: string; hours: string; idle_hours: string; operator_name: string | null; description: string | null; version: number };
export type EconomyRow = {
  vehicle_id: string; code: string; name: string; category: string; currency: string; total: string; fuel: string; service: string; repair: string; tires: string; fees: string; other: string; liters: string; km: string; hours: string;
  idle_hours: string; days_used: number; cost_per_km: string | null; cost_per_hour: string | null; utilization_pct: string | null;
};
export type Economy = { date_from: string; date_to: string; available_days: number; vehicles: EconomyRow[]; months: { month: string; currency: string; total: string; fuel: string | null }[] };
export type FleetAlert = { id: string; vehicle_id: string; vehicle_code: string; vehicle_name: string; kind: string; message: string; trip_id: string | null; created_at: string; resolution: string | null; resolved_at: string | null; resolved_by: string | null };
export type Device = {
  id: string; external_id: string; name: string | null; vehicle_id: string | null; vehicle_code: string | null; vehicle_name: string | null; fuel_source: string; token_hint: string | null; is_active: boolean; last_seen_at: string | null;
  last_recorded_at: string | null; accepted_count: number; duplicate_count: number; rejected_count: number; suppressed_count: number; version: number;
};
export type Gateway = { id: string; name: string; kind: string; token_hint: string | null; is_active: boolean; last_seen_at: string | null; version: number };
export type FleetSettings = {
  tracking_enabled: boolean; purpose: string | null; legal_basis: string | null; workers_informed_on: string | null; notice_version: number; timezone: string; work_days: number[]; work_from: string; work_to: string;
  retention_days: number; trip_location_days: number; offline_minutes: number; trip_gap_minutes: number; min_trip_km: string; km_tolerance_pct: string; consumption_tolerance_pct: string; fuel_drop_liters: string;
  warn_days: number; warn_km: number; warn_hours: number; version: number; acknowledged: boolean;
};
export type FleetDashboard = {
  date_from: string; date_to: string; vehicle_count: number; states: Record<VehicleState, number>; km: { day: string; week: string; month: string; period: string }; maintenance_due: Maintenance[];
  maintenance_overdue: number; open_faults: number; open_alerts: number | null;
  costs: { total: string; fuel: string; service: string; liters: string; km: string; hours: string; currency: string; cost_per_km: string | null; utilization_pct: string | null } | null;
};
export type Option = { id: string; label: string };

export const CATEGORY: Record<string, string> = { car: "Osobné auto", van: "Dodávka", truck: "Nákladné auto", machine: "Pracovný stroj", forklift: "Vysokozdvižný vozík", excavator: "Rýpadlo / nakladač", trailer: "Príves / náves", rented: "Prenajatá mechanizácia" };
export const FUEL: Record<string, string> = { diesel: "Nafta", petrol: "Benzín", lpg: "LPG", cng: "CNG", electric: "Elektrina", hybrid: "Hybrid", none: "Bez pohonu" };
export const OWNERSHIP: Record<string, string> = { own: "Vlastné", leasing: "Leasing", rental: "Prenájom" };
export const TECH: Record<string, string> = { ok: "V poriadku", needs_service: "Potrebuje servis", broken: "Porucha", out_of_service: "Mimo prevádzky" };
export const TECH_TONE: Record<string, "ok" | "warn" | "crit" | "neutral"> = { ok: "ok", needs_service: "warn", broken: "crit", out_of_service: "neutral" };
export const STATE: Record<VehicleState, string> = { moving: "Jazda", idle: "Stojí", off: "Vypnuté", offline: "Offline" };
export const STATE_TONE: Record<VehicleState, "ok" | "warn" | "neutral" | "crit"> = { moving: "ok", idle: "warn", off: "neutral", offline: "crit" };
export const STATE_COLOR: Record<VehicleState, string> = { moving: "#16a34a", idle: "#ea8c0c", off: "#64748b", offline: "#dc2626" };
export const MAINT: Record<string, string> = { service: "Pravidelný servis", oil: "Olej a filtre", tires: "Pneumatiky", repair: "Oprava", parts: "Náhradné diely", stk: "STK", ek: "Emisná kontrola", inspection: "Technická prehliadka", revision: "Revízia", insurance: "Poistenie", leasing: "Leasingová zmluva", rental: "Nájomná zmluva", other: "Iné" };
export const COST_KIND: Record<string, string> = { fuel: "Palivo", service: "Servis", repair: "Oprava", tires: "Pneumatiky", insurance: "Poistenie", leasing: "Leasing", rental: "Prenájom", toll: "Mýto a parkovanie", inspection: "Kontrola / STK", other: "Iné" };
export const ALERT_KIND: Record<string, string> = { km_mismatch: "Rozdiel kilometrov", high_consumption: "Vysoká spotreba", fuel_drop: "Pokles paliva", refuel_mismatch: "Nesúlad tankovania", refuel_unusual: "Neobvyklé tankovanie", refuel_unrecorded: "Nezapísané tankovanie", device_offline: "Výpadok GPS" };
export const SEVERITY: Record<string, string> = { low: "Nízka", medium: "Stredná", critical: "Kritická" };
export const FAULT_STATUS: Record<string, string> = { open: "Otvorená", in_service: "V servise", resolved: "Vyriešená" };
