import { NextResponse } from "next/server";
import { apiRaw } from "@/lib/api";

/** Overí oprávnenie cez API a presmeruje na krátkodobý podpísaný odkaz. */
export async function GET(_: Request, { params }: { params: Promise<{ fileId: string }> }) {
  const { fileId } = await params;
  if (!/^[0-9a-f-]{36}$/.test(fileId)) return new NextResponse("Neplatný súbor.", { status: 400 });
  const res = await apiRaw(`/fleet/files/${fileId}/download`);
  if (!res.ok) return new NextResponse("Súbor nie je dostupný alebo k nemu nemáte prístup.", { status: res.status });
  const { url } = (await res.json()) as { url: string };
  if (!/^https?:\/\//.test(url)) return new NextResponse("Neplatný odkaz úložiska.", { status: 502 });
  return NextResponse.redirect(url, { status: 303, headers: { "Cache-Control": "no-store" } });
}
