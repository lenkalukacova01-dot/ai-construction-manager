import { NextResponse } from "next/server";
import { apiPublicRaw } from "@/lib/api";
import { exportQuery, fileResponse } from "@/lib/drawing-response";

export const maxDuration = 60;

/** Zdieľaný výkres s nákresom ako súbor. Platnosť odkazu a povolenú stranu overuje API a databáza. */
export async function GET(req: Request, { params }: { params: Promise<{ token: string }> }) {
  const { token } = await params;
  const headers = { "X-Robots-Tag": "noindex, nofollow", "Referrer-Policy": "no-referrer" };
  const q = exportQuery(req.url);
  if (!/^[0-9a-f]{64}$/.test(token) || !q || q.format === "original") return new NextResponse("Neplatný odkaz.", { status: 404, headers });
  const search = new URLSearchParams(Object.entries(q).filter((e): e is [string, string] => Boolean(e[1])));
  return fileResponse(await apiPublicRaw(`/public/markup-shares/${token}/export?${search}`), headers);
}
