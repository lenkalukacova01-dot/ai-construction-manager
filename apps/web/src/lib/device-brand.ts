"use client";
import type { LogoAnimation } from "./types";

/** Logo naposledy použitej firmy. Ukladá sa iba v tomto zariadení po prihlásení člena firmy; server ho neprihlásenému neposiela. */
export type DeviceBrand = { name: string; logo: string; path: string; animation: LogoAnimation };
const KEY = "acm-brand";
const MAX = 700_000; // znakov; väčšie logo by zbytočne zaberalo úložisko prehliadača

let raw: string | null = null;
let parsed: DeviceBrand | null = null;
const listeners = new Set<() => void>();

export function readBrand(): DeviceBrand | null {
  let now: string | null = null;
  try { now = localStorage.getItem(KEY); } catch { /* úložisko je vypnuté */ }
  if (now !== raw) {
    raw = now;
    try {
      const v = now ? (JSON.parse(now) as DeviceBrand) : null;
      parsed = v && typeof v.name === "string" && v.logo?.startsWith("data:image/") ? v : null;
    } catch { parsed = null; }
  }
  return parsed;
}
export function writeBrand(brand: DeviceBrand | null) {
  try {
    if (brand && brand.logo.length <= MAX) localStorage.setItem(KEY, JSON.stringify(brand));
    else localStorage.removeItem(KEY);
  } catch { /* logo je iba vylepšenie, bez úložiska sa ukáže AI CM */ }
  listeners.forEach((l) => l());
}
export function subscribeBrand(l: () => void) {
  listeners.add(l);
  return () => { listeners.delete(l); };
}
