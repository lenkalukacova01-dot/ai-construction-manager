"use client";
import { useActionState, useState } from "react";
import { updateMember } from "./actions";
import { Badge, Input, Select } from "@/components/ui";
import { RowToggle } from "@/components/row-toggle";
import { SubmitButton } from "@/components/submit-button";
import type { Member, Role } from "@/lib/types";

const STATUS: Record<Member["status"], { label: string; tone: "ok" | "warn" | "neutral" }> = {
  active: { label: "Aktívny", tone: "ok" }, suspended: { label: "Zablokovaný", tone: "warn" }, removed: { label: "Odobratý", tone: "neutral" },
};

export function MemberRow({ m, roles, canManage, isSelf }: { m: Member; roles: Role[]; canManage: boolean; isSelf: boolean }) {
  const [state, action] = useActionState(updateMember, undefined);
  const [status, setStatus] = useState<string>(m.status);
  return (
    <tr className="align-top">
      <td className="py-3 pr-4"><p className="font-medium">{m.full_name || "—"}{isSelf && <span className="text-xs text-slate-400"> (vy)</span>}</p><p className="text-xs text-slate-500">{m.email}</p></td>
      <td className="py-3 pr-4">{m.role_name}</td>
      <td className="py-3 pr-4"><Badge tone={STATUS[m.status].tone}>{STATUS[m.status].label}</Badge></td>
      <td className="py-3">
        {canManage ? (
          <form action={action} className="flex flex-wrap items-start gap-2">
            <input type="hidden" name="membership_id" value={m.membership_id} />
            <input type="hidden" name="version" value={m.version} />
            <Select name="role_id" defaultValue={roles.find((r) => r.code === m.role_code)?.id} className="w-48" aria-label="Rola">
              {roles.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
            </Select>
            <Select name="status" value={status} onChange={(e) => setStatus(e.target.value)} className="w-36" aria-label="Stav">
              <option value="active">Aktívny</option><option value="suspended">Zablokovať</option><option value="removed">Odobrať</option>
            </Select>
            {status !== "active" && <Input name="status_reason" placeholder="Dôvod (povinný)" className="w-52" required aria-label="Dôvod" />}
            <SubmitButton variant="secondary">Uložiť</SubmitButton>
            {state?.message && <p className={`w-full text-xs ${state.ok ? "text-ok-600" : "text-crit-600"}`} role="status">{state.message}{state.errors?._ ? " " + state.errors._ : ""}</p>}
          </form>
        ) : <span className="text-xs text-slate-400">—</span>}
      </td>
      <RowToggle />
    </tr>
  );
}
