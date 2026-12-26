import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { api } from "@/lib/api";
import { formatBytes, formatDateTime } from "@/lib/i18n";
import { DOC_CATEGORIES, DOC_CATEGORY_LABEL, type DocCategory, type ProjectDocument } from "@/lib/types-economy";
import { ButtonLink, Card, EmptyState } from "@/components/ui";
import { ActionCard } from "@/components/action-card";
import { loadProject } from "../context";
import { UploadForm } from "./upload-form";

export const metadata: Metadata = { title: "Dokumentácia" };

export default async function DocumentsPage({ params, searchParams }: { params: Promise<{ id: string }>; searchParams: Promise<{ category?: string }> }) {
  const { id } = await params;
  const sp = await searchParams;
  const { may } = await loadProject(id);
  if (!may("document.read")) notFound();
  const category = DOC_CATEGORIES.includes(sp.category as DocCategory) ? (sp.category as DocCategory) : undefined;
  const docs = await api<ProjectDocument[]>(`/projects/${id}/documents`, { query: { category } });
  const canWrite = may("document.write");
  return (
    <div className="grid gap-6 xl:grid-cols-3">
      <Card title={`Dokumenty (${docs.length})`} className="xl:col-span-2"
        actions={docs.length > 0 ? <span className="flex gap-4">
          <Link href={`/projects/${id}/documents/search`} className="text-sm font-medium text-accent-700 hover:underline">Hľadať v dokumentácii</Link>
          <Link href={`/projects/${id}/documents/consistency`} className="text-sm font-medium text-accent-700 hover:underline">AI kontrola súladu</Link>
        </span> : undefined}>
        <nav className="mb-4 flex flex-wrap gap-2 text-sm" aria-label="Kategórie">
          <Link href="?" className={!category ? "font-semibold text-accent-700" : "text-slate-600 hover:underline"}>Všetky</Link>
          {DOC_CATEGORIES.map((c) => (
            <Link key={c} href={`?category=${c}`} className={category === c ? "font-semibold text-accent-700" : "text-slate-600 hover:underline"}>{DOC_CATEGORY_LABEL[c]}</Link>
          ))}
        </nav>
        {docs.length === 0 ? <EmptyState title="Žiadne dokumenty" text={canWrite ? "Nahrajte zmluvy, výkresy, povolenia alebo protokoly." : undefined} /> : (
          <ul className="divide-y divide-slate-100">
            {docs.map((d) => (
              <li key={d.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
                <div>
                  <Link href={`/projects/${id}/documents/${d.id}`} className="font-medium text-accent-700 hover:underline">{d.title}</Link>
                  <p className="text-xs text-slate-500">
                    {DOC_CATEGORY_LABEL[d.category]} · {d.current_version_no ? `verzia ${d.current_version_no} · ${d.current_file_name} · ${formatBytes(d.current_size_bytes)}` : "nahrávanie nedokončené"} · {formatDateTime(d.updated_at)}
                  </p>
                </div>
              </li>
            ))}
          </ul>
        )}
      </Card>
      {canWrite && <div className="flex flex-col gap-6">
        <Card title="Nahrať všetko naraz">
          <p className="mb-3 text-sm text-slate-600">Rozpočet, technické správy, výkresy aj zmluvy naraz. Aplikácia ich roztriedi a navrhne rozpočet aj údaje stavby na potvrdenie.</p>
          <ButtonLink href={`/projects/${id}/setup`}>Príprava stavby z podkladov</ButtonLink>
        </Card>
        <ActionCard title="Nahrať dokument"><UploadForm projectId={id} /></ActionCard>
      </div>}
    </div>
  );
}
