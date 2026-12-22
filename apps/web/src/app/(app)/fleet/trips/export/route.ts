import { NextResponse, type NextRequest } from "next/server";
import { apiRaw } from "@/lib/api";
import { UUID } from "@/lib/form-data";
import { getActiveMembership } from "@/lib/session";

/** Export kilometrov do CSV; token zostáva na serveri. */
export async function GET(req: NextRequest) {
  const q = req.nextUrl.searchParams;
  const query: Record<string, string | undefined> = { group: ["day", "week", "month"].includes(q.get("group") ?? "") ? q.get("group")! : "month" };
  for (const k of ["date_from", "date_to"]) if (/^\d{4}-\d{2}-\d{2}$/.test(q.get(k) ?? "")) query[k] = q.get(k)!;
  for (const k of ["vehicle_id", "project_id"]) if (UUID.test(q.get(k) ?? "")) query[k] = q.get(k)!;
  const { membership } = await getActiveMembership();
  const res = await apiRaw(`/organizations/${membership.organization_id}/fleet/km-report.csv`, { query });
  if (!res.ok) return new NextResponse("Export sa nepodaril alebo naň nemáte oprávnenie.", { status: res.status });
  return new NextResponse(res.body, { headers: { "Content-Type": "text/csv; charset=utf-8", "Content-Disposition": res.headers.get("content-disposition") ?? 'attachment; filename="kilometre.csv"', "Cache-Control": "no-store" } });
}
