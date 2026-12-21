import { apiRaw } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";

// Logo aktívnej firmy pre hlavičku a nastavenia. Prístup overí API a databáza (iba členovia firmy).
export async function GET() {
  const { membership } = await getActiveMembership();
  const res = await apiRaw(`/organizations/${membership.organization_id}/logo`);
  if (!res.ok) return new Response(null, { status: res.status === 404 ? 404 : 502 });
  return new Response(res.body, {
    headers: {
      "Content-Type": "image/png",
      "Cache-Control": "private, max-age=3600",
      "X-Content-Type-Options": "nosniff",
      "Content-Security-Policy": "default-src 'none'",
    },
  });
}
