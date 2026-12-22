import { NextResponse } from "next/server";
import { ApiError, apiRaw } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";

/** Obnova živej mapy (JSON); token zostáva na serveri. */
export async function GET() {
  try {
    const { membership } = await getActiveMembership();
    const r = await apiRaw(`/organizations/${membership.organization_id}/fleet/live`);
    return new NextResponse(await r.text(), { status: r.status, headers: { "Content-Type": "application/json", "Cache-Control": "no-store" } });
  } catch (e) {
    if (e instanceof ApiError) return NextResponse.json({ detail: e.message }, { status: e.status });
    throw e;
  }
}
