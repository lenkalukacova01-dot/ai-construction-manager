import { NextResponse } from "next/server";
import { apiPublicRaw } from "@/lib/api";

/** Verejná fotka alebo PDF pasu budovy. Zverejnenie overuje databáza; fotka je zmenšená kópia bez polohy a údajov o telefóne. */
export async function GET(req: Request, { params }: { params: Promise<{ token: string; fileId: string }> }) {
  const { token, fileId } = await params;
  const headers = { "Cache-Control": "private, max-age=300", "X-Robots-Tag": "noindex, nofollow", "Referrer-Policy": "no-referrer" };
  const unavailable = () => new NextResponse("Súbor nie je dostupný.", { status: 404, headers: { ...headers, "Cache-Control": "no-store", "Content-Type": "text/plain; charset=utf-8" } });
  if (!/^[0-9a-f]{24}$/.test(token) || !/^[0-9a-f-]{36}$/.test(fileId)) return unavailable();
  const thumb = new URL(req.url).searchParams.get("nahlad") === "1";
  const res = await apiPublicRaw(`/public/passports/${token}/files/${fileId}?size=${thumb ? "thumb" : "full"}`);
  if (!res.ok) return unavailable();
  if (res.headers.get("content-type")?.startsWith("image/jpeg")) return new NextResponse(res.body, { headers: { ...headers, "Content-Type": "image/jpeg" } });
  const { url } = (await res.json()) as { url: string };
  if (!/^https?:\/\//.test(url)) return unavailable();
  return NextResponse.redirect(url, { status: 303, headers: { ...headers, "Cache-Control": "no-store" } });
}
