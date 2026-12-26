import "server-only";
import { NextResponse } from "next/server";

/** Parametre exportu výkresu z adresy; čokoľvek iné sa do API nepošle. */
export function exportQuery(url: string): Record<string, string | undefined> | null {
  const q = new URL(url).searchParams;
  const [format, page] = [q.get("format") ?? "pdf", q.get("page") ?? undefined];
  if (!/^(pdf|jpg|png|original)$/.test(format) || (page && !/^[1-9][0-9]{0,3}$/.test(page))) return null;
  return { format, page, resolved: q.get("resolved") === "false" ? "false" : undefined };
}

/** Prepošle súbor z API po častiach; chyba je krátka veta, ktorú ukáže obrazovka. */
export async function fileResponse(res: Response, headers: Record<string, string> = {}): Promise<NextResponse> {
  if (!res.ok) {
    const detail = ((await res.json().catch(() => null)) as { detail?: unknown } | null)?.detail;
    return new NextResponse(typeof detail === "string" ? detail : "Súbor sa nepodarilo pripraviť.", { status: res.status, headers });
  }
  return new NextResponse(res.body, {
    headers: {
      ...headers, "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
      "Content-Type": res.headers.get("Content-Type") ?? "application/octet-stream",
      "Content-Disposition": res.headers.get("Content-Disposition") ?? "attachment",
    },
  });
}
