import { formatDate } from "@/lib/i18n";
import { PRIORITY_LABEL, TASK_STATUS_LABEL, TASK_STATUS_TONE, type Task, type TaskStatus } from "@/lib/types-diary";
import { deleteTask, setTaskStatus } from "@/app/(app)/diary-actions";
import { ActionButton } from "./action-button";
import { Badge } from "./ui";

/** Ďalší krok, ktorý dáva zmysel z daného stavu (riešiteľ nemôže úlohu zrušiť). */
const NEXT: Record<TaskStatus, { to: TaskStatus; label: string }[]> = {
  open: [{ to: "in_progress", label: "Začať" }, { to: "done", label: "Hotovo" }],
  in_progress: [{ to: "done", label: "Hotovo" }, { to: "open", label: "Vrátiť" }],
  done: [{ to: "open", label: "Znovu otvoriť" }],
  cancelled: [{ to: "open", label: "Obnoviť" }],
};

export function TaskList({ tasks, showProject = false }: { tasks: Task[]; showProject?: boolean }) {
  return (
    <ul className="divide-y divide-slate-100">
      {tasks.map((t) => (
        <li key={t.id} className="flex flex-wrap items-start gap-3 py-3">
          <div className="min-w-0 flex-1">
            <p className={t.status === "done" || t.status === "cancelled" ? "font-medium text-slate-500 line-through" : "font-medium text-slate-900"}>{t.title}</p>
            <p className="mt-0.5 flex flex-wrap gap-x-3 gap-y-1 text-xs text-slate-500">
              {showProject && <span>{t.project_number} · {t.project_name}</span>}
              <span>{t.assignee_name ?? "nepridelená"}</span>
              {t.due_date && <span className={t.overdue ? "font-semibold text-crit-600" : undefined}>{t.overdue ? "Po termíne: " : "Termín: "}{formatDate(t.due_date)}</span>}
              {t.priority !== "normal" && <span>Priorita: {PRIORITY_LABEL[t.priority]}</span>}
            </p>
            {t.description && <p className="mt-1 whitespace-pre-line text-sm text-slate-600">{t.description}</p>}
          </div>
          <Badge tone={t.overdue ? "crit" : TASK_STATUS_TONE[t.status]}>{TASK_STATUS_LABEL[t.status]}</Badge>
          <div className="flex flex-wrap gap-1">
            {(t.status === "cancelled" && !t.can_manage ? [] : NEXT[t.status]).map((n) => (
              <ActionButton key={n.to} action={setTaskStatus} variant="ghost" pendingText="…" fields={{ task_id: t.id, status: n.to, version: t.version }}>{n.label}</ActionButton>
            ))}
            {t.can_manage && t.status !== "cancelled" && t.status !== "done" && (
              <ActionButton action={setTaskStatus} variant="ghost" pendingText="…" fields={{ task_id: t.id, status: "cancelled", version: t.version }}>Zrušiť</ActionButton>
            )}
            {t.can_manage && <ActionButton action={deleteTask} variant="ghost" pendingText="…" confirm="Zmazať úlohu natrvalo?" fields={{ task_id: t.id }}>Zmazať</ActionButton>}
          </div>
        </li>
      ))}
    </ul>
  );
}
