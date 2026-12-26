import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import { formatBytes, formatDateTime } from "@/lib/i18n";
import { DOC_CATEGORY_LABEL, type DocumentDetail } from "@/lib/types-economy";
import { Badge, ButtonLink, Card } from "@/components/ui";
import { ActionCard } from "@/components/action-card";
import { ActionButton } from "@/components/action-button";
import { loadProject } from "../../context";
import { setDocumentArchived } from "../../economy-actions";
import { UploadForm } from "../upload-form";
import { AiDocPanel } from "@/components/ai-doc-panel";
import { can } from "@/lib/permissions";
import type { DocAnalysis } from "@/lib/types-ai";
import type { BimModel } from "@/lib/types-bim";
import { ProcessBimButton } from "@/components/bim-panels";
import { INDEX_STATUS, type IndexInfo } from "@/lib/types-search";
import { indexDocument } from "../../../../doc-search-actions";
import { DrawingSummaryCard } from "@/components/drawing-summary";

export const metadata: Metadata = { title: "Dokument" };
const isDrawing = (mime: string, name: string) =>
  mime === "application/pdf" || mime === "image/jpeg" || mime === "image/png" || name.toLowerCase().endsWith(".pdf");
const isIfc = (name: string) => name.toLowerCase().endsWith(".ifc");
const STATUS = { ready: ["ok", "nahratá"], pending: ["warn", "nedokončená"], failed: ["crit", "neúspešná"] } as const;

export default async function DocumentPage({ params }: { params: Promise<{ id: string; docId: string }> }) {
  const { id, docId } = await params;
  const { may, membership } = await loadProject(id);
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
  const [analyses, textIndex] = await Promise.all([
    api<DocAnalysis[]>(`/documents/${docId}/ai-analyses`),
    api<IndexInfo | null>(`/documents/${docId}/text-index`).catch(() => null),
  ]);
  const hasReady = d.versions.some((v) => v.status === "ready");
  const bimModels = d.versions.some((v) => isIfc(v.file_name)) ? await api<BimModel[]>(`/documents/${docId}/bim-models`) : [];
  const modelOf = new Map(bimModels.map((m) => [m.version_id, m.id]));
  const hasPdf = d.versions.some((v) => v.status === "ready" && (v.mime_type === "application/pdf" || v.file_name.toLowerCase().endsWith(".pdf")));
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
              {v.status === "ready" && (
                <span className="flex gap-2">
                  {isIfc(v.file_name) && (modelOf.has(v.id)
                    ? <ButtonLink variant="secondary" href={`/projects/${id}/bim/${modelOf.get(v.id)}`}>BIM model</ButtonLink>
                    : canWrite && <ProcessBimButton projectId={id} versionId={v.id} />)}
                  {isDrawing(v.mime_type, v.file_name) && <ButtonLink variant="secondary" href={`/projects/${id}/documents/${d.id}/markup?version=${v.id}`}>Značiť / zdieľať</ButtonLink>}
                  <ButtonLink variant="secondary" prefetch={false} href={`/projects/${id}/documents/download/${v.id}`}>Stiahnuť</ButtonLink>
                </span>
              )}
            </li>
          ))}
        </ul>
      </Card>
      {canWrite && (
        <div className="flex flex-col gap-6">
          <ActionCard title="Nová verzia"><UploadForm projectId={id} documentId={d.id} /></ActionCard>
          <ActionButton action={setDocumentArchived} variant="danger" confirm="Archivovať dokument? Zmizne zo zoznamu, verzie zostanú zachované."
            fields={{ project_id: id, document_id: d.id, version: d.version, archived: "true" }}>Archivovať dokument</ActionButton>
        </div>
      )}
      {hasReady && (
        <Card title="Text pre vyhľadávanie">
          {textIndex ? (
            <div className="flex flex-col gap-2 text-sm">
              <p><Badge tone={INDEX_STATUS[textIndex.status][1]}>{INDEX_STATUS[textIndex.status][0]}</Badge>{" "}
                <span className="text-slate-500">{textIndex.format.toUpperCase()} · {textIndex.parts} častí · {formatDateTime(textIndex.indexed_at)}</span></p>
              {textIndex.ocr_engine && (
                <p className="text-slate-600">
                  OCR: {textIndex.ocr_engine === "tesseract" ? "Tesseract na serveri" : `AI model (${textIndex.ocr_provider})`} ·{" "}
                  {textIndex.ocr_pages} str.{textIndex.ocr_confidence !== null && ` · istota ${Math.round(textIndex.ocr_confidence)} %`}
                </p>
              )}
              {textIndex.message && <p className="text-slate-600">{textIndex.message}</p>}
            </div>
          ) : <p className="text-sm text-slate-600">Aktuálna verzia ešte nie je prečítaná, v jej texte sa nehľadá.</p>}
          {!d.archived && (
            <div className="mt-3 flex flex-wrap gap-2">
              <ActionButton action={indexDocument} fields={{ document_id: d.id }} pendingText="Čítam…">
                {!textIndex ? "Prečítať text" : textIndex.status === "no_text" && ["pdf", "image"].includes(textIndex.format)
                  ? "Rozpoznať text (OCR)" : "Prečítať znova"}
              </ActionButton>
              {textIndex && ["pdf", "image"].includes(textIndex.format) && textIndex.ocr_engine !== "ai"
                && (textIndex.status === "no_text" || textIndex.ocr_engine) && can(membership, "ai.use") && (
                <ActionButton action={indexDocument} fields={{ document_id: d.id, ocr: "ai" }} pendingText="Rozpoznávam…"
                  confirm="Strany skenu sa odošlú AI poskytovateľovi nastavenému vo firme a započítajú sa do limitu AI. Pokračovať?">
                  Rozpoznať cez AI
                </ActionButton>
              )}
              <ButtonLink variant="ghost" href={`/projects/${id}/documents/search`}>Hľadať v dokumentácii</ButtonLink>
            </div>
          )}
        </Card>
      )}
      {textIndex?.drawing && <DrawingSummaryCard s={textIndex.drawing} />}
      {(hasPdf || analyses.length > 0) && (
        <AiDocPanel projectId={id} documentId={d.id} analyses={analyses} isInvoiceDoc={d.category === "invoice"}
          canRun={hasPdf && !d.archived && can(membership, "ai.use")} canInvoice={may("invoice.write")} />
      )}
    </div>
  );
}
