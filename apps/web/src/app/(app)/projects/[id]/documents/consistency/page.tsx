import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { api } from "@/lib/api";
import type { Consistency, ConsistencyIssue } from "@/lib/types-ai";
import { Badge, ButtonLink, Card, EmptyState } from "@/components/ui";
import { loadProject } from "../../context";

export const metadata: Metadata = { title: "Kontrola súladu dokumentácie" };
const SEV: Record<ConsistencyIssue["severity"], ["crit" | "warn" | "info", string]> = {
  fail: ["crit", "rozpor"], warn: ["warn", "overiť"], info: ["info", "na kontrolu"],
};
const KIND: Record<ConsistencyIssue["kind"], string> = { conflict: "Rozdiel medzi dokumentmi", revision_change: "Zmena v revízii", coverage: "Iba v jednom dokumente" };

export default async function ConsistencyPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const { may } = await loadProject(id);
  if (!may("document.read")) notFound();
  const c = await api<Consistency>(`/projects/${id}/ai-consistency`);
  return (
    <Card title="AI kontrola súladu dokumentácie" actions={<ButtonLink variant="secondary" href={`/projects/${id}/documents`}>Späť na dokumenty</ButtonLink>}>
      <p className="mb-4 text-sm text-slate-600">Prečítané dokumenty: {c.analysed} z {c.documents}. Dokument prečítate tlačidlom „Prečítať technické údaje“ v jeho detaile.</p>
      {c.issues.length === 0 ? (
        <EmptyState title={c.analysed < 2 ? "Na porovnanie treba aspoň dva prečítané dokumenty alebo dve revízie" : "Nenašli sa rozdiely"}
          text={c.analysed < 2 ? undefined : "Porovnávané parametre sa v prečítaných dokumentoch zhodujú."} />
      ) : (
        <ul className="flex flex-col gap-3">
          {c.issues.map((i, n) => (
            <li key={n} className="rounded-lg border border-slate-200 p-3 text-sm">
              <p className="flex flex-wrap items-center gap-2">
                <Badge tone={SEV[i.severity][0]}>{SEV[i.severity][1]}</Badge>
                <span className="font-semibold text-slate-900">{i.label}</span>
                <span className="text-slate-500">· {KIND[i.kind]}</span>
              </p>
              <p className="mt-1 text-slate-700">{i.detail}</p>
              <ul className="mt-2 grid gap-1 text-xs text-slate-600 sm:grid-cols-2">
                {i.items.map((o, k) => (
                  <li key={k}>
                    <Link className="text-accent-700 hover:underline" href={`/projects/${id}/documents/${o.document_id}`}>{o.title}</Link>
                    {" "}v{o.version_no}{o.page ? `, strana ${o.page}` : ""}: <strong>{o.value}</strong>
                    {o.status === "confirmed" ? " (potvrdené)" : " (návrh AI)"}
                  </li>
                ))}
              </ul>
            </li>
          ))}
        </ul>
      )}
      <p className="mt-4 text-xs text-slate-500">{c.note}</p>
    </Card>
  );
}
