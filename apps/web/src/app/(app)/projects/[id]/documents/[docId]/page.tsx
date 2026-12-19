import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import { formatBytes, formatDateTime } from "@/lib/i18n";
import { DOC_CATEGORY_LABEL, type DocumentDetail } from "@/lib/types-economy";
import { Badge, ButtonLink, Card } from "@/components/ui";
import { ActionButton } from "@/components/action-button";
import { loadProject } from "../../context";
import { setDocumentArchived } from "../../economy-actions";
import { UploadForm } from "../upload-form";

export const metadata: Metadata = { title: "Dokument" };
const STATUS = { ready: ["ok", "nahratá"], pending: ["warn", "nedokončená"], failed: ["crit", "neúspešná"] } as const;

export default async function DocumentPage({ params }: { params: Promise<{ id: string; docId: string }> }) {
  const { id, docId } = await params;
  const { may } = await loadProject(id);
  if (!may("document.read") || !/^[0-9a-f-]{36}$/.test(docId)) notFound();
  let d: DocumentDetail;
  try {
    d = await api<DocumentDetail>(`/documents/${docId}`);
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) notFound();
    throw e;
  }
  if (d.project_id !== id) notFound();
  const canWrite = may("document.write") && !d.archived;
  return (
    <div className="grid gap-6 xl:grid-cols-3">
      <Card title={<span className="flex items-center gap-2">{d.title}{d.archived && <Badge>archivovaný</Badge>}</span>} className="xl:col-span-2"
        actions={<span className="text-sm text-slate-500">{DOC_CATEGORY_LABEL[d.category]}</span>}>
        <ul className="divide-y divide-slate-100">
          {d.versions.map((v) => (
            <li key={v.id} className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm">
              <div>
                <p className="font-medium">Verzia {v.version_no} · {v.file_name} <Badge tone={STATUS[v.status][0]}>{STATUS[v.status][1]}</Badge></p>
                <p className="text-xs text-slate-500">{formatBytes(v.size_bytes)} · {v.created_by_name ?? "používateľ"} · {formatDateTime(v.uploaded_at ?? v.created_at)}{v.change_note ? ` · ${v.change_note}` : ""}</p>
              </div>
              {v.status === "ready" && <ButtonLink variant="secondary" prefetch={false} href={`/projects/${id}/documents/download/${v.id}`}>Stiahnuť</ButtonLink>}
            </li>
          ))}
        </ul>
      </Card>
      {canWrite && (
        <div className="flex flex-col gap-6">
          <Card title="Nová verzia"><UploadForm projectId={id} documentId={d.id} /></Card>
          <ActionButton action={setDocumentArchived} variant="danger" confirm="Archivovať dokument? Zmizne zo zoznamu, verzie zostanú zachované."
            fields={{ project_id: id, document_id: d.id, version: d.version, archived: "true" }}>Archivovať dokument</ActionButton>
        </div>
      )}
    </div>
  );
}
