import type { Metadata } from "next";
import { redirect } from "next/navigation";
import { api } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import { can } from "@/lib/permissions";
import type { Organization } from "@/lib/types";
import { Card, PageHeader } from "@/components/ui";
import { OrgEditForm } from "./org-edit-form";

export const metadata: Metadata = { title: "Nastavenia firmy" };

export default async function OrganizationSettingsPage() {
  const { membership } = await getActiveMembership();
  if (!can(membership, "org.settings.manage")) redirect("/dashboard");
  const org = await api<Organization>(`/organizations/${membership.organization_id}`);
  return (
    <>
      <PageHeader title="Nastavenia firmy" subtitle="Každá zmena sa zapisuje do auditného záznamu." />
      <Card><OrgEditForm org={org} /></Card>
    </>
  );
}
