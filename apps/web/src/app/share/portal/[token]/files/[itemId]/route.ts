import { NextResponse } from "next/server";
import { apiPublicRaw } from "@/lib/api";

/** Fotka (zmenšená, bez polohy), PDF zmenového listu alebo dokument z portálu. Čo odkaz smie otvoriť, overuje databáza. */
export async function GET(req: Request, { params }: { params: Promise<{ token: string; itemId: string }> }) {
  const { token, itemId } = await params;
  const headers = { "Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow", "Referrer-Policy": "no-referrer" };
  const unavailable = () => new NextResponse("Súbor nie je dostupný.", { status: 404, headers: { ...headers, "Content-Type": "text/plain; charset=utf-8" } });
  if (!/^[0-9a-f]{64}$/.test(token) || !/^[0-9a-f-]{36}$/.test(itemId)) return unavailable();
  const thumb = new URL(req.url).searchParams.get("nahlad") === "1";
  const res = await apiPublicRaw(`/public/portals/${token}/files/${itemId}?size=${thumb ? "thumb" : "full"}`);
  if (!res.ok) return unavailable();
  const type = res.headers.get("content-type") ?? "";
  if (type.startsWith("image/jpeg")) return new NextResponse(res.body, { headers: { ...headers, "Cache-Control": "private, max-age=300", "Content-Type": "image/jpeg" } });
  if (type.startsWith("application/pdf")) return new NextResponse(res.body, { headers: { ...headers, "Content-Type": type, "Content-Disposition": res.headers.get("content-disposition") ?? "inline" } });
  const { url } = (await res.json()) as { url: string };
  if (!/^https?:\/\//.test(url)) return unavailable();
  return NextResponse.redirect(url, { status: 303, headers });
}
