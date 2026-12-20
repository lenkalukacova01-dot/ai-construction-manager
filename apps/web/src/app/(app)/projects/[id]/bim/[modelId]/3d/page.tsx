import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import type { BimIndexRow, BimScheduleRow, BimSummary } from "@/lib/types-bim";
import { BimViewer } from "@/components/bim-viewer";
import { loadProject } from "../../../context";

export const metadata: Metadata = { title: "3D model" };

export default async function Bim3dPage({ params, searchParams }: {
  params: Promise<{ id: string; modelId: string }>; searchParams: Promise<{ select?: string; mode?: string }>;
}) {
  const { id, modelId } = await params;
  const sp = await searchParams;
  const { may } = await loadProject(id);
  if (!may("document.read") || !/^[0-9a-f-]{36}$/.test(modelId)) notFound();
  let s: BimSummary;
  try {
    s = await api<BimSummary>(`/bim-models/${modelId}`);
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) notFound();
    throw e;
  }
  if (s.model.project_id !== id) notFound();
  const [index, schedule] = await Promise.all([
    api<BimIndexRow[]>(`/bim-models/${modelId}/element-index`),
    s.can_schedule ? api<{ activities: BimScheduleRow[] }>(`/bim-models/${modelId}/schedule`) : Promise.resolve(null),
  ]);
  const select = sp.select && /^[0-9A-Za-z_$]{22}$/.test(sp.select) ? sp.select : undefined;
  const mode = sp.mode === "4d" && schedule ? "4d" : sp.mode === "5d" ? "5d" : undefined;
  return (
    <div className="flex flex-col gap-3">
      <p className="text-sm text-slate-600">
        <Link href={`/projects/${id}/bim/${modelId}`} className="text-accent-700 hover:underline">← {s.model.document_title} · verzia {s.model.version_no}</Link>
        {" · "}{s.model.file_name}
      </p>
      <BimViewer projectId={id} modelId={modelId} index={index} activities={schedule?.activities ?? null} initialSelect={select} initialMode={mode} />
    </div>
  );
}
