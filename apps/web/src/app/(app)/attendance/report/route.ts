import { NextResponse, type NextRequest } from "next/server";
import { apiRaw } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";

/** Evidencia pracovného času za mesiac (PDF alebo Excel); token zostáva na serveri. */
export async function GET(req: NextRequest) {
  const q = req.nextUrl.searchParams;
  const query = Object.fromEntries(["month", "format", "project_id", "employee_id"].map((k) => [k, q.get(k) ?? undefined]));
  const { membership } = await getActiveMembership();
  const res = await apiRaw(`/organizations/${membership.organization_id}/attendance/panel/report`, { query });
  if (!res.ok) return new NextResponse("Zostavu sa nepodarilo vytvoriť alebo na ňu nemáte oprávnenie.", { status: res.status });
  return new NextResponse(res.body, {
    headers: {
      "Content-Type": res.headers.get("content-type") ?? "application/octet-stream",
      "Content-Disposition": res.headers.get("content-disposition") ?? "attachment", "Cache-Control": "no-store",
    },
  });
}
