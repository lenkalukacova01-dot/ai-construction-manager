"use client";
import Link from "next/link";
import { useActionState } from "react";
import { askDocuments, type AskState } from "@/app/(app)/doc-search-actions";
import type { Hit } from "@/lib/types-search";
import { Alert, Field, Textarea } from "./ui";
import { SubmitButton } from "./submit-button";
import { FormMessage } from "./form-message";

export function HitList({ projectId, hits, highlight = [] }: { projectId: string; hits: Hit[]; highlight?: number[] }) {
  return (
    <ol className="flex flex-col gap-3">
      {hits.map((h) => (
        <li key={`${h.version_id}-${h.n}`} className={`rounded-lg p-3 text-sm ring-1 ${highlight.includes(h.n) ? "bg-accent-50 ring-accent-600" : "ring-slate-200"}`}>
          <div className="flex flex-wrap items-baseline gap-x-2">
            <span className="font-semibold text-slate-500">[{h.n}]</span>
            <Link className="font-medium text-accent-700 hover:underline" href={`/projects/${projectId}/documents/${h.document_id}`}>{h.title}</Link>
            <span className="text-xs text-slate-500">{h.location} · verzia {h.version_no} · {h.file_name}</span>
          </div>
          <p className="mt-1 text-slate-700">{h.snippet}</p>
        </li>
      ))}
    </ol>
  );
}

export function AskForm({ projectId }: { projectId: string }) {
  const [state, action] = useActionState<AskState | undefined, FormData>(askDocuments, undefined);
  const r = state?.result;
  return (
    <div className="flex flex-col gap-4">
      <form action={action} className="flex flex-col gap-3">
        <input type="hidden" name="project_id" value={projectId} />
        <FormMessage state={state && !state.ok ? state : undefined} />
        <Field label="Otázka" name="question" error={state?.errors?.question} hint="Napr. „Aká hydroizolácia je navrhnutá pre spodnú stavbu?“">
          <Textarea name="question" rows={2} maxLength={500} required defaultValue={r?.question} />
        </Field>
        <div><SubmitButton pendingText="Hľadám v dokumentácii…">Opýtať sa</SubmitButton></div>
      </form>
      {r && (
        <div className="flex flex-col gap-3">
          {r.answer && (
            <div className="rounded-lg bg-surface p-4 ring-1 ring-slate-200">
              <p className="whitespace-pre-line text-sm text-slate-800">{r.answer}</p>
              <p className="mt-2 text-xs text-slate-500">Odpoveď vytvoril AI model ({r.model ?? r.provider}) iba z úryvkov nižšie. Overte ju v zdrojových dokumentoch; AI nepotvrdzuje statiku ani súlad s predpismi.</p>
            </div>
          )}
          {r.message && <Alert tone={r.uncited ? "warn" : "info"}>{r.message}</Alert>}
          {r.sources.length > 0 && <HitList projectId={projectId} hits={r.sources} highlight={r.cited} />}
        </div>
      )}
    </div>
  );
}
