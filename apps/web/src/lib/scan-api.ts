import "server-only";
import { NextResponse } from "next/server";
import { api, ApiError } from "./api";
import type { Me } from "./types";

/** Spoločný základ trás pre mobilné skenovanie. JSON telo znemožní odoslanie z cudzieho formulára (CSRF). */
export async function scanRoute(req: Request | null, handler: (body: Record<string, unknown>, me: Me) => Promise<unknown>): Promise<Response> {
  try {
    let body: Record<string, unknown> = {};
    if (req) {
      if (!req.headers.get("content-type")?.startsWith("application/json")) return NextResponse.json({ detail: "Neplatná požiadavka." }, { status: 415 });
      const parsed: unknown = await req.json().catch(() => null);
      if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return NextResponse.json({ detail: "Neplatná požiadavka." }, { status: 422 });
      body = parsed as Record<string, unknown>;
    }
    const me = await api<Me>("/me");
    // Záznamy v telefóne patria konkrétnemu používateľovi a firme; po prihlásení inej osoby sa nesmú odoslať pod jej menom.
    if (req && !me.memberships.some((m) => `${me.id}:${m.organization_id}` === body.key)) return NextResponse.json({ detail: "Záznam patrí inému používateľovi alebo firme." }, { status: 401 });
    return NextResponse.json((await handler(body, me)) ?? {}, { headers: { "Cache-Control": "no-store" } });
  } catch (e) {
    if (e instanceof ApiError) return NextResponse.json({ detail: e.fieldErrors[0]?.message ?? e.message }, { status: e.status, headers: { "Cache-Control": "no-store" } });
    throw e;
  }
}
export const orgOf = (body: Record<string, unknown>) => String(body.key).split(":")[1];
