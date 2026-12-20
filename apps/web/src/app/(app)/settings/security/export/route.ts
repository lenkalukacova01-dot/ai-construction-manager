import { NextResponse } from "next/server";
import { apiRaw } from "@/lib/api";

/** Export mojich osobných údajov (GDPR, čl. 15 a 20): preposiela JSON z API. Stiahnutie sa zapíše do bezpečnostných udalostí. */
export async function GET() {
  const res = await apiRaw("/me/data-export");
  if (!res.ok) return new NextResponse("Export sa nepodaril.", { status: res.status });
  return new NextResponse(res.body, {
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Content-Disposition": res.headers.get("content-disposition") ?? 'attachment; filename="moje-udaje.json"',
      "Cache-Control": "no-store",
    },
  });
}
