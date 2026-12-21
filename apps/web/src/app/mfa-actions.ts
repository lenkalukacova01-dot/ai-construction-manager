"use server";
import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { createClient } from "@/lib/supabase/server";
import { safeNext } from "@/lib/safe-redirect";
import type { FormState } from "@/lib/api";

export type EnrollState = FormState & { factorId?: string; qr?: string; secret?: string };

const CODE_RE = /^\d{6}$/;

function mfaMessage(code: string | undefined, fallback: string): string {
  switch (code) {
    case "mfa_verification_failed": case "mfa_challenge_expired": return "Kód nie je správny alebo vypršal. Zadajte aktuálny kód z aplikácie.";
    case "insufficient_aal": return "Najprv sa overte aktuálnym kódom z aplikácie (2FA).";
    case "too_many_enrolled_mfa_factors": return "Máte priveľa nastavených zariadení. Niektoré najprv odstráňte.";
    case "over_request_rate_limit": return "Príliš veľa pokusov. Skúste to o niekoľko minút.";
    case "mfa_totp_enroll_not_enabled": case "mfa_totp_verify_not_enabled": return "Dvojfaktorové prihlásenie nie je v Supabase projekte zapnuté.";
    default: return fallback;
  }
}

/** Začne pridanie autentifikačnej aplikácie: vráti QR kód a tajný kľúč na ručné zadanie. */
export async function startEnroll(_: EnrollState | undefined, fd: FormData): Promise<EnrollState> {
  const supabase = await createClient();
  // Nedokončené pokusy odstránime, aby sa nehromadili.
  const { data: list } = await supabase.auth.mfa.listFactors();
  for (const f of list?.all ?? []) {
    if (f.factor_type === "totp" && f.status === "unverified") await supabase.auth.mfa.unenroll({ factorId: f.id });
  }
  const label = String(fd.get("name") ?? "").trim().slice(0, 40) || "Autentifikátor";
  const { data, error } = await supabase.auth.mfa.enroll({
    factorType: "totp",
    friendlyName: `${label} ${new Date().toISOString().slice(0, 16).replace("T", " ")}`,
    issuer: "AI Construction Manager",
  });
  if (error || !data) return { ok: false, message: mfaMessage(error?.code, "Pridanie 2FA sa nepodarilo.") };
  return { ok: true, factorId: data.id, qr: data.totp.qr_code, secret: data.totp.secret };
}

/** Overí kód z aplikácie: pri pridaní ho aktivuje, pri prihlásení zvýši reláciu na aal2. */
export async function verifyCode(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const factorId = String(fd.get("factor_id") ?? "");
  const code = String(fd.get("code") ?? "").replace(/\s/g, "");
  if (!factorId) return { ok: false, message: "Chýba zariadenie na overenie." };
  if (!CODE_RE.test(code)) return { ok: false, errors: { code: "Zadajte 6-miestny kód z aplikácie." } };
  const supabase = await createClient();
  const { error } = await supabase.auth.mfa.challengeAndVerify({ factorId, code });
  if (error) return { ok: false, message: mfaMessage(error.code, "Overenie sa nepodarilo.") };
  const next = String(fd.get("next") ?? "");
  if (next) redirect(safeNext(next));
  revalidatePath("/settings/security");
  return { ok: true, message: "Dvojfaktorové prihlásenie je zapnuté. Ostatné zariadenia boli odhlásené." };
}

/** Odstráni autentifikačnú aplikáciu (Supabase to dovolí iba v relácii overenej 2FA). */
export async function removeFactor(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const factorId = String(fd.get("factor_id") ?? "");
  const supabase = await createClient();
  const { error } = await supabase.auth.mfa.unenroll({ factorId });
  if (error) return { ok: false, message: mfaMessage(error.code, "Odstránenie sa nepodarilo.") };
  await supabase.auth.refreshSession();
  revalidatePath("/settings/security");
  return { ok: true, message: "Zariadenie bolo odstránené." };
}
