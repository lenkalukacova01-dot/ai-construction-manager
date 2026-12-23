"use client";
import { startTransition, useActionState, useState } from "react";
import { deletePhotos } from "@/app/(app)/panel-actions";
import { formatBytes, formatDate, formatDateTime } from "@/lib/i18n";
import { KIND_LABEL, type PhotoRow } from "@/lib/types-panel";
import { FormMessage } from "./form-message";
import { Button, EmptyState } from "./ui";

/** Zoznam fotiek z tabletov. Mazanie po jednej aj hromadne; náhľady sa nenačítavajú, lebo každé zobrazenie sa zapisuje. */
export function PhotoTable({ orgId, photos, canDelete }: { orgId: string; photos: PhotoRow[]; canDelete: boolean }) {
  const [state, action, pending] = useActionState(deletePhotos, undefined);
  const [sel, setSel] = useState<Set<string>>(new Set());
  const chosen = photos.filter((p) => sel.has(p.event_id));
  const toggle = (id: string) => setSel((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; });
  const remove = (ids: string[], question: string) => {
    if (!window.confirm(`${question} Zmazanie sa nedá vrátiť. Záznam dochádzky ostane.`)) return;
    const fd = new FormData();
    fd.set("org_id", orgId);
    ids.forEach((i) => fd.append("ids", i));
    setSel(new Set());
    startTransition(() => action(fd));
  };
  return (
    <form className="flex flex-col gap-3" action={() => remove(chosen.map((p) => p.event_id), `Zmazať označené fotky (${chosen.length})?`)}>
      <FormMessage state={state} />
      {photos.length === 0 ? <EmptyState title="Žiadne fotky" text="V tomto výbere nie sú uložené žiadne fotky z tabletov." /> : <>
        {canDelete && (
          <div className="flex flex-wrap items-center gap-3">
            <label className="flex min-h-11 items-center gap-2 text-sm font-medium">
              <input type="checkbox" className="h-5 w-5" checked={chosen.length === photos.length} onChange={(e) => setSel(e.target.checked ? new Set(photos.map((p) => p.event_id)) : new Set())} />
              Označiť všetky na strane ({photos.length})</label>
            <Button variant="danger" disabled={pending || chosen.length === 0}>{pending ? "Mažem…" : `Zmazať označené (${chosen.length})`}</Button>
          </div>
        )}
        <ul className="divide-y divide-slate-100 border-t border-slate-100">
          {photos.map((p) => (
            <li key={p.event_id} className="flex flex-wrap items-center gap-x-4 gap-y-1 py-2 text-sm">
              <label className="flex min-h-11 min-w-0 flex-1 basis-60 items-center gap-3">
                {canDelete && <input type="checkbox" className="h-5 w-5 shrink-0" checked={sel.has(p.event_id)} onChange={() => toggle(p.event_id)} />}
                <span className="min-w-0"><span className="block font-medium text-slate-900">{p.employee_name}</span>
                  <span className="block text-slate-600">{KIND_LABEL[p.kind]} {formatDateTime(p.occurred_at)} · {p.project_name}</span>
                  <span className="block text-xs text-slate-500">{formatBytes(p.size_bytes)} · zmaže sa {formatDate(p.delete_after)}</span></span>
              </label>
              <div className="ml-auto flex items-center gap-2">
              <a className="inline-flex min-h-11 items-center font-semibold text-accent-700 hover:underline" href={`/attendance/photo/${p.event_id}`} target="_blank" rel="noreferrer">Zobraziť</a>
              {canDelete && <Button type="button" variant="ghost" disabled={pending} aria-label={`Zmazať fotku ${p.employee_name} ${formatDateTime(p.occurred_at)}`}
                onClick={() => remove([p.event_id], "Zmazať túto fotku?")}>Zmazať</Button>}
              </div>
            </li>
          ))}
        </ul>
      </>}
    </form>
  );
}
