"use server";
import { revalidatePath } from "next/cache";
import { apiPublicRaw, type FormState } from "@/lib/api";
import { text, UUID } from "@/lib/form-data";

/** Investor zmenu podpíše alebo zamietne. Platnosť odkazu a jediná odpoveď sa overujú v databáze. */
export async function answerChange(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const token = String(fd.get("token") ?? ""), item = String(fd.get("item_id") ?? "");
  if (!/^[0-9a-f]{64}$/.test(token) || !UUID.test(item)) return { ok: false, message: "Odkaz je neplatný." };
  const approved = text(fd, "response") === "approved";
  if (approved && !text(fd, "signature")) return { ok: false, message: "Schválenie potvrďte podpisom." };
  const res = await apiPublicRaw(`/public/portals/${token}/changes/${item}/answer`, {
    response: approved ? "approved" : "rejected", name: text(fd, "name"), note: text(fd, "note"), signature: approved ? text(fd, "signature") : null,
  });
  if (!res.ok) {
    const detail = (await res.json().catch(() => null))?.detail;
    return { ok: false, message: typeof detail === "string" ? detail : "Odpoveď sa nepodarilo odoslať. Skúste to znova." };
  }
  revalidatePath(`/share/portal/${token}`, "layout");
  return { ok: true, message: "Ďakujeme, odpoveď sme odoslali." };
}
