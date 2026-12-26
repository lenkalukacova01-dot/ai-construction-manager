import type { NextRequest } from "next/server";
import { api, ApiError } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";

/** Hľadanie počas písania. Oprávnenia overí API a databáza. */
export async function GET(req: NextRequest) {
  const q = (req.nextUrl.searchParams.get("q") ?? "").trim().slice(0, 100);
  if (q.length < 2) return Response.json({ groups: [] });
  try {
    const { membership } = await getActiveMembership();
    return Response.json(await api(`/organizations/${membership.organization_id}/search`, { query: { q } }), { headers: { "Cache-Control": "no-store" } });
  } catch (e) {
    if (e instanceof ApiError) return Response.json({ detail: e.message }, { status: e.status });
    throw e;
  }
}
