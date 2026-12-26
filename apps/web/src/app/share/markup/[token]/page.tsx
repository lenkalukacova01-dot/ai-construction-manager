import type { Metadata } from "next";
import { apiPublicRaw } from "@/lib/api";
import { formatDateTime } from "@/lib/i18n";
import type { PublicMarkupShare } from "@/lib/types-markup";
import { DrawingFile } from "@/components/drawing-file";
import { KIND_LABEL } from "@/lib/types-markup";
import { SharedDrawing } from "./shared-drawing";

export const metadata: Metadata = { title: "Zdieľaný výkres", robots: { index: false, follow: false }, referrer: "no-referrer" };

/** Verejný pohľad na výkres so značkami cez zdieľací odkaz – iba na čítanie, bez prihlásenia. */
export default async function SharedMarkupPage({ params, searchParams }: {
  params: Promise<{ token: string }>; searchParams: Promise<{ page?: string }>;
}) {
  const { token } = await params;
  const sp = await searchParams;
  const res = /^[0-9a-f]{64}$/.test(token) ? await apiPublicRaw(`/public/markup-shares/${token}`) : null;
  if (!res?.ok) {
    return (
      <main className="mx-auto max-w-xl p-8">
        <h1 className="text-xl font-semibold">Odkaz nie je platný</h1>
        <p className="mt-2 text-slate-600">Odkaz neexistuje, bol zrušený alebo jeho platnosť skončila. Požiadajte odosielateľa o nový.</p>
      </main>
    );
  }
  const s = (await res.json()) as PublicMarkupShare;
  const pages = s.page ? [s.page] : Array.from({ length: s.page_count }, (_, i) => i + 1);
  const page = pages.includes(Number(sp.page)) ? Number(sp.page) : pages[0];
  const marks = s.markups.filter((m) => m.page === page);
  return (
    <main className="mx-auto flex max-w-6xl flex-col gap-4 p-4">
      <header>
        <p className="text-sm text-slate-500">{s.organization} · stavba {s.project.number} {s.project.name}</p>
        <h1 className="text-xl font-semibold">{s.document} · verzia {s.version_no}</h1>
        <p className="text-sm text-slate-600">Zdieľa {s.shared_by ?? "používateľ"} pre „{s.label}“ · odkaz platí do {formatDateTime(s.expires_at)}</p>
        {s.message && <p className="mt-2 whitespace-pre-wrap rounded-lg bg-slate-50 p-3 text-sm">{s.message}</p>}
      </header>
      <div className="grid gap-4 lg:grid-cols-[1fr_300px]">
        <SharedDrawing src={`/share/markup/${token}/img/${page}`} page={page} markups={marks} />
        <aside className="flex flex-col gap-2 text-sm">
          <h2 className="font-semibold">Značky na strane {page}</h2>
          {marks.length === 0 && <p className="text-slate-500">Na tejto strane nie sú značky.</p>}
          <ol className="flex flex-col gap-2">
            {marks.map((m, i) => (
              <li key={m.id} className="rounded-lg border border-slate-200 p-2">
                <p><span className="mr-1 inline-flex h-5 w-5 items-center justify-center rounded-full bg-navy-900 text-xs text-white">{i + 1}</span>
                  <span style={{ color: m.color }}>■</span> {KIND_LABEL[m.kind]}{m.status === "resolved" ? " (vyriešená)" : ""}</p>
                {m.text && <p className="mt-1 whitespace-pre-wrap">{m.text}</p>}
                {m.photo_url && (
                  <a href={m.photo_url} target="_blank" rel="noreferrer">
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img src={m.photo_url} alt="Fotka pri značke" className="mt-2 max-h-40 rounded border border-slate-200" />
                  </a>
                )}
              </li>
            ))}
          </ol>
          {pages.length > 1 && (
            <nav className="mt-2 flex flex-wrap gap-1" aria-label="Strany">
              {pages.map((n) => (
                <a key={n} href={`?page=${n}`} aria-current={n === page ? "page" : undefined}
                  className={n === page ? "rounded bg-navy-900 px-2 py-1 text-white" : "rounded border border-slate-300 px-2 py-1"}>{n}</a>
              ))}
            </nav>
          )}
          <div className="mt-2"><DrawingFile base={`/share/markup/${token}/export`} page={page} pageCount={s.page_count} onePage={s.page !== null} /></div>
          <p className="mt-4 text-xs text-slate-500">Výkres je iba na nahliadnutie. Značky nie sú potvrdením statickej ani inej technickej správnosti.</p>
        </aside>
      </div>
    </main>
  );
}
