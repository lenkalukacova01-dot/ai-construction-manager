"use server";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { api } from "@/lib/api";
import { getMe, ORG_COOKIE } from "@/lib/session";

export async function switchOrganization(fd: FormData) {
  const orgId = String(fd.get("organization_id") ?? "");
  const me = await getMe();
  if (!me.memberships.some((m) => m.organization_id === orgId)) redirect("/dashboard");
  (await cookies()).set(ORG_COOKIE, orgId, { httpOnly: true, sameSite: "lax", secure: process.env.NODE_ENV === "production", path: "/" });
  redirect("/dashboard");
}

export async function logoutEverywhere() {
  await api("/me/security-events/logout-all", { method: "POST" }).catch(() => undefined);
  const { createClient } = await import("@/lib/supabase/server");
  const supabase = await createClient();
  await supabase.auth.signOut({ scope: "global" });
  redirect("/login");
}
