import type { NextRequest } from "next/server";
import { downloadById } from "@/lib/download";

const FILES: Record<string, (id: string) => string> = {
  inventory: (id) => `/stock/inventories/${id}/export`,
  inspection: (id) => `/inspections/${id}/pdf`,
  change: (id) => `/change-orders/${id}/pdf`,
  schedule: (id) => `/projects/${id}/schedule/export`,
  calendar: (id) => `/projects/${id}/schedule/export?format=ics`,
};

export async function GET(req: NextRequest, { params }: { params: Promise<{ kind: string; id: string }> }) {
  const { kind, id } = await params;
  if (!Object.hasOwn(FILES, kind)) return new Response("Neznámy súbor.", { status: 404 });
  return downloadById(req, id, FILES[kind]);
}
