import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import type { DocumentDetail } from "@/lib/types-economy";
import type { DrawingPages, Markup, MarkupShare } from "@/lib/types-markup";
import { MarkupEditor } from "@/components/markup-editor";
import { MarkupSharePanel } from "@/components/markup-share-panel";
import { DrawingFile } from "@/components/drawing-file";
import { MarkupToChat } from "@/components/markup-to-chat";
import type { ConversationItem } from "@/lib/types-chat";
import { loadProject } from "../../../context";

export const metadata: Metadata = { title: "Značenie výkresu" };
const UUID = /^[0-9a-f-]{36}$/;
const isDrawing = (mime: string, name: string) =>
  mime === "application/pdf" || mime === "image/jpeg" || mime === "image/png" || name.toLowerCase().endsWith(".pdf");

export default async function MarkupPage({ params, searchParams }: {
  params: Promise<{ id: string; docId: string }>; searchParams: Promise<{ version?: string; page?: string }>;
}) {
  const { id, docId } = await params;
  const sp = await searchParams;
  const { may, team, meId, membership } = await loadProject(id);
  if (!may("document.read") || !UUID.test(docId)) notFound();
  let d: DocumentDetail;
  try {
    d = await api<DocumentDetail>(`/documents/${docId}`);
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) notFound();
    throw e;
  }
  if (d.project_id !== id) notFound();
  const ready = d.versions.filter((v) => v.status === "ready" && isDrawing(v.mime_type, v.file_name)).sort((a, b) => b.version_no - a.version_no);
  if (ready.length === 0) {
    return <p className="text-sm text-slate-600">Tento dokument nemá žiadnu verziu, ktorú by bolo možné značiť (PDF, JPEG alebo PNG).</p>;
  }
  const version = ready.find((v) => v.id === sp.version) ?? ready[0];
  let info: DrawingPages;
  try {
    info = await api<DrawingPages>(`/document-versions/${version.id}/pages`);
  } catch (e) {
    if (e instanceof ApiError && e.status !== 401) return <p className="text-sm text-crit-600">{e.message}</p>;
    throw e;
  }
  const [markups, shares, convs] = await Promise.all([
    api<Markup[]>(`/document-versions/${version.id}/markups`),
    api<MarkupShare[]>(`/documents/${docId}/markup-shares`),
    api<ConversationItem[]>(`/organizations/${membership.organization_id}/chat/conversations`).catch(() => [] as ConversationItem[]),
  ]);
  const page = Math.min(Math.max(1, Number(sp.page) || 1), info.page_count);
  const exportBase = `/projects/${id}/documents/${docId}/markup/export/${version.id}`;
  const members = team.filter((m) => m.user_id !== meId).map((m) => ({ user_id: m.user_id, name: m.full_name ?? m.email ?? "kolega" }));
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <Link href={`/projects/${id}/documents/${docId}`} className="text-sm text-accent-700 underline">← {d.title}</Link>
          <h1 className="text-xl font-semibold">Značenie výkresu · verzia {version.version_no}</h1>
        </div>
        {ready.length > 1 && (
          <nav className="flex flex-wrap gap-2 text-sm" aria-label="Verzie výkresu">
            {ready.map((v) => (
              <Link key={v.id} href={`?version=${v.id}`} aria-current={v.id === version.id ? "page" : undefined}
                className={v.id === version.id ? "rounded-lg bg-navy-900 px-3 py-1.5 text-white" : "rounded-lg border border-slate-300 px-3 py-1.5"}>
                v{v.version_no}
              </Link>
            ))}
          </nav>
        )}
      </div>
      <MarkupEditor key={version.id} projectId={id} documentId={docId} versionId={version.id} versionNo={version.version_no}
        pageCount={info.page_count} initialPage={page} markups={markups} members={members}
        olderVersions={ready.filter((v) => v.version_no < version.version_no).map((v) => ({ id: v.id, version_no: v.version_no }))}
        canIssue={may("quality.write")} canTask={may("tasks.manage")} />
      <div className="grid items-start gap-4 md:grid-cols-2 xl:grid-cols-3">
        <DrawingFile base={exportBase} page={page} pageCount={info.page_count} original canShare={info.can_share} />
        <MarkupToChat versionId={version.id} page={page} base={exportBase} canFile={info.can_share} conversations={convs} />
        <MarkupSharePanel versionId={version.id} page={page} pageCount={info.page_count} members={members} shares={shares} canShare={info.can_share} />
      </div>
    </div>
  );
}
