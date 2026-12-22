export type FinishState = { finish: string; days_after_deadline: number | null };
export type ProfitState = { cost: string; penalty: string; profit: string | null; profit_pct: string | null };
export type CashState = { low: string; low_date: string; end: string };
export type CashMonth = { month: string; base: string; scenario: string };

/** Výsledok simulácie „Čo ak?“ (GET /projects/{id}/what-if). */
export type WhatIf = {
  project_id: string; as_of: string; currency: string; people_now: number | null; supplier_days: number; customer_days: number;
  finish: {
    available: boolean; reason: string | null; deadline: string | null; base: FinishState | null; scenario: FinishState | null; delta_days: number | null;
    moved: { id: string; name: string; base_finish: string; scenario_finish: string; days: number }[];
    activities: { id: string; name: string; code: string | null; start: string; finish: string; running: boolean }[];
  };
  profit: {
    available: boolean; reason: string | null; contract_value: string | null; base: ProfitState | null; scenario: ProfitState | null; delta: string | null;
    material: string | null; labor: string | null; overhead: string | null; penalty: string | null; material_open: string | null;
  };
  cash: {
    available: boolean; reason: string | null; balance: string | null; base: CashState | null; scenario: CashState | null; delta_low: string | null;
    months: CashMonth[];
  };
  warnings: string[];
};

/** Nastavenie scenára = parametre v adrese stránky, takže sa scenár dá poslať odkazom. Prázdny text = predvolená hodnota. */
export const SCENARIO_KEYS = ["shift_days", "shift_activity", "people_from", "people_to", "efficiency", "material_pct", "overhead_day",
  "penalty_day", "supplier_days", "customer_days"] as const;
export type ScenarioKey = (typeof SCENARIO_KEYS)[number];
export type Scenario = Partial<Record<ScenarioKey, string>>;
