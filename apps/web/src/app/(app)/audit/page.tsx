import { cardLabels } from "@/components/data-table";
import type { Metadata } from "next";
import Link from "next/link";
import { redirect } from "next/navigation";
import { api } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import { can } from "@/lib/permissions";
import { formatDateTime, t } from "@/lib/i18n";
import type { AuditEntry, Member, Page } from "@/lib/types";
import { Badge, Card, EmptyState, PageHeader } from "@/components/ui";

export const metadata: Metadata = { title: "Audit" };

const TABLES: Record<string, string> = {
  organizations: "Firma", organization_settings: "Nastavenia", user_roles: "Členstvo", invitations: "Pozvánka",
  user_project_assignments: "Priradenie k stavbe", user_permission_overrides: "Výnimka z oprávnení", projects: "Projekt",
  roles: "Rola", role_permissions: "Oprávnenie roly",
  passports: "Pas budovy", assets: "Zariadenie v pase budovy", codes: "QR kód pasu budovy",
};
const PAGE = 100;

function diff(e: AuditEntry): string {
  const keys = Object.keys(e.new_values ?? e.old_values ?? {}).filter((k) => !["id", "created_at", "updated_at", "created_by", "updated_by", "version", "organization_id"].includes(k));
  if (e.action !== "UPDATE") return keys.slice(0, 4).join(", ");
  return keys.map((k) => `${k}: ${JSON.stringify(e.old_values?.[k])} → ${JSON.stringify(e.new_values?.[k])}`).join("; ");
}

export default async function AuditPage({ searchParams }: { searchParams: Promise<{ page?: string }> }) {
  const { membership } = await getActiveMembership();
  if (!can(membership, "audit.read")) redirect("/dashboard");
  const page = Math.max(0, Number((await searchParams).page ?? 0) || 0);
  const org = membership.organization_id;
  const [log, members] = await Promise.all([
    api<Page<AuditEntry>>(`/organizations/${org}/audit-logs`, { query: { limit: String(PAGE), offset: String(page * PAGE) } }),
    api<Member[]>(`/organizations/${org}/members`),
  ]);
  const who = new Map(members.map((m) => [m.user_id, m.full_name || m.email || m.user_id]));

  return (
    <>
      <PageHeader title="Auditný záznam" subtitle="Kto, kedy a čo zmenil. Záznamy nie je možné upraviť ani zmazať." />
      <Card>
        {log.items.length === 0 ? <EmptyState title="Žiadne záznamy" text="Zmeny v údajoch firmy sa zapisujú automaticky." /> : (
          <div className="overflow-x-auto">
            <table className="cards t3 w-full text-left text-sm" style={cardLabels("Čas", "Používateľ", "Akcia", "Objekt", "Zmena")}>
              <thead className="border-b border-slate-200 text-xs uppercase text-slate-500">
                <tr><th className="py-2 pr-4">Čas</th><th className="py-2 pr-4">Používateľ</th><th className="py-2 pr-4">Akcia</th><th className="py-2 pr-4">Objekt</th><th className="py-2">Zmena</th></tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {log.items.map((e) => (
                  <tr key={e.id} className="align-top">
                    <td className="py-2 pr-4 whitespace-nowrap">{formatDateTime(e.created_at)}</td>
                    <td className="py-2 pr-4">{e.actor_user_id ? who.get(e.actor_user_id) ?? "Bývalý člen" : "Systém"}</td>
                    <td className="py-2 pr-4"><Badge tone={e.action === "DELETE" ? "crit" : e.action === "UPDATE" ? "info" : "neutral"}>{t(`audit.${e.action}`)}</Badge></td>
                    <td className="py-2 pr-4">{TABLES[e.table_name] ?? e.table_name}</td>
                    <td className="max-w-xl py-2 font-mono text-xs break-words text-slate-600">{diff(e)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <div className="mt-4 flex justify-between text-sm">
          {page > 0 ? <Link href={`/audit?page=${page - 1}`} className="text-accent-700 hover:underline">← Novšie</Link> : <span />}
          {log.items.length === PAGE && <Link href={`/audit?page=${page + 1}`} className="text-accent-700 hover:underline">Staršie →</Link>}
        </div>
      </Card>
    </>
  );
}
