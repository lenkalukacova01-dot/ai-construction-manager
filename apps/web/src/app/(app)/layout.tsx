import { AppShell } from "@/components/app-shell";
import { api } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";

export default async function AppLayout({ children }: { children: React.ReactNode }) {
  const { me, membership } = await getActiveMembership();
  // Počet neprečítaných správ v menu; výpadok chatu nesmie zablokovať aplikáciu.
  const unread = await api<{ messages: number }>(`/organizations/${membership.organization_id}/chat/unread`)
    .then((r) => r.messages).catch(() => 0);
  const inbox = await api<{ unread: number }>(`/organizations/${membership.organization_id}/inbox/unread`)
    .then((r) => r.unread).catch(() => 0);
  return <AppShell me={me} membership={membership} unread={unread} inbox={inbox}>{children}</AppShell>;
}
