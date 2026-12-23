"use server";
import { revalidatePath } from "next/cache";
import { apiPublicRaw, type FormState } from "@/lib/api";
import { text } from "@/lib/form-data";

const FAILED = "Odpoveď sa nepodarilo odoslať. Skúste to znova.";

async function reply(token: string, path: "respond" | "answer", body: Record<string, unknown>): Promise<FormState> {
  if (!/^[0-9a-f]{64}$/.test(token)) return { ok: false, message: "Odkaz je neplatný." };
  const res = await apiPublicRaw(`/public/documents/${token}/${path}`, body);
  if (!res.ok) {
    const detail = (await res.json().catch(() => null))?.detail;
    return { ok: false, message: typeof detail === "string" ? detail : FAILED };
  }
  revalidatePath(`/share/doc/${token}`);
  return { ok: true, message: "Ďakujeme, odpoveď sme odoslali." };
}

/** Dodávateľ bez prihlásenia potvrdí termín. Platnosť odkazu a jediná odpoveď sa overujú v databáze. */
export async function respond(_: FormState | undefined, fd: FormData): Promise<FormState> {
  return reply(String(fd.get("token") ?? ""), "respond", { delivery_date: text(fd, "delivery_date"), name: text(fd, "name"), note: text(fd, "note") });
}

/** Objednávateľ podpíše alebo zamietne zmenový list, subdodávateľ nahlási odstránenie nedostatku alebo termín. */
export async function answer(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const response = text(fd, "response");
  if (response === "approved" && !text(fd, "signature")) return { ok: false, message: "Schválenie potvrďte podpisom." };
  return reply(String(fd.get("token") ?? ""), "answer", {
    response, due: response === "other_date" ? text(fd, "due") : null, name: text(fd, "name"), note: text(fd, "note"),
    signature: response === "approved" ? text(fd, "signature") : null,
  });
}
