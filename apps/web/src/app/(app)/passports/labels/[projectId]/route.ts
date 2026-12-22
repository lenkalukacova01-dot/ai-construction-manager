import { NextResponse } from "next/server";
import { apiRaw } from "@/lib/api";
import { UUID } from "@/lib/form-data";
import { LABEL_FORMATS } from "@/lib/label-formats";

/** PDF so štítkami pasu budovy podľa formulára. Oprávnenie aj výber overí API. */
export async function POST(req: Request, { params }: { params: Promise<{ projectId: string }> }) {
  const { projectId } = await params;
  const fd = await req.formData().catch(() => null);
  const format = LABEL_FORMATS[String(fd?.get("format"))];
  if (!fd || !UUID.test(projectId) || !format) return new NextResponse("Neplatná požiadavka.", { status: 400 });
  const { printer, ...mm } = format.v;
  const res = await apiRaw(`/projects/${projectId}/passport/labels/pdf`, {
    method: "POST",
    body: {
      printer, ...Object.fromEntries(Object.entries(mm).map(([k, v]) => [k, Number(v)])),
      asset_ids: fd.getAll("asset_ids").map(String).filter((x) => UUID.test(x)), building: fd.get("building") === "on", skip: Number(fd.get("skip")) || 0,
    },
  });
  if (!res.ok) {
    const e = await res.json().catch(() => ({}));
    return new NextResponse(typeof e.detail === "string" ? e.detail : "Štítky sa nepodarilo vytvoriť.", { status: res.status, headers: { "Content-Type": "text/plain; charset=utf-8" } });
  }
  return new NextResponse(res.body, { headers: { "Content-Type": "application/pdf", "Content-Disposition": 'attachment; filename="qr-pas-budovy.pdf"', "Cache-Control": "no-store" } });
}
