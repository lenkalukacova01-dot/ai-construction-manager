import type { Metadata } from "next";
import { apiPublicRaw } from "@/lib/api";
import { formatDate, formatDateTime } from "@/lib/i18n";
import type { PublicDocument } from "@/lib/types-outbound";
import { Alert, Card } from "@/components/ui";
import { RespondForm } from "./respond-form";

export const metadata: Metadata = { title: "Dokument", robots: { index: false, follow: false }, referrer: "no-referrer" };

/** Verejná stránka faktúry alebo objednávky z odkazu. Dodávateľ tu potvrdí termín dodania. */
export default async function SharedDocumentPage({ params }: { params: Promise<{ token: string }> }) {
  const { token } = await params;
  const res = /^[0-9a-f]{64}$/.test(token) ? await apiPublicRaw(`/public/documents/${token}`) : null;
  if (!res?.ok) {
    const down = !!res && res.status >= 500;
    return (
      <main className="mx-auto max-w-xl p-8">
        <h1 className="text-xl font-semibold">{down ? "Dokument sa nepodarilo otvoriť" : "Odkaz nie je platný"}</h1>
        <p className="mt-2 text-slate-600">{down ? "Skúste to, prosím, o chvíľu znova." : "Odkaz neexistuje alebo jeho platnosť skončila. Požiadajte odosielateľa o nový."}</p>
      </main>
    );
  }
  const d = (await res.json()) as PublicDocument;
  return (
    <main className="mx-auto flex max-w-xl flex-col gap-5 p-4 sm:p-8">
      <header>
        <p className="text-sm text-slate-500">{d.organization}</p>
        <h1 className="text-2xl font-bold text-navy-900">{d.title}</h1>
      </header>
      {d.cancelled && <Alert tone="warn">Tento dokument bol medzitým stornovaný. Spojte sa s odosielateľom.</Alert>}
      <a href={`/share/doc/${token}/pdf`} className="inline-flex min-h-12 items-center justify-center rounded-lg bg-accent-600 px-4 font-semibold text-white hover:bg-accent-700">Otvoriť PDF</a>
      {d.response && <Alert tone="ok">Odpoveď je odoslaná: termín dodania <b>{formatDate(d.response_date)}</b> ({formatDateTime(d.responded_at)}). Zmenu dohodnite priamo s odosielateľom.</Alert>}
      {d.can_respond && !d.cancelled && (
        <Card title="Potvrdenie termínu">
          {d.delivery_date && <p className="mb-4 text-sm text-slate-600">Požadovaný termín dodania: <b className="text-slate-900">{formatDate(d.delivery_date)}</b></p>}
          <RespondForm token={token} deliveryDate={d.delivery_date} />
        </Card>
      )}
      <p className="text-xs text-slate-500">Odkaz platí do {formatDateTime(d.expires_at)}.</p>
    </main>
  );
}
