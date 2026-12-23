import { apiPublicRaw } from "@/lib/api";

/** Harmonogram na odber v kalendári. Platnosť odkazu a prístup jeho autora overuje databáza pri každom načítaní. */
export async function GET(_: Request, { params }: { params: Promise<{ token: string }> }) {
  const { token } = await params;
  const headers = { "Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow", "Referrer-Policy": "no-referrer" };
  const text = { ...headers, "Content-Type": "text/plain; charset=utf-8" };
  if (!/^[0-9a-f]{64}$/.test(token)) return new Response("Odkaz je neplatný.", { status: 404, headers: text });
  const res = await apiPublicRaw(`/public/calendars/${token}`);
  if (!res.ok) {
    const gone = [404, 410, 422].includes(res.status);
    return new Response(gone ? "Odber už neplatí. Vytvorte si v aplikácii nový odkaz." : "Kalendár sa momentálne nepodarilo načítať.", { status: gone ? 410 : 502, headers: text });
  }
  return new Response(res.body, { headers: { ...headers, "Content-Type": "text/calendar; charset=utf-8", "Content-Disposition": 'inline; filename="harmonogram.ics"' } });
}
