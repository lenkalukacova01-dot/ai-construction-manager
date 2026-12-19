import sk from "@/messages/sk.json";

// Texty sú v súboroch messages/<jazyk>.json; doplnenie češtiny, poľštiny, nemčiny a angličtiny
// znamená pridať súbor a prepnúť jazyk podľa profilu používateľa.
type Dict = typeof sk;
const dictionaries: Record<string, Dict> = { sk };

export function t(key: string, locale = "sk"): string {
  const parts = key.split(".");
  let node: unknown = dictionaries[locale] ?? sk;
  for (const p of parts) node = (node as Record<string, unknown>)?.[p];
  return typeof node === "string" ? node : key;
}

const money = new Intl.NumberFormat("sk-SK", { style: "currency", currency: "EUR" });
export function formatMoney(v: string | number | null | undefined, currency = "EUR"): string {
  if (v === null || v === undefined || v === "") return "—";
  const n = typeof v === "number" ? v : Number(v);
  return currency === "EUR" ? money.format(n) : new Intl.NumberFormat("sk-SK", { style: "currency", currency }).format(n);
}
export function formatDate(v: string | null | undefined): string {
  if (!v) return "—";
  return new Intl.DateTimeFormat("sk-SK", { dateStyle: "medium" }).format(new Date(v));
}
export function formatDateTime(v: string): string {
  return new Intl.DateTimeFormat("sk-SK", { dateStyle: "short", timeStyle: "short" }).format(new Date(v));
}
