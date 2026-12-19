import { AppShell } from "@/components/app-shell";
import { getActiveMembership } from "@/lib/session";

export default async function AppLayout({ children }: { children: React.ReactNode }) {
  const { me, membership } = await getActiveMembership();
  return <AppShell me={me} membership={membership}>{children}</AppShell>;
}
