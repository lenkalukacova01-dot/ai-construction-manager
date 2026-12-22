import type { Catalog, OperationKind } from "./types-stock";

/** Slovenský zápis množstva -> text pre API (4 desatinné miesta), inak null. */
export function parseQty(raw: string): string | null {
  const v = raw.replace(/[\s\u00a0]/g, "").replace(",", ".");
  return /^\d{1,10}(\.\d{1,4})?$/.test(v) ? v : null;
}
export const round4 = (n: number) => Math.round(n * 10_000) / 10_000;
const nf = new Intl.NumberFormat("sk-SK", { maximumFractionDigits: 4 });
export const qty = (v: string | number) => nf.format(Number(v));

/** Evidované množstvo v sklade alebo na pozícii (location: undefined = celý sklad, null = bez pozície). */
export function stockAt(c: Catalog, material: string, warehouse?: string, location?: string | null): number {
  return round4(c.places.filter((p) => p.material_id === material && (!warehouse || p.warehouse_id === warehouse) && (location === undefined || p.location_id === location)).reduce((s, p) => s + Number(p.quantity), 0));
}
export function allowedKinds(permissions: string[], consumable?: boolean): OperationKind[] {
  const has = (...p: string[]) => p.some((x) => permissions.includes(x));
  const issue = has("stock.issue.all", "stock.issue.assigned");
  const move = has("stock.transfer");
  return [
    ...(has("stock.receive") ? ["receive" as const] : []), ...(issue ? ["issue" as const] : []), ...(move ? ["transfer" as const] : []), ...(issue ? ["return" as const] : []),
    ...(move && consumable !== true ? ["lend" as const, "lend_return" as const] : []), ...(move ? ["writeoff" as const, "complaint" as const] : []),
  ];
}
/** Token z QR kódu: aplikácia číta iba vlastné etikety (…/q/<24 znakov>), na adrese nezáleží. */
export function qrToken(text: string): string | null {
  return /(?:^|\/q\/)([0-9a-f]{24})(?:[/?#]|$)/i.exec(text.trim())?.[1]?.toLowerCase() ?? null;
}
/** Klient potrebuje náhodné UUID aj mimo zabezpečeného pôvodu (lokálne testovanie). */
export function newId(): string {
  if (typeof crypto.randomUUID === "function") return crypto.randomUUID();
  const b = crypto.getRandomValues(new Uint8Array(16));
  b[6] = (b[6] & 15) | 64; b[8] = (b[8] & 63) | 128;
  return [...b].map((x, i) => ([4, 6, 8, 10].includes(i) ? "-" : "") + x.toString(16).padStart(2, "0")).join("");
}
