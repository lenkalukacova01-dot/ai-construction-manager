"use server";
import { api, ApiError } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import type { BriefText } from "@/lib/types-briefing";

/** Text ranného súhrnu od AI. Server ho za deň napíše raz, ďalšie otvorenie dostane ten istý. */
export async function writeBriefing(refresh: boolean): Promise<{ text?: BriefText; error?: string }> {
  try {
    const { membership } = await getActiveMembership();
    return { text: await api<BriefText>(`/organizations/${membership.organization_id}/briefing`, { method: "POST", query: { refresh: refresh ? "true" : undefined } }) };
  } catch (e) {
    if (e instanceof ApiError) return { error: e.message };
    throw e;
  }
}
