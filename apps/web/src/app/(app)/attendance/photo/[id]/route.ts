import { NextResponse, type NextRequest } from "next/server";
import { apiRaw } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";

/** Fotka k záznamu z tabletu. Prehliadač ju neukladá, zobrazenie zapíše API. */
export async function GET(_: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!/^[0-9a-f-]{36}$/.test(id)) return new NextResponse("Neplatný záznam.", { status: 400 });
  await getActiveMembership();
  const res = await apiRaw(`/attendance/panel/photos/${id}`);
  if (!res.ok) return new NextResponse("Fotka neexistuje, bola zmazaná alebo k nej nemáte prístup.", { status: res.status });
  return new NextResponse(res.body, { headers: { "Content-Type": "image/jpeg", "Content-Disposition": "inline", "X-Content-Type-Options": "nosniff", "Cache-Control": "no-store" } });
}
