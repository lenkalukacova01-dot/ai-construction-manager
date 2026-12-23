import type { NextRequest } from "next/server";
import { downloadById } from "@/lib/download";

export async function GET(req: NextRequest, { params }: { params: Promise<{ orderId: string }> }) {
  return downloadById(req, (await params).orderId, (id) => `/purchase-orders/${id}/pdf`);
}
