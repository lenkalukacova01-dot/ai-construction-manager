import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { api } from "@/lib/api";
import { GAP_LABEL, type Handover } from "@/lib/types-handover";
import { Card } from "@/components/ui";
import { loadProject } from "../../context";
import { HandoverForm } from "./form";

export const metadata: Metadata = { title: "Odovzdanie stavby" };

export default async function HandoverPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const { may } = await loadProject(id);
  if (!may("passport.publish")) notFound();
  const d = await api<Handover>(`/projects/${id}/handover`);
  const empty = d.documents.filter((x) => x.files === 0 && ["drawing", "protocol", "technical_report"].includes(x.category));
  const names: Record<string, string> = { drawing: "projekt skutočného vyhotovenia alebo výkresy", protocol: "protokoly a skúšky", technical_report: "technické správy" };
  const ok = d.has_passport && d.gaps.length === 0 && d.open_issues === 0 && d.draft_inspections === 0 && empty.length === 0;
  return (
    <>
      <div className="mb-4 flex flex-wrap items-center gap-3">
        <Link className="text-sm text-accent-700 hover:underline" href={`/projects/${id}/passport`}>← Pas budovy</Link>
        <h2 className="text-lg font-semibold">Odovzdanie stavby</h2>
      </div>
      <div className="grid gap-6 xl:grid-cols-3">
        <div className="min-w-0 xl:col-span-2"><Card title="Čo má byť v balíku"><HandoverForm projectId={id} data={d} /></Card></div>
        <div className="min-w-0">
          <Card title="Skontrolujte pred odovzdaním">
            {ok ? <p className="text-sm text-ok-600">Nič nechýba.</p> : (
              <ul className="flex flex-col gap-3 text-sm">
                {!d.has_passport && <li><Link className="text-accent-700 underline" href={`/projects/${id}/passport`}>Pas budovy</Link> ešte nie je založený.</li>}
                {d.open_issues > 0 && <li>Neuzavreté nedostatky: <Link className="text-accent-700 underline" href={`/projects/${id}/quality`}>{d.open_issues}</Link></li>}
                {d.draft_inspections > 0 && <li>Rozpracované kontroly, ktoré v balíku nebudú: <Link className="text-accent-700 underline" href={`/projects/${id}/quality`}>{d.draft_inspections}</Link></li>}
                {empty.length > 0 && <li>V dokumentoch chýbajú: {empty.map((x) => names[x.category]).join(", ")}. <Link className="text-accent-700 underline" href={`/projects/${id}/documents`}>Doplniť</Link></li>}
                {d.gaps.map((g) => <li key={g.id}><Link className="text-accent-700 underline" href={`/passports/assets/${g.id}`}>{g.name}</Link>: chýba {g.missing.map((m) => GAP_LABEL[m]).join(", ")}</li>)}
              </ul>
            )}
            <p className="mt-4 text-xs text-slate-500">Kontrola je pomôcka podľa údajov v aplikácii. Úplný zoznam dokladov určuje zmluva a stavebný úrad.</p>
          </Card>
        </div>
      </div>
    </>
  );
}
