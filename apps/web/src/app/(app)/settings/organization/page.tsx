import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { api, apiRaw } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import { can } from "@/lib/permissions";
import type { Organization } from "@/lib/types";
import { Card, PageHeader } from "@/components/ui";
import { ContactsCard } from "@/components/contacts-card";
import type { Contacts } from "@/lib/types-outbound";
import { OrgEditForm } from "./org-edit-form";
import { LogoForm } from "./logo-form";
import { StampForm } from "./stamp-form";
import { OrgSecurityForm, type OrgSecurity } from "./org-security-form";

export const metadata: Metadata = { title: "Nastavenia firmy" };

export default async function OrganizationSettingsPage() {
  const { membership } = await getActiveMembership();
  if (!can(membership, "org.settings.manage")) redirect("/dashboard");
  const [org, sec, stampRes, contacts] = await Promise.all([
    api<Organization>(`/organizations/${membership.organization_id}`),
    api<OrgSecurity>(`/organizations/${membership.organization_id}/security`),
    apiRaw(`/organizations/${membership.organization_id}/stamp`),
    api<Contacts>(`/organizations/${membership.organization_id}/contacts`),
  ]);
  const stamp = stampRes.ok ? Buffer.from(await stampRes.arrayBuffer()).toString("base64") : null;
  return (
    <>
      <PageHeader title="Nastavenia firmy" subtitle="Každá zmena sa zapisuje do auditného záznamu." />
      <div className="grid gap-6">
        <Card title="Logo firmy"><LogoForm orgId={org.id} orgName={org.name} logoPath={org.logo_path} animation={membership.logo_animation ?? "zoom-out"} /></Card>
        <Card title="Pečiatka firmy"><StampForm stamp={stamp} /></Card>
        <Card><OrgEditForm org={org} /></Card>
        <ContactsCard orgId={org.id} contacts={contacts} />
        <Card title="Zabezpečenie a uchovávanie údajov"><OrgSecurityForm s={sec} /></Card>
        {membership.roles.includes("owner") && (
          <Card title="Záloha údajov firmy">
            <p className="mb-4 text-sm text-slate-600">ZIP so všetkými tabuľkami firmy (stavby, faktúry, objednávky, sklad, dochádzka, denníky a ďalšie), ktoré otvoríte v Exceli.
              Nahrané súbory a fotky v zálohe nie sú. Obsahuje osobné údaje, uložte ju na bezpečné miesto.</p>
            <a href="/exports/backup" className="inline-flex min-h-10 items-center rounded-lg border border-slate-300 bg-surface px-4 text-sm font-medium hover:bg-slate-50">Stiahnuť zálohu</a>
          </Card>
        )}
      </div>
    </>
  );
}
