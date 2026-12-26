import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import { formatDate } from "@/lib/i18n";
import type { PhotoInfo } from "@/lib/types-ai-photo";
import { PhotoAiPanel } from "@/components/photo-ai-panel";
import { loadProject } from "../../../../context";

export const metadata: Metadata = { title: "AI kontrola fotky" };

export default async function PhotoAiPage({ params }: { params: Promise<{ id: string; entryId: string; photoId: string }> }) {
  const { id, entryId, photoId } = await params;
  const { may, team } = await loadProject(id);
  if (!may("diary.read") || !/^[0-9a-f-]{36}$/.test(photoId)) notFound();
  let info: PhotoInfo;
  try {
    info = await api<PhotoInfo>(`/diary-photos/${photoId}/ai`);
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) notFound();
    throw e;
  }
  if (info.project_id !== id || info.entry_id !== entryId) notFound();
  return (
    <div className="flex flex-col gap-4">
      <Link href={`/projects/${id}/diary/${entryId}`} className="text-sm text-accent-700 underline">← Denný záznam {formatDate(info.entry_date)}</Link>
      <PhotoAiPanel info={info} projectId={id} members={team.map((m) => ({ user_id: m.user_id, name: m.full_name ?? m.email ?? "kolega" }))} />
    </div>
  );
}
