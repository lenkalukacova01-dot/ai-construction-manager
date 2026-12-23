import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { can } from "@/lib/permissions";
import { getActiveMembership } from "@/lib/session";
import { PageHeader } from "@/components/ui";
import { StatementImport } from "./statement-import";

export const metadata: Metadata = { title: "Bankový výpis" };

export default async function BankPage() {
  const { membership } = await getActiveMembership();
  if (!can(membership, "invoice.pay") || !can(membership, "invoice.read.all")) notFound();
  return (
    <>
      <PageHeader title="Úhrady z bankového výpisu" subtitle="Aplikácia nájde faktúry podľa variabilného symbolu, úhrady potvrdíte vy" />
      <p className="-mt-3 mb-5 text-sm"><Link className="text-accent-700 hover:underline" href="/invoices">← Faktúry</Link></p>
      <StatementImport />
    </>
  );
}
