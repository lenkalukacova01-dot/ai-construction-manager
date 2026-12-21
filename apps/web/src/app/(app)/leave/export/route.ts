import { NextResponse, type NextRequest } from "next/server";
import { apiRaw } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";

/** Export schválených neprítomností za mesiac (CSV pre mzdy); token zostáva na serveri. */
export async function GET(req: NextRequest) {
  const month = req.nextUrl.searchParams.get("month") ?? "";
  if (!/^\d{4}-(0[1-9]|1[0-2])$/.test(month)) return new NextResponse("Neplatný mesiac.", { status: 400 });
  const { membership } = await getActiveMembership();
  const res = await apiRaw(`/organizations/${membership.organization_id}/leave/summary.csv`, { query: { month } });
  if (!res.ok) return new NextResponse("Export sa nepodaril alebo naň nemáte oprávnenie.", { status: res.status });
  return new NextResponse(res.body, {
    headers: {
      "Content-Type": "text/csv; charset=utf-8",
      "Content-Disposition": res.headers.get("content-disposition") ?? `attachment; filename="nepritomnosti-${month}.csv"`,
      "Cache-Control": "no-store",
    },
  });
}
