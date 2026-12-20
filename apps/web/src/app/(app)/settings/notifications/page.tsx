import type { Metadata } from "next";
import { api } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import { Card, PageHeader } from "@/components/ui";
import { NotificationPrefsForm, type Prefs } from "@/components/notification-prefs-form";

export const metadata: Metadata = { title: "Moje upozornenia" };

export default async function NotificationsPage() {
  const { me, membership } = await getActiveMembership();
  const prefs = await api<Prefs>(`/organizations/${membership.organization_id}/notification-prefs`);
  return (
    <>
      <PageHeader title="Moje upozornenia" subtitle={`E-maily na ${me.email} pre firmu ${membership.organization_name}`} />
      <Card className="max-w-2xl" title="E-mailové upozornenia">
        <NotificationPrefsForm orgId={membership.organization_id} prefs={prefs} />
        <p className="mt-4 text-xs text-slate-500">E-maily obsahujú iba základné údaje a odkaz do aplikácie. Dôvod neprítomnosti ani iné citlivé údaje sa neposielajú.</p>
      </Card>
    </>
  );
}
