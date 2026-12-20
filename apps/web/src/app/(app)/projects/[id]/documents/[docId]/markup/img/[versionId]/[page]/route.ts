import { NextResponse } from "next/server";
import { apiRaw } from "@/lib/api";

/** Strana výkresu ako PNG; oprávnenie overí API (token prihláseného používateľa sa posiela iba zo servera). */
export async function GET(_: Request, { params }: { params: Promise<{ versionId: string; page: string }> }) {
  const { versionId, page } = await params;
  if (!/^[0-9a-f-]{36}$/.test(versionId) || !/^[1-9][0-9]{0,3}$/.test(page)) return new NextResponse("Neplatná strana.", { status: 400 });
  const res = await apiRaw(`/document-versions/${versionId}/pages/${page}`);
  if (!res.ok) return new NextResponse("Stranu výkresu sa nepodarilo zobraziť.", { status: res.status });
  return new NextResponse(res.body, { headers: { "Content-Type": "image/png", "Cache-Control": "private, max-age=300" } });
}
