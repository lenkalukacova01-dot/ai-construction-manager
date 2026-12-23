import { apiPublicRaw } from "@/lib/api";

/** PDF z verejného odkazu. Neindexuje sa ani necachuje, platnosť overuje databáza. */
export async function GET(_: Request, { params }: { params: Promise<{ token: string }> }) {
  const { token } = await params;
  const headers = { "Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow", "Referrer-Policy": "no-referrer" };
  const text = { ...headers, "Content-Type": "text/plain; charset=utf-8" };
  if (!/^[0-9a-f]{64}$/.test(token)) return new Response("Odkaz je neplatný.", { status: 404, headers: text });
  const res = await apiPublicRaw(`/public/documents/${token}/pdf`);
  if (!res.ok) {
    const gone = [404, 410, 422].includes(res.status);
    return new Response(gone ? "Odkaz je neplatný alebo jeho platnosť skončila. Požiadajte odosielateľa o nový." : "Dokument sa momentálne nepodarilo otvoriť. Skúste to neskôr.",
      { status: gone ? 410 : 502, headers: text });
  }
  return new Response(res.body, { headers: { ...headers, "Content-Type": "application/pdf", "Content-Disposition": res.headers.get("content-disposition") ?? "inline" } });
}
