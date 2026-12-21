import type { Metadata } from "next";
import Link from "next/link";
import { redirect } from "next/navigation";
import { api } from "@/lib/api";
import { loadProject } from "../context";
import { Card } from "@/components/ui";
import { BulkUpload } from "./bulk-upload";
import { ProposalForm, type Proposal } from "./proposal-form";

export const metadata: Metadata = { title: "Príprava stavby z podkladov" };

export default async function SetupPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const { may } = await loadProject(id);
  if (!may("document.write")) redirect(`/projects/${id}/documents`);
  const proposal = await api<Proposal>(`/projects/${id}/setup/proposal`);
  return (
    <div className="grid gap-6">
      <p className="max-w-3xl text-sm text-slate-600">
        Nahrajte všetky podklady naraz. Aplikácia ich roztriedi, z Excelu pripraví návrh rozpočtu a z technickej správy údaje stavby.
        Nič sa nezapíše bez vášho potvrdenia. Ručný postup v záložkách <Link className="text-accent-700 hover:underline" href={`/projects/${id}/documents`}>Dokumentácia</Link> a{" "}
        <Link className="text-accent-700 hover:underline" href={`/projects/${id}/budget`}>Rozpočet</Link> funguje ďalej.
      </p>
      <Card title="1. Nahrajte podklady" className="max-w-3xl"><BulkUpload projectId={id} /></Card>
      <Card title={`2. Návrh prípravy stavby (dokumenty: ${proposal.documents})`} className="max-w-3xl">
        {proposal.documents === 0
          ? <p className="text-sm text-slate-500">Najprv nahrajte podklady v kroku 1.</p>
          : <ProposalForm projectId={id} p={proposal} canBudget={may("budget.write")} />}
      </Card>
    </div>
  );
}
