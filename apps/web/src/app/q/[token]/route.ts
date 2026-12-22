import { NextResponse, type NextRequest } from "next/server";
import { api, ApiError } from "@/lib/api";
import { ORG_COOKIE } from "@/lib/session";

/** Etiketa naskenovaná bežným fotoaparátom telefónu: otvorí kartu položky alebo pozíciu. Kód sám nič neprezrádza. */
export async function GET(req: NextRequest, { params }: { params: Promise<{ token: string }> }) {
  const { token } = await params;
  const message = (text: string, status: number) => new NextResponse(text, { status, headers: { "Content-Type": "text/plain; charset=utf-8", "Cache-Control": "no-store" } });
  if (!/^[0-9a-f]{24}$/i.test(token)) return message("Neplatný QR kód.", 404);
  try {
    const r = await api<{ organization_id: string; material_id: string | null; location_id: string | null }>(`/stock/qr/${token}`);
    const url = req.nextUrl.clone();
    url.search = "";
    url.pathname = r.material_id ? `/stock/items/${r.material_id}` : "/stock/locations";
    if (!r.material_id && r.location_id) url.searchParams.set("loc", r.location_id);
    const res = NextResponse.redirect(url, 303);
    // Položka môže patriť inej firme toho istého používateľa; prístup už overilo API.
    if (req.cookies.get(ORG_COOKIE)?.value !== r.organization_id) res.cookies.set(ORG_COOKIE, r.organization_id, { httpOnly: true, sameSite: "lax", secure: process.env.NODE_ENV === "production", path: "/" });
    return res;
  } catch (e) {
    if (e instanceof ApiError) return message(e.status === 404 ? "QR kód nepatrí do žiadneho skladu, ku ktorému máte prístup." : e.message, e.status);
    throw e;
  }
}
