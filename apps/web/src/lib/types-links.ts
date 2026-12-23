export type ChangeLinks = {
  activity: { id: string; name: string; start_date: string; end_date: string } | null;
  invoice: { id: string; number: string | null; status: string } | null;
  can_schedule: boolean; can_invoice: boolean;
};
export type Absence = { activity_id: string; date_from: string; date_to: string };
export type CalendarLink = { active: boolean; last_accessed_at: string | null; token: string | null };

export type MatchState = "ready" | "partial" | "choose" | "over" | "paid" | "imported" | "none";
export const MATCH_LABEL: Record<MatchState, string> = {
  ready: "Sedí", partial: "Čiastočná úhrada", choose: "Vyberte faktúru", over: "Vyššia suma než zostáva", paid: "Faktúra je už uhradená",
  imported: "Už zapísané", none: "Bez faktúry",
};
export const MATCH_TONE: Record<MatchState, "ok" | "warn" | "crit" | "neutral" | "info"> = {
  ready: "ok", partial: "info", choose: "warn", over: "crit", paid: "neutral", imported: "neutral", none: "neutral",
};
export type StatementRow = {
  ref: string; booked_on: string; incoming: boolean; amount: string; currency: string; vs: string | null; partner: string | null; text: string;
  state: MatchState; candidates: { invoice_id: string; number: string | null; partner_name: string; project_name: string | null; remaining: string }[];
};
export type Statement = { ibans: string[]; own_account: boolean | null; rows: StatementRow[] };
export type ImportResult = { saved: number; errors: { ref: string; message: string }[] };
