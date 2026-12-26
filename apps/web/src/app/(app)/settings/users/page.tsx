import { cardTable, Rows } from "@/components/data-table";
import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { api } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import { can } from "@/lib/permissions";
import { formatDate, t } from "@/lib/i18n";
import type { Invitation, Member, Role } from "@/lib/types";
import { Badge, Card, PageHeader } from "@/components/ui";
import { ActionCard } from "@/components/action-card";
import { InviteForm } from "./invite-form";
import { MemberRow } from "./member-row";
import { revokeInvitation } from "./actions";

export const metadata: Metadata = { title: "Používatelia" };

export default async function UsersPage() {
  const { me, membership } = await getActiveMembership();
  if (!can(membership, "users.read")) redirect("/dashboard");
  const org = membership.organization_id;
  const canInvite = can(membership, "users.invite");
  const canManage = can(membership, "users.manage");
  const [members, roles, invitations] = await Promise.all([
    api<Member[]>(`/organizations/${org}/members`),
    api<Role[]>(`/organizations/${org}/roles`),
    canInvite ? api<Invitation[]>(`/organizations/${org}/invitations`) : Promise.resolve([] as Invitation[]),
  ]);
  const assignable = can(membership, "org.owner.assign") ? roles : roles.filter((r) => r.code !== "owner");
  const roleName = new Map(roles.map((r) => [r.id, r.name]));
  const pending = invitations.filter((i) => i.status === "pending");

  return (
    <>
      <PageHeader title="Používatelia a roly" subtitle="Každý používateľ má vlastný účet; oprávnenia vyplývajú z roly a priradenia k stavbám." />
      <div className="grid gap-6 xl:grid-cols-3">
        <Card title={`Členovia (${members.length})`} className="xl:col-span-2">
          <div className="overflow-x-auto">
            <table {...cardTable("w-full text-left text-sm", "Používateľ", "!Rola", "!Stav", "Úpravy")}>
              <thead className="border-b border-slate-200 text-xs uppercase text-slate-500">
                <tr><th className="py-2 pr-4">Používateľ</th><th className="py-2 pr-4">Rola</th><th className="py-2 pr-4">Stav</th><th className="py-2">Úpravy</th></tr>
              </thead>
              <Rows className="divide-y divide-slate-100">
                {members.map((m) => <MemberRow key={m.membership_id} m={m} roles={assignable} canManage={canManage} isSelf={m.user_id === me.id} />)}
              </Rows>
            </table>
          </div>
        </Card>
        <div className="flex flex-col gap-6">
          {canInvite && <ActionCard title="Pozvať používateľa"><InviteForm roles={assignable} /></ActionCard>}
          {canInvite && (
            <Card title={`Čakajúce pozvánky (${pending.length})`}>
              {pending.length === 0 ? <p className="text-sm text-slate-500">Žiadne čakajúce pozvánky.</p> : (
                <ul className="divide-y divide-slate-100">
                  {pending.map((i) => (
                    <li key={i.id} className="flex items-center justify-between gap-3 py-2 text-sm">
                      <div><p className="font-medium">{i.email}</p><p className="text-xs text-slate-500">{roleName.get(i.role_id)} · platí do {formatDate(i.expires_at)}</p></div>
                      <form action={revokeInvitation}><input type="hidden" name="id" value={i.id} />
                        <button className="min-h-10 rounded-lg px-3 text-xs font-semibold text-crit-600 hover:bg-red-50">Zrušiť</button></form>
                    </li>
                  ))}
                </ul>
              )}
              {invitations.length > pending.length && (
                <p className="mt-3 text-xs text-slate-400">Ďalšie: {invitations.filter((i) => i.status !== "pending").map((i) => `${i.email} (${t(`invitationStatus.${i.status}`)})`).join(", ")}</p>
              )}
            </Card>
          )}
          <Card title="Roly v systéme">
            <ul className="flex flex-col gap-2 text-sm">
              {roles.map((r) => <li key={r.id}><Badge tone={r.is_system ? "info" : "neutral"}>{r.name}</Badge><p className="mt-1 text-xs text-slate-500">{r.description}</p></li>)}
            </ul>
          </Card>
        </div>
      </div>
    </>
  );
}
