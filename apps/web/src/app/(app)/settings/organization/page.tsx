import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { api } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import { can } from "@/lib/permissions";
import type { Organization } from "@/lib/types";
import { Card, PageHeader } from "@/components/ui";
import { OrgEditForm } from "./org-edit-form";
import { LogoForm } from "./logo-form";
import { OrgSecurityForm, type OrgSecurity } from "./org-security-form";

export const metadata: Metadata = { title: "Nastavenia firmy" };

export default async function OrganizationSettingsPage() {
  const { membership } = await getActiveMembership();
  if (!can(membership, "org.settings.manage")) redirect("/dashboard");
  const [org, sec] = await Promise.all([
    api<Organization>(`/organizations/${membership.organization_id}`),
    api<OrgSecurity>(`/organizations/${membership.organization_id}/security`),
  ]);
  return (
    <>
      <PageHeader title="Nastavenia firmy" subtitle="Každá zmena sa zapisuje do auditného záznamu." />
      <div className="grid gap-6">
        <Card title="Logo firmy"><LogoForm orgId={org.id} orgName={org.name} logoPath={org.logo_path} /></Card>
        <Card><OrgEditForm org={org} /></Card>
        <Card title="Zabezpečenie a uchovávanie údajov"><OrgSecurityForm s={sec} /></Card>
      </div>
    </>
  );
}
