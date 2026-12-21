import type { Metadata } from "next";
import { api } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import { Card, PageHeader } from "@/components/ui";
import { NotificationPrefsForm, type Prefs } from "@/components/notification-prefs-form";
import { PushDeviceToggle, type PushDevice } from "@/components/push-device-toggle";

export const metadata: Metadata = { title: "Moje upozornenia" };

export default async function NotificationsPage() {
  const { me, membership } = await getActiveMembership();
  const [prefs, push, devices] = await Promise.all([
    api<Prefs>(`/organizations/${membership.organization_id}/notification-prefs`),
    api<{ enabled: boolean; public_key: string | null }>("/push/config"),
    api<PushDevice[]>("/me/push-subscriptions"),
  ]);
  return (
    <>
      <PageHeader title="Moje upozornenia" subtitle={`E-maily na ${me.email} pre firmu ${membership.organization_name}`} />
      <Card className="max-w-2xl" title="E-mailové a push upozornenia">
        <NotificationPrefsForm orgId={membership.organization_id} prefs={prefs} />
        <p className="mt-4 text-xs text-slate-500">E-maily obsahujú iba základné údaje a odkaz do aplikácie. Dôvod neprítomnosti ani iné citlivé údaje sa neposielajú.</p>
      </Card>
      <Card className="mt-6 max-w-2xl" title="Push notifikácie na tomto zariadení">
        <PushDeviceToggle publicKey={push.public_key} devices={devices} />
        <p className="mt-4 text-xs text-slate-500">Notifikácia obsahuje iba nadpis a krátky text upozornenia. Obsah je zašifrovaný pre vaše zariadenie, push služba prehliadača ho neprečíta.</p>
      </Card>
    </>
  );
}
