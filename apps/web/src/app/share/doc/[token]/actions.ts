"use server";
import { revalidatePath } from "next/cache";
import { apiPublicRaw, type FormState } from "@/lib/api";
import { text } from "@/lib/form-data";

/** Dodávateľ bez prihlásenia potvrdí termín. Platnosť odkazu a jediná odpoveď sa overujú v databáze. */
export async function respond(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const token = String(fd.get("token") ?? "");
  if (!/^[0-9a-f]{64}$/.test(token)) return { ok: false, message: "Odkaz je neplatný." };
  const res = await apiPublicRaw(`/public/documents/${token}/respond`, { delivery_date: text(fd, "delivery_date"), name: text(fd, "name"), note: text(fd, "note") });
  if (!res.ok) {
    const detail = (await res.json().catch(() => null))?.detail;
    return { ok: false, message: typeof detail === "string" ? detail : "Odpoveď sa nepodarilo odoslať. Skúste to znova." };
  }
  revalidatePath(`/share/doc/${token}`);
  return { ok: true, message: "Ďakujeme, odpoveď sme odoslali." };
}
