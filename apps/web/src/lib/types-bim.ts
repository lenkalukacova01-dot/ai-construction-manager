/** Etapa 23: BIM / IFC model – typy odpovedí API. */
export type BimModel = {
  id: string; project_id: string; document_id: string; document_title: string; version_id: string; version_no: number;
  file_name: string; ifc_schema: string; ifc_project: string | null; element_count: number; truncated: boolean; link_count: number;
  created_at: string; created_by_name: string | null;
};
export type BimGroup = { key: string; count: number; length_m: number; area_m2: number; volume_m3: number; linked: number };
export type BimSummary = {
  model: BimModel; storeys: { name: string; elevation: number | null }[]; by_storey: BimGroup[]; by_class: BimGroup[];
  without_quantities: number; previous_model_id: string | null; can_manage: boolean; can_budget: boolean; can_schedule: boolean;
};
export type BimLink = { id: string; kind: "budget" | "activity"; target_id: string; code: string | null; name: string | null; unit: string | null; basis: string | null };
export type BimElement = {
  id: string; global_id: string; ifc_class: string; name: string | null; type_name: string | null; storey: string | null;
  material: string | null; length_m: number | null; area_m2: number | null; volume_m3: number | null; quantities: Record<string, number>;
  links: BimLink[];
};
export type BimElementPage = { total: number; items: BimElement[] };
export type BimTarget = { id: string; code: string | null; name: string; unit: string | null; quantity: number | null; group: string | null; basis: string | null };
export type BimBudgetRow = {
  budget_item_id: string; code: string; name: string; unit: string; budget_name: string; budget_status: string;
  budget_quantity: number; model_quantity: number; elements: number; elements_without_quantity: number; bases: string[];
  difference: number; difference_pct: number | null; state: "ok" | "model_more" | "model_less" | "incomplete" | "mixed";
};
export type BimBudgetReport = { model_id: string; rows: BimBudgetRow[]; elements_total: number; elements_linked: number; tolerance_pct: number; note: string };
export type BimScheduleRow = {
  activity_id: string; code: string | null; name: string; start_date: string; end_date: string; progress_pct: number; status: string; global_ids: string[];
};
export type BimIndexRow = { g: string; s: string | null; c: string; n: string | null; b: boolean; a: boolean };

export const BASIS_LABEL: Record<string, string> = { length: "dĺžka (m)", area: "plocha (m²)", volume: "objem (m³)", count: "kusy" };
export const STATE_LABEL: Record<BimBudgetRow["state"], [string, "ok" | "warn" | "crit" | "neutral" | "info"]> = {
  ok: ["v tolerancii", "ok"], model_more: ["model má viac", "crit"], model_less: ["model má menej", "warn"],
  incomplete: ["chýbajú množstvá", "neutral"], mixed: ["rôzne základy", "info"],
};
/** Slovenské názvy najčastejších tried IFC (ostatné sa zobrazia technickým názvom). */
export const IFC_CLASS_LABEL: Record<string, string> = {
  IfcWall: "Steny", IfcWallStandardCase: "Steny", IfcSlab: "Dosky a stropy", IfcColumn: "Stĺpy", IfcBeam: "Nosníky",
  IfcDoor: "Dvere", IfcWindow: "Okná", IfcStair: "Schodiská", IfcStairFlight: "Ramená schodísk", IfcRoof: "Strechy",
  IfcRailing: "Zábradlia", IfcCovering: "Obklady a podlahy", IfcFooting: "Základy", IfcPile: "Piloty", IfcPlate: "Platne",
  IfcMember: "Prúty", IfcCurtainWall: "Závesné steny", IfcBuildingElementProxy: "Iné prvky", IfcFurnishingElement: "Zariadenie",
  IfcFlowSegment: "Rozvody", IfcFlowTerminal: "Koncové prvky TZB", IfcFlowFitting: "Tvarovky", IfcRamp: "Rampy",
  IfcReinforcingBar: "Výstuž", IfcPipeSegment: "Potrubia", IfcDuctSegment: "Vzduchotechnické potrubia",
};
export const classLabel = (c: string) => IFC_CLASS_LABEL[c] ?? c.replace(/^Ifc/, "");
