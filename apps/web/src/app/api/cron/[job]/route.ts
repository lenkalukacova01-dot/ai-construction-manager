import { timingSafeEqual } from "node:crypto";
import { NextResponse, type NextRequest } from "next/server";

// Plánované úlohy cez web: API nie je na Verceli verejné, preto Vercel Cron (alebo cron na vlastnom serveri) volá
// túto adresu a web úlohu odovzdá API. Kľúč: CRON_SECRET (Vercel ho posiela sám v hlavičke Authorization).
const JOBS: Record<string, string> = {
  notifications: "/api/v1/internal/notifications/run",
  "text-index": "/api/v1/internal/documents/text-index/run",
};

export const dynamic = "force-dynamic";
export const maxDuration = 60;

function authorized(header: string | null, secret: string): boolean {
  const given = Buffer.from((header ?? "").replace(/^Bearer\s+/i, "").trim());
  const expected = Buffer.from(secret);
  return given.length === expected.length && timingSafeEqual(given, expected);
}

export async function GET(request: NextRequest, { params }: { params: Promise<{ job: string }> }) {
  const { job } = await params;
  const secret = process.env.CRON_SECRET;
  const api = process.env.API_URL;
  if (!secret || !api) return NextResponse.json({ detail: "Plánované úlohy nie sú nastavené (CRON_SECRET, API_URL)." }, { status: 503 });
  if (!authorized(request.headers.get("authorization"), secret)) return NextResponse.json({ detail: "Neplatný kľúč." }, { status: 401 });
  const path = Object.hasOwn(JOBS, job) ? JOBS[job] : undefined;
  if (!path) return NextResponse.json({ detail: "Neznáma úloha." }, { status: 404 });
  const r = await fetch(api.replace(/\/$/, "") + path, {
    method: "POST", headers: { Authorization: `Bearer ${secret}` }, cache: "no-store", signal: AbortSignal.timeout(55_000),
  });
  const body = await r.text();
  return new NextResponse(body, { status: r.status, headers: { "Content-Type": r.headers.get("content-type") ?? "application/json" } });
}
