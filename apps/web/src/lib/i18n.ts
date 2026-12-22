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
/** Suma na celé eurá pre prehľadové dlaždice a osi grafov, kde by centy iba prekážali. */
export function wholeMoney(v: string | number, currency = "EUR"): string {
  return new Intl.NumberFormat("sk-SK", { style: "currency", currency, maximumFractionDigits: 0 }).format(Number(v));
}
// Server beží v UTC; časy sa vždy zobrazujú v pásme firmy (Slovensko).
const TZ = "Europe/Bratislava";
export function formatDate(v: string | null | undefined): string {
  if (!v) return "—";
  return new Intl.DateTimeFormat("sk-SK", { dateStyle: "medium", timeZone: TZ }).format(new Date(v));
}
export function formatDateTime(v: string | null | undefined): string {
  if (!v) return "—";
  return new Intl.DateTimeFormat("sk-SK", { dateStyle: "short", timeStyle: "short", timeZone: TZ }).format(new Date(v));
}

export function formatNumber(v: string | number | null | undefined, maxDigits = 4): string {
  if (v === null || v === undefined || v === "") return "—";
  return new Intl.NumberFormat("sk-SK", { maximumFractionDigits: maxDigits }).format(Number(v));
}
export function formatPct(v: string | number | null | undefined): string {
  if (v === null || v === undefined || v === "") return "—";
  return new Intl.NumberFormat("sk-SK", { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(Number(v)) + " %";
}
export function formatBytes(n: number | null | undefined): string {
  if (!n) return "—";
  const units = ["B", "kB", "MB", "GB"];
  let i = 0; let v = n;
  while (v >= 1024 && i < units.length - 1) { v /= 1024; i++; }
  return new Intl.NumberFormat("sk-SK", { maximumFractionDigits: i === 0 ? 0 : 1 }).format(v) + " " + units[i];
}

/** Trvanie v sekundách -> „1 h 25 min“. */
export function formatDuration(sec: number | null | undefined): string {
  if (sec === null || sec === undefined) return "—";
  const m = Math.round(sec / 60);
  return m < 60 ? `${m} min` : `${Math.floor(m / 60)} h ${m % 60} min`;
}
