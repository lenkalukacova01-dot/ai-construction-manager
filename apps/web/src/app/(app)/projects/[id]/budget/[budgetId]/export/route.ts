import { NextResponse, type NextRequest } from "next/server";
import { apiRaw } from "@/lib/api";

/** Export rozpočtu: preposiela súbor z API (token zostáva na serveri). */
export async function GET(req: NextRequest, { params }: { params: Promise<{ id: string; budgetId: string }> }) {
  const { budgetId } = await params;
  const format = req.nextUrl.searchParams.get("format") === "csv" ? "csv" : "xlsx";
  if (!/^[0-9a-f-]{36}$/.test(budgetId)) return new NextResponse("Neplatný rozpočet.", { status: 400 });
  const res = await apiRaw(`/budgets/${budgetId}/export`, { query: { format } });
  if (!res.ok) return new NextResponse("Export sa nepodaril alebo k rozpočtu nemáte prístup.", { status: res.status });
  return new NextResponse(res.body, {
    headers: {
      "Content-Type": res.headers.get("content-type") ?? "application/octet-stream",
      "Content-Disposition": res.headers.get("content-disposition") ?? `attachment; filename="rozpocet.${format}"`,
      "Cache-Control": "no-store",
    },
  });
}
