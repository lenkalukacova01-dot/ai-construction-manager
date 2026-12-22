import { apiRaw } from "@/lib/api";

/** PDF vydanej faktúry; token zostáva na serveri. */
export async function GET(_: Request, { params }: { params: Promise<{ invoiceId: string }> }) {
  const { invoiceId } = await params;
  if (!/^[0-9a-f-]{36}$/.test(invoiceId)) return new Response("Neplatná faktúra.", { status: 400 });
  const res = await apiRaw(`/invoices/${invoiceId}/pdf`);
  if (!res.ok) return new Response("PDF sa nepodarilo vytvoriť alebo k faktúre nemáte prístup.", { status: res.status });
  return new Response(res.body, {
    headers: {
      "Content-Type": "application/pdf",
      "Content-Disposition": res.headers.get("content-disposition") ?? 'attachment; filename="faktura.pdf"',
      "Cache-Control": "no-store",
    },
  });
}
