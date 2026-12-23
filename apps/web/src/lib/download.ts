import "server-only";
import type { NextRequest } from "next/server";
import { apiRaw } from "./api";
import { UUID } from "./form-data";
import { getActiveMembership } from "./session";

/** Stiahnutie súboru z API; token zostáva na serveri a oprávnenie overuje API. */
export async function download(req: NextRequest, path: string, query: Record<string, string | undefined> = {}): Promise<Response> {
  // Odkaz z cudzej stránky by inak vedel spustiť sťahovanie v mene používateľa.
  if (req.headers.get("sec-fetch-site") === "cross-site") return new Response("Súbor stiahnite z aplikácie.", { status: 403 });
  const res = await apiRaw(path, { query });
  if (!res.ok) {
    const detail = (await res.json().catch(() => null))?.detail;
    return new Response(typeof detail === "string" ? detail : "Súbor sa nepodarilo pripraviť.", { status: res.status, headers: { "Content-Type": "text/plain; charset=utf-8" } });
  }
  return new Response(res.body, {
    headers: {
      "Content-Type": res.headers.get("content-type") ?? "application/octet-stream",
      "Content-Disposition": res.headers.get("content-disposition") ?? "attachment", "Cache-Control": "no-store",
    },
  });
}

/** Export aktívnej firmy: prepustí iba vymenované parametre. */
export async function downloadOrg(req: NextRequest, path: string, params: string[]): Promise<Response> {
  const { membership } = await getActiveMembership();
  const query = Object.fromEntries(params.map((k) => [k, req.nextUrl.searchParams.get(k)?.slice(0, 100) || undefined]));
  return download(req, `/organizations/${membership.organization_id}/${path}`, query);
}

export async function downloadById(req: NextRequest, id: string, path: (id: string) => string): Promise<Response> {
  return UUID.test(id) ? download(req, path(id)) : new Response("Neplatný odkaz.", { status: 400 });
}
