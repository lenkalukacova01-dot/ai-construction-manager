import { NextResponse, type NextRequest } from "next/server";
import { apiRaw } from "@/lib/api";

const DATE = /^\d{4}-\d{2}-\d{2}$/;

/** Export denníka do PDF; token zostáva na serveri. */
export async function GET(req: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!/^[0-9a-f-]{36}$/.test(id)) return new NextResponse("Neplatná stavba.", { status: 400 });
  const sp = req.nextUrl.searchParams;
  const query: Record<string, string | undefined> = {
    date_from: DATE.test(sp.get("date_from") ?? "") ? sp.get("date_from")! : undefined,
    date_to: DATE.test(sp.get("date_to") ?? "") ? sp.get("date_to")! : undefined,
    signed_only: sp.get("signed_only") === "on" ? "true" : undefined,
  };
  const res = await apiRaw(`/projects/${id}/diary/export.pdf`, { query });
  if (!res.ok) return new NextResponse("Export sa nepodaril alebo k denníku nemáte prístup.", { status: res.status });
  return new NextResponse(res.body, {
    headers: {
      "Content-Type": "application/pdf",
      "Content-Disposition": res.headers.get("content-disposition") ?? 'attachment; filename="stavebny-dennik.pdf"',
      "Cache-Control": "no-store",
    },
  });
}
