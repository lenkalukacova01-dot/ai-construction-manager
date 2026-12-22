import { NextResponse, type NextRequest } from "next/server";
import { ApiError, apiRaw } from "@/lib/api";
import { UUID } from "@/lib/form-data";

/** Trasa vozidla za obdobie pre mapu. */
export async function GET(req: NextRequest) {
  const q = req.nextUrl.searchParams;
  const [v, from, to] = [q.get("v") ?? "", q.get("from") ?? "", q.get("to") ?? ""];
  if (!UUID.test(v) || Number.isNaN(Date.parse(from)) || Number.isNaN(Date.parse(to))) return NextResponse.json({ detail: "Neplatné obdobie." }, { status: 400 });
  try {
    const r = await apiRaw(`/fleet/vehicles/${v}/history`, { query: { date_from: new Date(from).toISOString(), date_to: new Date(to).toISOString() } });
    return new NextResponse(await r.text(), { status: r.status, headers: { "Content-Type": "application/json", "Cache-Control": "no-store" } });
  } catch (e) {
    if (e instanceof ApiError) return NextResponse.json({ detail: e.message }, { status: e.status });
    throw e;
  }
}
