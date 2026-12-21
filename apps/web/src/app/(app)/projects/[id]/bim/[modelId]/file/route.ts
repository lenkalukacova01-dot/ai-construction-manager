import { NextResponse } from "next/server";
import { api, ApiError } from "@/lib/api";

/** IFC súbor pre 3D prehliadač. Oprávnenie overí API; súbor sa stiahne zo servera (krátkodobá podpísaná adresa) a pošle prúdom. */
export async function GET(_: Request, { params }: { params: Promise<{ id: string; modelId: string }> }) {
  const { modelId } = await params;
  if (!/^[0-9a-f-]{36}$/.test(modelId)) return new NextResponse("Neplatný model.", { status: 400 });
  let info: { url: string; file_name: string; size_bytes: number };
  try {
    info = await api(`/bim-models/${modelId}/file`);
  } catch (e) {
    return new NextResponse("Model sa nepodarilo načítať.", { status: e instanceof ApiError ? e.status : 502 });
  }
  const res = await fetch(info.url, { cache: "no-store" }).catch(() => null);
  if (!res?.ok || !res.body) return new NextResponse("Úložisko neodpovedá.", { status: 502 });
  return new NextResponse(res.body, {
    headers: { "Content-Type": "application/octet-stream", "Content-Length": String(info.size_bytes), "Cache-Control": "private, no-store" },
  });
}
