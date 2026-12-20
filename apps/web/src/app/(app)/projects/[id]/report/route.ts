import { NextResponse, type NextRequest } from "next/server";
import { apiRaw } from "@/lib/api";

/** Report stavby (XLSX/PDF): preposiela súbor z API. Obsah podľa oprávnení zostaví API a databáza. */
export async function GET(req: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const format = req.nextUrl.searchParams.get("format") === "xlsx" ? "xlsx" : "pdf";
  if (!/^[0-9a-f-]{36}$/.test(id)) return new NextResponse("Neplatná stavba.", { status: 400 });
  const res = await apiRaw(`/projects/${id}/report`, { query: { format } });
  if (!res.ok) return new NextResponse("Report sa nepodaril alebo k stavbe nemáte prístup.", { status: res.status });
  return new NextResponse(res.body, {
    headers: {
      "Content-Type": res.headers.get("content-type") ?? "application/octet-stream",
      "Content-Disposition": res.headers.get("content-disposition") ?? `attachment; filename="report.${format}"`,
      "Cache-Control": "no-store",
    },
  });
}
