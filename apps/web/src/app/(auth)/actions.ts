"use server";
import { googleAuthEnabled } from "@/lib/features";
import { headers } from "next/headers";
import { redirect } from "next/navigation";
import { createClient } from "@/lib/supabase/server";
import { safeNext } from "@/lib/safe-redirect";
import type { FormState } from "@/lib/api";

async function siteUrl() {
  const env = process.env.NEXT_PUBLIC_SITE_URL;
  if (env) return env.replace(/\/$/, "");
  const h = await headers();
  return `${h.get("x-forwarded-proto") ?? "https"}://${h.get("host")}`;
}

const EMAIL_RE = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;

function authMessage(code: string | undefined, fallback: string): string {
  switch (code) {
    case "invalid_credentials": return "Nesprávny e-mail alebo heslo.";
    case "email_not_confirmed": return "E-mail ešte nie je overený. Skontrolujte schránku.";
    case "user_already_exists": return "Účet s týmto e-mailom už existuje. Prihláste sa.";
    case "weak_password": return "Heslo je príliš slabé. Použite aspoň 12 znakov.";
    case "over_request_rate_limit": case "over_email_send_rate_limit": return "Príliš veľa pokusov. Skúste to o niekoľko minút.";
    default: return fallback;
  }
}

export async function signInWithPassword(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const email = String(fd.get("email") ?? "").trim();
  const password = String(fd.get("password") ?? "");
  if (!EMAIL_RE.test(email)) return { ok: false, errors: { email: "Zadajte platný e-mail." } };
  if (!password) return { ok: false, errors: { password: "Zadajte heslo." } };
  const supabase = await createClient();
  const { error } = await supabase.auth.signInWithPassword({ email, password });
  if (error) return { ok: false, message: authMessage(error.code, "Prihlásenie sa nepodarilo.") };
  redirect(safeNext(String(fd.get("next") ?? "")));
}

export async function signInWithGoogle(fd: FormData) {
  if (!googleAuthEnabled()) redirect("/login?error=oauth");
  const supabase = await createClient();
  const next = safeNext(String(fd.get("next") ?? ""));
  const { data, error } = await supabase.auth.signInWithOAuth({
    provider: "google",
    options: { redirectTo: `${await siteUrl()}/auth/callback?next=${encodeURIComponent(next)}`, queryParams: { prompt: "select_account" } },
  });
  if (error || !data.url) redirect("/login?error=oauth");
  redirect(data.url);
}

export async function signUp(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const fullName = String(fd.get("full_name") ?? "").trim();
  const email = String(fd.get("email") ?? "").trim();
  const password = String(fd.get("password") ?? "");
  const errors: Record<string, string> = {};
  if (fullName.length < 2) errors.full_name = "Zadajte meno a priezvisko.";
  if (!EMAIL_RE.test(email)) errors.email = "Zadajte platný e-mail.";
  if (password.length < 12) errors.password = "Heslo musí mať aspoň 12 znakov.";
  if (Object.keys(errors).length) return { ok: false, errors };
  const supabase = await createClient();
  const next = safeNext(String(fd.get("next") ?? ""), "/onboarding");
  const { error } = await supabase.auth.signUp({
    email, password,
    options: { data: { full_name: fullName }, emailRedirectTo: `${await siteUrl()}/auth/callback?next=${encodeURIComponent(next)}` },
  });
  if (error) return { ok: false, message: authMessage(error.code, "Registrácia sa nepodarila.") };
  return { ok: true, message: "Poslali sme vám e-mail s odkazom na overenie adresy. Po overení sa môžete prihlásiť." };
}

export async function requestPasswordReset(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const email = String(fd.get("email") ?? "").trim();
  if (!EMAIL_RE.test(email)) return { ok: false, errors: { email: "Zadajte platný e-mail." } };
  const supabase = await createClient();
  await supabase.auth.resetPasswordForEmail(email, { redirectTo: `${await siteUrl()}/auth/callback?next=/update-password` });
  // Rovnaká odpoveď bez ohľadu na existenciu účtu (neprezrádzame, či e-mail existuje).
  return { ok: true, message: "Ak účet s týmto e-mailom existuje, poslali sme naň odkaz na zmenu hesla." };
}

export async function updatePassword(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const password = String(fd.get("password") ?? "");
  const confirm = String(fd.get("confirm") ?? "");
  if (password.length < 12) return { ok: false, errors: { password: "Heslo musí mať aspoň 12 znakov." } };
  if (password !== confirm) return { ok: false, errors: { confirm: "Heslá sa nezhodujú." } };
  const supabase = await createClient();
  const { error } = await supabase.auth.updateUser({ password });
  if (error) return { ok: false, message: authMessage(error.code, "Heslo sa nepodarilo zmeniť. Odkaz mohol vypršať.") };
  // Po zmene hesla sa zrušia ostatné relácie.
  await supabase.auth.signOut({ scope: "others" });
  redirect("/dashboard");
}

export async function signOut(fd: FormData) {
  const supabase = await createClient();
  await supabase.auth.signOut({ scope: fd.get("scope") === "global" ? "global" : "local" });
  redirect("/login");
}
