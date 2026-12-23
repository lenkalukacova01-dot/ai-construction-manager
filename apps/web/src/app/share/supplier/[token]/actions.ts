"use server";
import { revalidatePath } from "next/cache";
import { apiPublicRaw, type FormState } from "@/lib/api";
import { text, UUID } from "@/lib/form-data";

/** Odpoveď subdodávateľa. Platnosť odkazu a to, či položka patrí jeho firme, overuje databáza. */
export async function answerSupplier(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const token = String(fd.get("token") ?? ""), subject = String(fd.get("subject_id") ?? "");
  const kind = fd.get("kind") === "purchase_order" ? "purchase_order" : "quality_issue";
  if (!/^[0-9a-f]{64}$/.test(token) || !UUID.test(subject)) return { ok: false, message: "Odkaz je neplatný." };
  const done = kind === "quality_issue" && text(fd, "response") === "done";
  if (!done && !text(fd, "due")) return { ok: false, message: "Zadajte termín." };
  const res = await apiPublicRaw(`/public/supplier-portals/${token}/${kind}/${subject}/answer`, {
    response: done ? "done" : "other_date", due: done ? null : text(fd, "due"), name: text(fd, "name"), note: text(fd, "note"),
  });
  if (!res.ok) {
    const detail = (await res.json().catch(() => null))?.detail;
    return { ok: false, message: typeof detail === "string" ? detail : "Odpoveď sa nepodarilo odoslať. Skúste to znova." };
  }
  revalidatePath(`/share/supplier/${token}`);
  return { ok: true, message: "Ďakujeme, odpoveď sme odoslali." };
}
