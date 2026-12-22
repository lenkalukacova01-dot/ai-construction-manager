import { NextResponse } from "next/server";
import { ApiError, apiRaw } from "@/lib/api";
import { SCENARIO_KEYS } from "@/lib/types-what-if";

/** Prepočet scenára (JSON) pri posúvaní ovládačov; token zostáva na serveri a nič sa nezapisuje. */
export async function GET(req: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!/^[0-9a-f-]{36}$/.test(id)) return NextResponse.json({ detail: "Stavba neexistuje." }, { status: 404 });
  const sp = new URL(req.url).searchParams;
  try {
    const r = await apiRaw(`/projects/${id}/what-if`, { query: Object.fromEntries(SCENARIO_KEYS.map((k) => [k, sp.get(k) ?? undefined])) });
    return new NextResponse(await r.text(), { status: r.status, headers: { "Content-Type": "application/json", "Cache-Control": "no-store" } });
  } catch (e) {
    if (e instanceof ApiError) return NextResponse.json({ detail: e.message }, { status: e.status });
    throw e;
  }
}
