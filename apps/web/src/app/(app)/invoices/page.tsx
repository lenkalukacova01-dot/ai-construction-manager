import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { api } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import { can, canAny } from "@/lib/permissions";
import type { Page, Project } from "@/lib/types";
import type { Invoice } from "@/lib/types-finance";
import { Card, EmptyState, PageHeader, cx } from "@/components/ui";
import { InvoiceTable } from "./invoice-table";
import { NewInvoiceForm } from "./invoice-forms";

export const metadata: Metadata = { title: "Faktúry" };

const FILTERS = [
  { key: "", label: "Všetky" }, { key: "received", label: "Prijaté" }, { key: "issued", label: "Vydané" },
  { key: "unpaid", label: "Neuhradené" }, { key: "overdue", label: "Po splatnosti" }, { key: "draft", label: "Návrhy" },
] as const;

export default async function InvoicesPage({ searchParams }: { searchParams: Promise<{ f?: string; q?: string }> }) {
  const { membership } = await getActiveMembership();
  if (!canAny(membership, "invoice.read.all", "invoice.read.assigned")) notFound();
  const { f = "", q } = await searchParams;
  const query: Record<string, string | undefined> = { q: q?.slice(0, 100), limit: "500" };
  if (f === "received" || f === "issued") query.direction = f;
  if (f === "unpaid") query.unpaid = "true";
  if (f === "overdue") query.overdue = "true";
  if (f === "draft") query.status = "draft";
  const orgId = membership.organization_id;
  const canWrite = canAny(membership, "invoice.write.all", "invoice.write.assigned");
  const [invoices, projects] = await Promise.all([
    api<Invoice[]>(`/organizations/${orgId}/invoices`, { query }),
    canWrite ? api<Page<Project>>(`/organizations/${orgId}/projects`, { query: { limit: "200" } }) : Promise.resolve(null),
  ]);
  const projectOptions = (projects?.items ?? []).filter((p) => p.status !== "archived")
    .map((p) => ({ id: p.id, label: `${p.project_number} · ${p.name}` }));
  return (
    <>
      <PageHeader title="Faktúry" subtitle="Prijaté a vydané faktúry, úhrady a splatnosti" />
      <div className="grid gap-6 xl:grid-cols-3">
        <Card className="xl:col-span-2" title={`Faktúry (${invoices.length})`}>
          <div className="mb-4 flex flex-wrap items-center gap-2">
            {FILTERS.map((x) => (
              <a key={x.key} href={x.key ? `?f=${x.key}` : "?"} aria-current={f === x.key ? "page" : undefined}
                className={cx("rounded-full px-3 py-1 text-sm", f === x.key ? "bg-accent-600 text-white" : "bg-slate-100 text-slate-700 hover:bg-slate-200")}>
                {x.label}
              </a>
            ))}
            <form className="ml-auto">
              {f && <input type="hidden" name="f" value={f} />}
              <input name="q" defaultValue={q} placeholder="Hľadať partnera alebo číslo" aria-label="Hľadať"
                className="min-h-9 rounded-lg border border-slate-300 px-3 text-sm" maxLength={100} />
            </form>
          </div>
          {invoices.length === 0
            ? <EmptyState title="Žiadne faktúry" text="Vytvorte návrh faktúry. Po schválení sa prijatá faktúra zapíše ako náklad stavby." />
            : <InvoiceTable invoices={invoices} showProject />}
        </Card>
        {canWrite && projectOptions.length > 0 && (
          <Card title="Nová faktúra"><NewInvoiceForm projects={projectOptions} /></Card>
        )}
      </div>
      {can(membership, "invoice.read.all") && <p className="mt-4 text-sm text-slate-500"><a className="text-accent-700 hover:underline" href="/cash-flow">Cash flow firmy →</a></p>}
    </>
  );
}
