import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { api } from "@/lib/api";
import { can } from "@/lib/permissions";
import type { IndexStatus, SearchResult } from "@/lib/types-search";
import { Button, Card, EmptyState, Input } from "@/components/ui";
import { ActionButton } from "@/components/action-button";
import { AskForm, HitList } from "@/components/doc-search";
import { indexProject } from "../../../../doc-search-actions";
import { loadProject } from "../../context";

export const metadata: Metadata = { title: "Hľadať v dokumentácii" };

export default async function DocumentSearchPage({ params, searchParams }: { params: Promise<{ id: string }>; searchParams: Promise<{ q?: string }> }) {
  const { id } = await params;
  const q = ((await searchParams).q ?? "").trim().slice(0, 200);
  const { may, membership } = await loadProject(id);
  if (!may("document.read")) notFound();
  const [res, result] = await Promise.all([
    api<IndexStatus>(`/projects/${id}/documents/text-index`).catch(() => null),
    q.length >= 2 ? api<SearchResult>(`/projects/${id}/documents/search`, { query: { q } }).catch(() => null) : Promise.resolve(null),
  ]);
  return (
    <div className="grid gap-6 xl:grid-cols-3">
      <div className="flex flex-col gap-6 xl:col-span-2">
        <p className="text-sm"><Link className="text-accent-700 hover:underline" href={`/projects/${id}/documents`}>← Dokumentácia</Link></p>
        <Card title="Hľadať v dokumentácii">
          <form className="flex gap-2" role="search">
            <Input name="q" defaultValue={q} placeholder="napr. hydroizolácia, C25/30, únikové cesty" aria-label="Hľadaný výraz" minLength={2} maxLength={200} />
            <Button type="submit">Hľadať</Button>
          </form>
          <p className="mt-2 text-xs text-slate-500">Hľadá sa bez ohľadu na diakritiku a začiatky slov v aktuálnych verziách dokumentov (PDF, Word, Excel, CSV/TXT, ZIP, DXF).</p>
          {result && (
            <div className="mt-4">
              {result.hits.length === 0 ? <EmptyState title="Nič sa nenašlo" text="Skúste iné slovo alebo dajte prečítať ďalšie dokumenty." />
                : <HitList projectId={id} hits={result.hits} />}
            </div>
          )}
        </Card>
        {can(membership, "ai.use") && (
          <Card title="Opýtať sa AI na dokumentáciu">
            <AskForm projectId={id} />
          </Card>
        )}
      </div>
      <Card title="Prečítané dokumenty">
        {res ? (
          <>
            <p className="text-sm text-slate-700">Prečítaných <strong>{res.indexed}</strong> z {res.documents} dokumentov.</p>
            {res.not_indexed > 0 && (
              <div className="mt-3">
                <p className="mb-2 text-sm text-slate-600">{res.not_indexed} dokumentov (alebo ich nových verzií) ešte nie je prečítaných – v nich sa nehľadá.</p>
                <ActionButton action={indexProject} fields={{ project_id: id }} variant="primary" pendingText="Čítam dokumenty…">Prečítať nespracované</ActionButton>
              </div>
            )}
          </>
        ) : <p className="text-sm text-slate-500">Stav sa nepodarilo načítať.</p>}
        <p className="mt-4 text-xs text-slate-500">Skeny bez textovej vrstvy a výkresy DWG sa nedajú prehľadávať – sken prečítajte cez AI čítanie PDF, DWG uložte aj ako DXF alebo PDF.</p>
      </Card>
    </div>
  );
}
