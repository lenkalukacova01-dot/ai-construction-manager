import { NextResponse } from "next/server";
import { apiRaw } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";

/** PDF s etiketami podľa filtra z formulára. Filter overí API. */
export async function POST(req: Request) {
  let filter: unknown;
  try {
    filter = JSON.parse(String((await req.formData()).get("filter") ?? ""));
  } catch {
    return new NextResponse("Neplatný filter.", { status: 400 });
  }
  const { membership } = await getActiveMembership();
  const res = await apiRaw(`/organizations/${membership.organization_id}/stock/labels/pdf`, { method: "POST", body: filter });
  if (!res.ok) {
    const e = await res.json().catch(() => ({}));
    return new NextResponse(typeof e.detail === "string" ? e.detail : "Etikety sa nepodarilo vytvoriť.", { status: res.status, headers: { "Content-Type": "text/plain; charset=utf-8" } });
  }
  return new NextResponse(res.body, { headers: { "Content-Type": "application/pdf", "Content-Disposition": 'attachment; filename="qr-etikety.pdf"', "Cache-Control": "no-store" } });
}
