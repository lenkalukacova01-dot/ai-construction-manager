import type { NextRequest } from "next/server";
import { download } from "@/lib/download";
import { UUID } from "@/lib/form-data";

export const maxDuration = 300; // veľký balík sa posiela priebežne

/** Balík na odovzdanie. Kategórie sa môžu opakovať, preto sa prenášajú priamo v ceste. */
export async function GET(req: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!UUID.test(id)) return new Response("Neplatný odkaz.", { status: 400 });
  const from = req.nextUrl.searchParams;
  const q = new URLSearchParams();
  for (const c of from.getAll("category").slice(0, 10)) q.append("category", c.slice(0, 30));
  for (const k of ["internal_files", "inspections", "changes"]) q.set(k, from.get(k) === "on" ? "true" : "false");
  return download(req, `/projects/${id}/handover.zip?${q}`);
}
