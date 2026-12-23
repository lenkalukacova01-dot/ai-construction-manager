import { NextResponse, type NextRequest } from "next/server";
import { apiRaw } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";

/** Zoznam PIN kódov (PDF alebo Excel). Oprávnenie vlastníka overí API a export zapíše do auditu. */
export async function GET(req: NextRequest) {
  // Odkaz z cudzej stránky by inak vedel spustiť sťahovanie v mene vlastníka.
  if (req.headers.get("sec-fetch-site") === "cross-site") return new NextResponse("Export otvorte z aplikácie.", { status: 403 });
  const format = req.nextUrl.searchParams.get("format") === "xlsx" ? "xlsx" : "pdf";
  const { membership } = await getActiveMembership();
  const res = await apiRaw(`/organizations/${membership.organization_id}/attendance/panel/pins/export`, { method: "POST", query: { format } });
  if (!res.ok) return new NextResponse("Zoznam PIN kódov môže stiahnuť iba vlastník firmy.", { status: res.status });
  return new NextResponse(res.body, {
    headers: { "Content-Type": res.headers.get("content-type") ?? "application/octet-stream", "Content-Disposition": res.headers.get("content-disposition") ?? "attachment", "Cache-Control": "no-store" },
  });
}
