type Tone = "neutral" | "info" | "ok" | "warn" | "crit";

export const ASSET_KIND = {
  boiler: "Kotolňa / kotol", heat_pump: "Tepelné čerpadlo", switchboard: "Elektrický rozvádzač", hvac: "Vetranie a klimatizácia",
  water: "Voda a kanalizácia", gas: "Plyn", solar: "Fotovoltika", elevator: "Výťah", fire: "Požiarna ochrana",
  hidden: "Zakryté rozvody (miesto)", other: "Iné zariadenie",
} as const;
export type AssetKind = keyof typeof ASSET_KIND;

export const FILE_CATEGORY = {
  hidden: "Zakryté rozvody", photo: "Fotka zariadenia", manual: "Návod", warranty: "Záručný list", revision: "Revízna správa", other: "Iný súbor",
} as const;
export type FileCategory = keyof typeof FILE_CATEGORY;

export type RevisionResult = "ok" | "defects" | "failed";
export const REVISION_RESULT: Record<RevisionResult, string> = { ok: "Vyhovuje", defects: "Vyhovuje s nedostatkami", failed: "Nevyhovuje" };
export const REVISION_TONE: Record<RevisionResult, Tone> = { ok: "ok", defects: "warn", failed: "crit" };

export type QrCodeInfo = { url: string; qr: string; scan_count: number; last_scan_at: string | null };
export type Passport = {
  building_name: string; address: string | null; handover_date: string | null; intro: string | null; contact_name: string | null;
  contact_phone: string | null; contact_email: string | null; is_published: boolean; published_at: string | null; version: number; code: QrCodeInfo;
};
export type AssetSummary = {
  id: string; kind: AssetKind; name: string; location: string | null; manufacturer: string | null; model: string | null;
  warranty_until: string | null; next_due: string | null; archived: boolean; files_total: number; files_public: number;
  revisions_total: number; scan_count: number;
};
export type ProjectPassport = { passport: Passport | null; assets: AssetSummary[]; can_write: boolean; can_publish: boolean };
export type Revision = {
  id: string; title: string; performed_on: string; performed_by: string | null; result: RevisionResult; next_due: string | null; note: string | null;
};
export type PassportFile = {
  id: string; category: FileCategory; caption: string | null; is_public: boolean; file_name: string; mime_type: string; size_bytes: number;
  revision_id: string | null; from_diary: boolean; url: string | null; version: number;
};
export type AssetDetail = {
  id: string; project_id: string; organization_id: string; building_name: string; is_published: boolean; kind: AssetKind; name: string;
  location: string | null; manufacturer: string | null; model: string | null; serial_number: string | null; installed_on: string | null;
  warranty_until: string | null; warranty_note: string | null; first_revision_due: string | null; instructions: string | null;
  internal_note: string | null; next_due: string | null; archived: boolean; version: number; code: QrCodeInfo; revisions: Revision[];
  files: PassportFile[]; can_write: boolean; can_publish: boolean; can_use_diary: boolean;
};
export type DiaryPhoto = { id: string; entry_date: string; caption: string | null; file_name: string; url: string | null };
export type PassportOverview = {
  buildings: { project_id: string; project_number: string; building_name: string; is_published: boolean; assets: number; scans: number }[];
  due: { asset_id: string; asset_name: string; location: string | null; project_id: string; building_name: string; kind: "revision" | "warranty"; due: string; overdue: boolean }[];
};

export type PublicFile = { id: string; category: FileCategory; caption: string | null; file_name: string; mime_type: string; size_bytes: number; revision_id: string | null };
export type PublicPassport = {
  building: { name: string; address: string | null; handover_date: string | null; intro: string | null };
  company: { name: string; contact_name: string | null; phone: string | null; email: string | null };
  assets: { token: string; name: string; kind: AssetKind; location: string | null; warranty_until: string | null; next_due: string | null }[];
  asset: null | {
    name: string; kind: AssetKind; location: string | null; manufacturer: string | null; model: string | null; serial_number: string | null;
    installed_on: string | null; warranty_until: string | null; warranty_note: string | null; instructions: string | null; next_due: string | null;
    revisions: Revision[]; files: PublicFile[];
  };
};

/** Dnešný dátum na Slovensku (RRRR-MM-DD); dátumy v tomto tvare sa dajú porovnávať ako text. */
export function todaySk(plusDays = 0): string {
  return new Intl.DateTimeFormat("sv-SE", { timeZone: "Europe/Bratislava" }).format(new Date(Date.now() + plusDays * 86_400_000));
}
export function dueTone(date: string): Tone {
  return date < todaySk() ? "crit" : date <= todaySk(30) ? "warn" : "neutral";
}
export function warrantyActive(date: string): boolean {
  return date >= todaySk();
}
