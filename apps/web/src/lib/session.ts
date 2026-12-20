import "server-only";
import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { cache } from "react";
import { api, ApiError } from "./api";
import type { Me, Membership } from "./types";

export const ORG_COOKIE = "acm_org";

export const getMe = cache(async (): Promise<Me> => {
  try {
    return await api<Me>("/me");
  } catch (e) {
    if (e instanceof ApiError && e.status === 401) redirect("/login");
    throw e;
  }
});

/** Aktívna firma: z cookie, ak je používateľ jej členom; inak prvá firma. Bez firmy -> registrácia. */
export const getActiveMembership = cache(async (): Promise<{ me: Me; membership: Membership }> => {
  const me = await getMe();
  if (me.memberships.length === 0) redirect("/onboarding");
  const wanted = (await cookies()).get(ORG_COOKIE)?.value;
  const membership = me.memberships.find((m) => m.organization_id === wanted) ?? me.memberships[0];
  // Firma vyžaduje 2FA (alebo ho má používateľ zapnuté) a relácia ešte nie je overená druhým faktorom.
  if (membership.mfa_blocked) redirect("/mfa");
  return { me, membership };
});

