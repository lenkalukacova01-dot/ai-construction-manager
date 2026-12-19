import { NextResponse } from "next/server";
import { apiRaw } from "@/lib/api";

/** Overí oprávnenie cez API a presmeruje na krátkodobý podpísaný odkaz do úložiska. */
export async function GET(_: Request, { params }: { params: Promise<{ id: string; versionId: string }> }) {
  const { versionId } = await params;
  if (!/^[0-9a-f-]{36}$/.test(versionId)) return new NextResponse("Neplatná verzia.", { status: 400 });
  const res = await apiRaw(`/document-versions/${versionId}/download`);
  if (!res.ok) return new NextResponse("Dokument nie je dostupný alebo k nemu nemáte prístup.", { status: res.status });
  const { url } = (await res.json()) as { url: string };
  if (!/^https?:\/\//.test(url)) return new NextResponse("Neplatný odkaz úložiska.", { status: 502 });
  return NextResponse.redirect(url, { status: 303, headers: { "Cache-Control": "no-store" } });
}
