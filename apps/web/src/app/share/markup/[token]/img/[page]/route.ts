import { NextResponse } from "next/server";
import { apiPublicRaw } from "@/lib/api";

/** Strana zdieľaného výkresu. Platnosť a zrušenie odkazu overuje databáza; obrázok sa neindexuje. */
export async function GET(_: Request, { params }: { params: Promise<{ token: string; page: string }> }) {
  const { token, page } = await params;
  const headers = { "Cache-Control": "private, max-age=300", "X-Robots-Tag": "noindex, nofollow", "Referrer-Policy": "no-referrer" };
  if (!/^[0-9a-f]{64}$/.test(token) || !/^[1-9][0-9]{0,3}$/.test(page)) return new NextResponse("Neplatný odkaz.", { status: 404, headers });
  const res = await apiPublicRaw(`/public/markup-shares/${token}/pages/${page}`);
  if (!res.ok) return new NextResponse("Odkaz je neplatný, bol zrušený alebo jeho platnosť skončila.", { status: 404, headers });
  return new NextResponse(res.body, { headers: { ...headers, "Content-Type": "image/png" } });
}
