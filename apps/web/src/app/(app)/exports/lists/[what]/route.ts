import type { NextRequest } from "next/server";
import { downloadOrg } from "@/lib/download";

/** Zoznam aktívnej firmy v Exceli (zamestnanci, dodávatelia, objednávky, úlohy, nedostatky, sklad, vozový park). */
export async function GET(req: NextRequest, { params }: { params: Promise<{ what: string }> }) {
  const { what } = await params;
  if (!/^[a-z]{4,12}$/.test(what)) return new Response("Neznámy zoznam.", { status: 404 });
  return downloadOrg(req, `lists/${what}.xlsx`, ["project_id", "status"]);
}
