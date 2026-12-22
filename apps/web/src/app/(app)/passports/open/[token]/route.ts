import { NextResponse, type NextRequest } from "next/server";
import { api, ApiError } from "@/lib/api";
import { ORG_COOKIE } from "@/lib/session";

/** Z verejnej stránky po naskenovaní do karty v aplikácii (iba pre prihláseného člena firmy s prístupom). */
export async function GET(req: NextRequest, { params }: { params: Promise<{ token: string }> }) {
  const { token } = await params;
  const message = (text: string, status: number) => new NextResponse(text, { status, headers: { "Content-Type": "text/plain; charset=utf-8", "Cache-Control": "no-store" } });
  if (!/^[0-9a-f]{24}$/.test(token)) return message("Neplatný QR kód.", 404);
  try {
    const r = await api<{ organization_id: string; project_id: string; asset_id: string | null }>(`/passport-codes/${token}`);
    const url = req.nextUrl.clone();
    url.search = "";
    url.pathname = r.asset_id ? `/passports/assets/${r.asset_id}` : `/projects/${r.project_id}/passport`;
    const res = NextResponse.redirect(url, 303);
    if (req.cookies.get(ORG_COOKIE)?.value !== r.organization_id) res.cookies.set(ORG_COOKIE, r.organization_id, { httpOnly: true, sameSite: "lax", secure: process.env.NODE_ENV === "production", path: "/" });
    return res;
  } catch (e) {
    if (e instanceof ApiError) return message(e.message, e.status);
    throw e;
  }
}
