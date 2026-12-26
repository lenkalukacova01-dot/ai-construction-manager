import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { api } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import { can, canAny } from "@/lib/permissions";
import type { Page, Project } from "@/lib/types";
import type { Invoice } from "@/lib/types-finance";
import { Button, Card, EmptyState, Field, Input, PageHeader, Select, chip } from "@/components/ui";
import { ActionCard } from "@/components/action-card";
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
  const exportQuery = new URLSearchParams(Object.entries(query).filter((x): x is [string, string] => !!x[1] && x[0] !== "limit"));
  const now = new Date();
  const lastMonth = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() - 1, 1)).toISOString().slice(0, 7);
  return (
    <>
      <PageHeader title="Faktúry" subtitle="Prijaté a vydané faktúry, úhrady a splatnosti" />
      <div className="grid gap-6 xl:grid-cols-3">
        <Card className="xl:col-span-2" title={`Faktúry (${invoices.length})`}
          actions={invoices.length > 0 && <a className="text-sm font-semibold text-accent-700 hover:underline" href={`/invoices/export?${exportQuery}`}>Stiahnuť Excel</a>}>
          <div className="mb-4 flex flex-wrap items-center gap-2">
            {FILTERS.map((x) => (
              <a key={x.key} href={x.key ? `?f=${x.key}` : "?"} aria-current={f === x.key ? "page" : undefined}
                className={chip(f === x.key)}>
                {x.label}
              </a>
            ))}
            <form className="w-full sm:ml-auto sm:w-auto">
              {f && <input type="hidden" name="f" value={f} />}
              <input name="q" defaultValue={q} placeholder="Hľadať partnera alebo číslo" aria-label="Hľadať"
                className="min-h-11 w-full rounded-lg border border-slate-300 bg-surface px-3 text-sm lg:min-h-9" maxLength={100} />
            </form>
          </div>
          {invoices.length === 0
            ? <EmptyState title="Žiadne faktúry" text="Vytvorte návrh faktúry. Po schválení sa prijatá faktúra zapíše ako náklad stavby." />
            : <InvoiceTable invoices={invoices} showProject />}
        </Card>
        <div className="flex flex-col gap-6">
          {canWrite && projectOptions.length > 0 && (
            <ActionCard title="Nová faktúra"><NewInvoiceForm projects={projectOptions} /></ActionCard>
          )}
          {can(membership, "invoice.pay") && can(membership, "invoice.read.all") && (
            <Card title="Úhrady z banky">
              <p className="mb-4 text-sm text-slate-600">Nahrajte výpis z internet bankingu. Aplikácia k pohybom nájde faktúry a po potvrdení zapíše úhrady.</p>
              <Link className="inline-flex min-h-11 items-center rounded-lg border border-slate-300 bg-surface px-4 text-sm font-semibold hover:bg-slate-50" href="/invoices/bank">Načítať výpis</Link>
            </Card>
          )}
          {can(membership, "invoice.read.all") && (
            <Card title="Balík pre účtovníčku">
              <p className="mb-4 text-sm text-slate-600">Jeden ZIP za mesiac: faktúry, rekapitulácia DPH a úhrady v Exceli, vydané faktúry v PDF, dochádzka a súbory XML na import do MRP-K/S.</p>
              <form action="/invoices/accountant-package" method="get" className="flex flex-col gap-3">
                <Field label="Mesiac" name="month" hint="Faktúry sa zaradia podľa dátumu dodania."><Input name="month" type="month" required defaultValue={lastMonth} /></Field>
                <Field label="Obsah" name="pdf"><Select name="pdf" defaultValue="true"><option value="true">Tabuľky aj PDF faktúry</option><option value="false">Iba tabuľky</option></Select></Field>
                <Button type="submit" variant="secondary" className="self-start">Stiahnuť balík</Button>
              </form>
            </Card>
          )}
        </div>
      </div>
      {can(membership, "invoice.read.all") && <p className="mt-4 text-sm text-slate-500"><a className="text-accent-700 hover:underline" href="/cash-flow">Cash flow firmy →</a></p>}
    </>
  );
}
