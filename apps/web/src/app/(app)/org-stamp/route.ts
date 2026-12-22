import { apiRaw } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";

// Pečiatka aktívnej firmy. Prístup overí API a databáza (správca firmy a vystavovateľ faktúr).
export async function GET() {
  const { membership } = await getActiveMembership();
  const res = await apiRaw(`/organizations/${membership.organization_id}/stamp`);
  if (!res.ok) return new Response(null, { status: res.status === 404 ? 404 : 502 });
  return new Response(res.body, {
    headers: {
      "Content-Type": "image/png",
      "Cache-Control": "no-store",
      "X-Content-Type-Options": "nosniff",
      "Content-Security-Policy": "default-src 'none'",
    },
  });
}
