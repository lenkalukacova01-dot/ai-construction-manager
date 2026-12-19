"use server";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { api, toFormState, type FormState } from "@/lib/api";
import { ORG_COOKIE } from "@/lib/session";
import type { Organization } from "@/lib/types";

function opt(fd: FormData, k: string): string | undefined {
  const v = String(fd.get(k) ?? "").trim();
  return v === "" ? undefined : v;
}

export async function registerOrganization(_: FormState | undefined, fd: FormData): Promise<FormState> {
  let org: Organization;
  try {
    org = await api<Organization>("/organizations", {
      method: "POST",
      body: {
        name: opt(fd, "name") ?? "", ico: (opt(fd, "ico") ?? "").replace(/\s/g, ""), dic: opt(fd, "dic"),
        ic_dph: opt(fd, "ic_dph")?.toUpperCase(), street: opt(fd, "street"), city: opt(fd, "city"),
        postal_code: opt(fd, "postal_code"), contact_person: opt(fd, "contact_person"), email: opt(fd, "email"),
        phone: opt(fd, "phone"), bank_iban: opt(fd, "bank_iban"), bank_swift: opt(fd, "bank_swift")?.toUpperCase(),
      },
    });
  } catch (e) {
    return toFormState(e);
  }
  (await cookies()).set(ORG_COOKIE, org.id, { httpOnly: true, sameSite: "lax", secure: process.env.NODE_ENV === "production", path: "/" });
  redirect("/dashboard");
}
