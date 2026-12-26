import { cookies } from "next/headers";
import { NextResponse } from "next/server";

/** Jediná cesta tabletu na server. Token tabletu je v cookie, ktorú skript na stránke neprečíta; tablet nemá žiadny používateľský účet. */
export const dynamic = "force-dynamic";
export const maxDuration = 30;

const COOKIE = "acm_panel";
const OPS = new Set(["pair", "state", "logo", "events", "photos", "my", "actions"]);
const MAX = 4.2 * 1024 * 1024;
const noStore = { "Cache-Control": "no-store" };
const fail = (status: number, detail: string) => NextResponse.json({ detail }, { status, headers: noStore });
const options = { httpOnly: true, sameSite: "strict" as const, secure: process.env.NODE_ENV === "production", path: "/api/panel", maxAge: 400 * 86_400 };

export async function POST(req: Request, { params }: { params: Promise<{ op: string }> }) {
  const { op } = await params;
  const base = process.env.API_URL;
  if (!OPS.has(op)) return fail(404, "Neznáma akcia.");
  if (!base) return fail(503, "Server nie je nastavený (API_URL).");
  if (!req.headers.get("content-type")?.startsWith("application/json")) return fail(415, "Neplatná požiadavka.");
  const body = await req.text();
  if (body.length > MAX) return fail(413, "Údaje sú príliš veľké.");
  const jar = await cookies();
  const token = jar.get(COOKIE)?.value;
  if (op !== "pair" && !token) return fail(401, "Tablet nie je spárovaný.");

  let res: Response;
  try {
    res = await fetch(`${base.replace(/\/$/, "")}/api/v1/panel/${op}`, {
      method: "POST", headers: { "Content-Type": "application/json", ...(token && op !== "pair" ? { Authorization: `Bearer ${token}` } : {}) },
      body, cache: "no-store", signal: AbortSignal.timeout(25_000),
    });
  } catch {
    return fail(503, "Server je dočasne nedostupný.");
  }
  if (res.status === 204) return new NextResponse(null, { status: 204, headers: noStore });
  const json = (await res.json().catch(() => null)) as Record<string, unknown> | null;
  if (!json) return fail(503, "Server je dočasne nedostupný.");
  if (!res.ok) {
    const errors = json.errors as { message?: string }[] | undefined;
    return fail(res.status, errors?.[0]?.message ?? (typeof json.detail === "string" ? json.detail : "Akciu sa nepodarilo vykonať."));
  }
  if (op === "pair") {
    jar.set(COOKIE, String(json.token), options);
    // Na spoločnom tablete nesmie ostať prihlásený účet toho, kto ho spároval.
    for (const c of jar.getAll()) if (c.name.startsWith("sb-")) jar.delete(c.name);
    return NextResponse.json({ ok: true }, { headers: noStore });
  }
  if (op === "state" && token) jar.set(COOKIE, token, options);      // predĺži platnosť cookie
  return NextResponse.json(json, { headers: noStore });
}
