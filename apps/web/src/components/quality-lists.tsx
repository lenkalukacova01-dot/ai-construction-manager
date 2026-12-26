import Link from "next/link";
import { formatBytes, formatDate, formatDateTime } from "@/lib/i18n";
import {
  INCIDENT_KIND_LABEL, INSPECTION_KIND_LABEL, ISSUE_STATUS_LABEL, ISSUE_STATUS_TONE, SEVERITY_LABEL, SEVERITY_TONE,
  type Attachment, type Incident, type InspectionSummary, type Issue,
} from "@/lib/types-quality";
import { Badge } from "./ui";

export function IssueList({ issues, showProject = false }: { issues: Issue[]; showProject?: boolean }) {
  return (
    <ul className="divide-y divide-slate-100">
      {issues.map((i) => (
        <li key={i.id} className="flex flex-wrap items-start gap-x-3 gap-y-1 py-3">
          <div className="min-w-0 flex-1">
            <Link href={`/quality/issues/${i.id}`} className="font-medium text-accent-700 hover:underline">{i.title}</Link>
            <div className="text-xs text-slate-500">
              {[showProject && i.project_number, i.category === "safety" ? "BOZP" : "Kvalita", i.location,
                i.responsible_name && `zodpovedá ${i.responsible_name}`, i.responsible_supplier_name].filter(Boolean).join(" · ")}
            </div>
          </div>
          <Badge tone={SEVERITY_TONE[i.severity]}>{SEVERITY_LABEL[i.severity]}</Badge>
          <Badge tone={ISSUE_STATUS_TONE[i.status]}>{ISSUE_STATUS_LABEL[i.status]}</Badge>
          {i.due_date && i.status === "open" && (
            <span className={`whitespace-nowrap text-right text-sm tabular-nums ${i.overdue ? "font-semibold text-crit-600" : "text-slate-600"}`}>
              {i.overdue ? "⚠ " : ""}do {formatDate(i.due_date)}
            </span>
          )}
        </li>
      ))}
    </ul>
  );
}

export function InspectionList({ inspections }: { inspections: InspectionSummary[] }) {
  return (
    <ul className="divide-y divide-slate-100">
      {inspections.map((i) => (
        <li key={i.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 py-3">
          <span className="w-24 text-sm tabular-nums text-slate-600">{formatDate(i.inspection_date)}</span>
          <div className="min-w-0 flex-1">
            <Link href={`/quality/inspections/${i.id}`} className="font-medium text-accent-700 hover:underline">{i.title}</Link>
            <div className="text-xs text-slate-500">{[INSPECTION_KIND_LABEL[i.kind], i.location, i.created_by_name].filter(Boolean).join(" · ")}</div>
          </div>
          <span className="text-sm text-slate-600">{i.items_total} bodov{i.items_nok > 0 && <span className="text-crit-600"> · {i.items_nok} nevyhovuje</span>}</span>
          {i.status === "draft" ? <Badge tone="info">Rozpracovaná</Badge>
            : i.result === "ok" ? <Badge tone="ok">Bez nedostatkov</Badge> : <Badge tone="warn">S nedostatkami</Badge>}
        </li>
      ))}
    </ul>
  );
}

export function IncidentList({ incidents, showProject = false }: { incidents: Incident[]; showProject?: boolean }) {
  return (
    <ul className="divide-y divide-slate-100">
      {incidents.map((x) => (
        <li key={x.id} className="flex flex-wrap items-start gap-x-3 gap-y-1 py-3">
          <span className="w-32 text-sm tabular-nums text-slate-600">{formatDateTime(x.occurred_at)}</span>
          <div className="min-w-0 flex-1">
            <Link href={`/quality/incidents/${x.id}`} className="font-medium text-accent-700 hover:underline">{INCIDENT_KIND_LABEL[x.kind]}</Link>
            <span className="text-sm text-slate-700"> – {x.description.length > 90 ? x.description.slice(0, 90) + "…" : x.description}</span>
            <div className="text-xs text-slate-500">{[showProject && x.project_number, x.location, x.reported_by_name && `nahlásil ${x.reported_by_name}`].filter(Boolean).join(" · ")}</div>
          </div>
          <Badge tone={SEVERITY_TONE[x.severity]}>{SEVERITY_LABEL[x.severity]}</Badge>
          <Badge tone={x.status === "open" ? "warn" : "ok"}>{x.status === "open" ? "Otvorený" : "Uzavretý"}</Badge>
        </li>
      ))}
    </ul>
  );
}

export function AttachmentList({ files }: { files: Attachment[] }) {
  if (files.length === 0) return <p className="text-sm text-slate-500">Zatiaľ bez príloh.</p>;
  return (
    <ul className="grid gap-2 sm:grid-cols-2">
      {files.map((f) => (
        <li key={f.id}>
          <a href={`/quality/files/${f.id}`} target="_blank" rel="noopener noreferrer"
            className="flex flex-col rounded-lg p-2 text-sm ring-1 ring-slate-200 hover:bg-slate-50">
            <span className="truncate font-medium text-accent-700">{f.mime_type.startsWith("image/") ? "🖼 " : "📄 "}{f.file_name}</span>
            <span className="text-xs text-slate-500">{[formatBytes(f.size_bytes), f.author_name, f.uploaded_at && formatDateTime(f.uploaded_at)].filter(Boolean).join(" · ")}</span>
          </a>
        </li>
      ))}
    </ul>
  );
}

export function Tile({ label, value, hint, tone }: { label: string; value: number; hint?: string; tone?: "crit" | "warn" }) {
  return (
    <div className="rounded-xl bg-surface p-4 shadow-sm ring-1 ring-slate-200">
      <div className="text-xs uppercase text-slate-500">{label}</div>
      <div className={`mt-1 text-2xl font-semibold tabular-nums ${value > 0 && tone === "crit" ? "text-crit-600" : value > 0 && tone === "warn" ? "text-warn-600" : ""}`}>{value}</div>
      {hint && <div className="text-xs text-slate-500">{hint}</div>}
    </div>
  );
}
