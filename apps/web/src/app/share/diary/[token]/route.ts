import { NextResponse } from "next/server";
import { apiPublicRaw } from "@/lib/api";

/** Verejný zdieľací odkaz na PDF denníka. Platnosť a zrušenie overuje databáza; odkaz sa neindexuje ani necachuje. */
export async function GET(_: Request, { params }: { params: Promise<{ token: string }> }) {
  const { token } = await params;
  const headers = { "Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow", "Referrer-Policy": "no-referrer" };
  if (!/^[0-9a-f]{64}$/.test(token)) return new NextResponse("Odkaz je neplatný.", { status: 404, headers });
  const res = await apiPublicRaw(`/public/diary-shares/${token}/pdf`);
  if (res.status === 410 || res.status === 404 || res.status === 422) {
    return new NextResponse("Odkaz je neplatný, bol zrušený alebo jeho platnosť skončila. Požiadajte odosielateľa o nový.", {
      status: 410, headers: { ...headers, "Content-Type": "text/plain; charset=utf-8" },
    });
  }
  if (!res.ok) return new NextResponse("Denník sa momentálne nepodarilo pripraviť. Skúste to neskôr.", { status: 502, headers });
  return new NextResponse(res.body, {
    headers: {
      ...headers, "Content-Type": "application/pdf",
      "Content-Disposition": (res.headers.get("content-disposition") ?? 'attachment; filename="stavebny-dennik.pdf"').replace("attachment", "inline"),
    },
  });
}
