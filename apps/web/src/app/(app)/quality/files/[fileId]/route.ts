import { NextResponse } from "next/server";
import { apiRaw } from "@/lib/api";

/** Overí oprávnenie cez API a presmeruje na krátkodobý podpísaný odkaz na prílohu. */
export async function GET(_: Request, { params }: { params: Promise<{ fileId: string }> }) {
  const { fileId } = await params;
  if (!/^[0-9a-f-]{36}$/.test(fileId)) return new NextResponse("Neplatný súbor.", { status: 400 });
  const res = await apiRaw(`/quality-attachments/${fileId}/download`);
  if (!res.ok) return new NextResponse("Príloha nie je dostupná alebo k nej nemáte prístup.", { status: res.status });
  const { url } = (await res.json()) as { url: string };
  if (!/^https?:\/\//.test(url)) return new NextResponse("Neplatný odkaz úložiska.", { status: 502 });
  return NextResponse.redirect(url, { status: 303, headers: { "Cache-Control": "no-store" } });
}
