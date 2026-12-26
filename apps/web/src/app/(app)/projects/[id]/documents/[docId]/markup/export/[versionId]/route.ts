import { NextResponse } from "next/server";
import { apiRaw } from "@/lib/api";
import { exportQuery, fileResponse } from "@/lib/drawing-response";

export const maxDuration = 60;

/** Výkres s nákresom ako súbor; oprávnenie overí API. */
export async function GET(req: Request, { params }: { params: Promise<{ versionId: string }> }) {
  const { versionId } = await params;
  const query = exportQuery(req.url);
  if (!/^[0-9a-f-]{36}$/.test(versionId) || !query) return new NextResponse("Neplatná požiadavka.", { status: 400 });
  return fileResponse(await apiRaw(`/document-versions/${versionId}/export`, { query }));
}
