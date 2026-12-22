import { NextResponse, type NextRequest } from "next/server";

// Verejný vstup pre GPS zariadenia, telematiku a mosty. API nie je na Verceli verejné, preto web údaje iba odovzdá ďalej.
// Token zariadenia overí databáza (uložený je iba jeho odtlačok), web ho nikam nezapisuje.
export const dynamic = "force-dynamic";
export const maxDuration = 30;
const MAX = 1024 * 1024;

export async function POST(request: NextRequest) {
  const api = process.env.API_URL;
  if (!api) return NextResponse.json({ detail: "Príjem GPS nie je nastavený (API_URL)." }, { status: 503 });
  const token = (request.headers.get("x-device-token") ?? request.headers.get("authorization")?.replace(/^Bearer\s+/i, "") ?? "").trim();
  if (!/^gps_[A-Za-z0-9_-]{20,200}$/.test(token)) return NextResponse.json({ detail: "Neplatný token zariadenia." }, { status: 401 });
  if (Number(request.headers.get("content-length") ?? 0) > MAX) return NextResponse.json({ detail: "Dávka je väčšia ako 1 MB." }, { status: 413 });
  const body = await request.arrayBuffer();
  if (body.byteLength > MAX) return NextResponse.json({ detail: "Dávka je väčšia ako 1 MB." }, { status: 413 });
  try {
    const r = await fetch(api.replace(/\/$/, "") + "/api/v1/gps/ingest", {
      method: "POST", headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" }, body,
      cache: "no-store", signal: AbortSignal.timeout(25_000),
    });
    return new NextResponse(await r.text(), { status: r.status, headers: { "Content-Type": "application/json", "Cache-Control": "no-store" } });
  } catch {
    // 503 = zariadenie má dávku poslať znova; opakovanie nič nezdvojí.
    return NextResponse.json({ detail: "Server je dočasne nedostupný, pošlite údaje znova." }, { status: 503 });
  }
}
