import { NextResponse } from "next/server";
import { apiRaw } from "@/lib/api";
import { UUID } from "@/lib/form-data";

/** Doklad pohybu v PDF; oprávnenie overí API. */
export async function GET(_: Request, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!UUID.test(id)) return new NextResponse("Neplatný doklad.", { status: 400 });
  const res = await apiRaw(`/stock-movements/${id}/document`);
  if (!res.ok) return new NextResponse("Doklad nie je dostupný alebo k nemu nemáte prístup.", { status: res.status });
  return new NextResponse(res.body, { headers: { "Content-Type": "application/pdf", "Content-Disposition": res.headers.get("content-disposition") ?? 'attachment; filename="doklad.pdf"', "Cache-Control": "no-store" } });
}
