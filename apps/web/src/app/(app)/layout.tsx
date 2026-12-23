import { AppShell } from "@/components/app-shell";
import { api } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";

export default async function AppLayout({ children }: { children: React.ReactNode }) {
  const { me, membership } = await getActiveMembership();
  const org = `/organizations/${membership.organization_id}`;
  // Počty v menu; výpadok jednej časti nesmie zablokovať aplikáciu.
  const [unread, inbox, waiting] = await Promise.all([
    api<{ messages: number }>(`${org}/chat/unread`).then((r) => r.messages).catch(() => 0),
    api<{ unread: number }>(`${org}/inbox/unread`).then((r) => r.unread).catch(() => 0),
    api<{ total: number }>(`${org}/waiting`).then((r) => r.total).catch(() => 0),
  ]);
  return <AppShell me={me} membership={membership} unread={unread} inbox={inbox} waiting={waiting}>{children}</AppShell>;
}
