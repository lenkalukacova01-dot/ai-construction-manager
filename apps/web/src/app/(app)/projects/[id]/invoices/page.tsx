import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { api } from "@/lib/api";
import type { Invoice } from "@/lib/types-finance";
import { Card, EmptyState } from "@/components/ui";
import { ActionCard } from "@/components/action-card";
import { loadProject } from "../context";
import { InvoiceTable } from "../../../invoices/invoice-table";
import { NewInvoiceForm } from "../../../invoices/invoice-forms";

export const metadata: Metadata = { title: "Faktúry stavby" };

export default async function ProjectInvoicesPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const { project, may } = await loadProject(id);
  if (!may("invoice.read")) notFound();
  const invoices = await api<Invoice[]>(`/organizations/${project.organization_id}/invoices`, { query: { project_id: id, limit: "500" } });
  return (
    <div className="grid gap-6 xl:grid-cols-3">
      <Card className="xl:col-span-2" title={`Faktúry stavby (${invoices.length})`}
        actions={<a className="text-sm text-accent-700 hover:underline" href={`/cash-flow?project=${id}`}>Cash flow stavby</a>}>
        {invoices.length === 0
          ? <EmptyState title="Zatiaľ žiadne faktúry" text="Prijaté faktúry sa po schválení zapíšu ako náklad stavby bez DPH." />
          : <InvoiceTable invoices={invoices} showProject={false} />}
      </Card>
      {may("invoice.write") && project.status !== "archived" && (
        <ActionCard title="Nová faktúra"><NewInvoiceForm projects={[{ id, label: project.name }]} /></ActionCard>
      )}
    </div>
  );
}
