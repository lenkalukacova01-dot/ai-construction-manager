"use client";
import { useState, useTransition } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { applySetup, readProjectTexts } from "./actions";
import { DOC_CATEGORY_LABEL, type DocCategory } from "@/lib/types-economy";
import { Alert, Button } from "@/components/ui";

export type Proposal = {
  project_version: number; documents: number; indexed: number;
  categories: { document_id: string; title: string; file_name: string | null; version: number; current: DocCategory; suggested: DocCategory;
    suggested_label: string; reason: string; apply_by_default: boolean }[];
  budgets: { document_id: string; title: string; file_name: string; items: number; errors: string[] }[];
  fields: { field: "client_name" | "site_address"; label: string; current: string | null; value: string; source: string;
    document_id: string; apply_by_default: boolean }[];
  technical_reports: string[];
};

export function ProposalForm({ projectId, p, canBudget }: { projectId: string; p: Proposal; canBudget: boolean }) {
  const router = useRouter();
  const [pending, start] = useTransition();
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [cats, setCats] = useState(() => new Set(p.categories.filter((c) => c.apply_by_default).map((c) => c.document_id)));
  const [budgets, setBudgets] = useState(() => new Set(canBudget && p.budgets.length === 1 && !p.budgets[0].errors.length ? [p.budgets[0].document_id] : []));
  const [fields, setFields] = useState(() => new Set(p.fields.filter((f) => f.apply_by_default).map((f) => f.field)));
  const toggle = <T,>(set: Set<T>, v: T, setter: (s: Set<T>) => void) => {
    const n = new Set(set);
    if (n.has(v)) n.delete(v); else n.add(v);
    setter(n);
  };
  const notIndexed = p.documents - p.indexed;

  const readTexts = () => start(async () => {
    let left = notIndexed;
    for (let i = 0; i < 20 && left > 0; i++) {
      const r = await readProjectTexts(projectId);
      if (!r.ok) { setMsg({ ok: false, text: r.message ?? "Čítanie zlyhalo." }); break; }
      left = r.remaining;
    }
    router.refresh();
  });

  const apply = () => start(async () => {
    const value = (f: "client_name" | "site_address") => (fields.has(f) ? p.fields.find((x) => x.field === f)?.value ?? null : null);
    const r = await applySetup(projectId, {
      project_version: p.project_version,
      categories: p.categories.filter((c) => cats.has(c.document_id)).map((c) => ({ document_id: c.document_id, version: c.version, category: c.suggested })),
      budget_document_ids: [...budgets], client_name: value("client_name"), site_address: value("site_address"),
    });
    setMsg({ ok: r.ok, text: r.message });
    if (r.ok) router.refresh();
  });

  const nothing = !p.categories.length && !p.budgets.length && !p.fields.length;
  return (
    <div className="flex flex-col gap-5 text-sm">
      {msg && <Alert tone={msg.ok ? "ok" : "crit"}>{msg.text}</Alert>}
      {notIndexed > 0 && (
        <div className="flex flex-wrap items-center gap-3 rounded-lg bg-slate-50 p-3">
          <span>Neprečítané dokumenty: {notIndexed}. Návrh je presnejší, keď AI prečíta ich text (aj skeny a výkresy).</span>
          <Button type="button" variant="secondary" disabled={pending} onClick={readTexts}>{pending ? "Čítam…" : "Prečítať texty"}</Button>
        </div>
      )}
      {nothing && <p className="text-slate-500">Momentálne nie je čo navrhnúť. Kategórie dokumentov aj údaje stavby zodpovedajú podkladom.</p>}

      {p.categories.length > 0 && (
        <section>
          <h3 className="mb-2 font-semibold text-slate-900">Zaradenie dokumentov</h3>
          <ul className="flex flex-col gap-2">
            {p.categories.map((c) => (
              <li key={c.document_id}>
                <label className="flex items-start gap-3">
                  <input type="checkbox" className="mt-1 h-4 w-4" checked={cats.has(c.document_id)} onChange={() => toggle(cats, c.document_id, setCats)} />
                  <span><span className="font-medium">{c.title}</span>: {DOC_CATEGORY_LABEL[c.current]} → <strong>{c.suggested_label}</strong>
                    <span className="block text-xs text-slate-500">Dôvod: {c.reason}</span></span>
                </label>
              </li>
            ))}
          </ul>
        </section>
      )}

      {p.budgets.length > 0 && (
        <section>
          <h3 className="mb-2 font-semibold text-slate-900">Rozpočet z nahratého súboru</h3>
          <ul className="flex flex-col gap-2">
            {p.budgets.map((b) => (
              <li key={b.document_id}>
                <label className="flex items-start gap-3">
                  <input type="checkbox" className="mt-1 h-4 w-4" disabled={!canBudget || b.errors.length > 0}
                    checked={budgets.has(b.document_id)} onChange={() => toggle(budgets, b.document_id, setBudgets)} />
                  <span><span className="font-medium">{b.file_name}</span>{b.errors.length === 0 ? ` – ${b.items} položiek, kódy ostanú ako v súbore` : ""}
                    {b.errors.length > 0 && <span className="block text-xs text-crit-600">Súbor sa nedá použiť: {b.errors.join("; ")}</span>}
                    {!canBudget && <span className="block text-xs text-slate-500">Na vytvorenie rozpočtu nemáte oprávnenie.</span>}
                  </span>
                </label>
              </li>
            ))}
          </ul>
          <p className="mt-1 text-xs text-slate-500">Vytvorí sa nová verzia rozpočtu ako návrh. Schválite ju sami v záložke Rozpočet.</p>
        </section>
      )}

      {p.fields.length > 0 && (
        <section>
          <h3 className="mb-2 font-semibold text-slate-900">Údaje stavby z dokumentácie</h3>
          <ul className="flex flex-col gap-2">
            {p.fields.map((f) => (
              <li key={f.field}>
                <label className="flex items-start gap-3">
                  <input type="checkbox" className="mt-1 h-4 w-4" checked={fields.has(f.field)} onChange={() => toggle(fields, f.field, setFields)} />
                  <span>{f.label}: <strong>{f.value}</strong>{f.current ? <span className="text-slate-500"> (teraz: {f.current})</span> : null}
                    <span className="block text-xs text-slate-500">Zdroj: <Link className="text-accent-700 hover:underline" href={`/projects/${projectId}/documents/${f.document_id}`}>{f.source}</Link></span></span>
                </label>
              </li>
            ))}
          </ul>
        </section>
      )}

      {!nothing && (
        <Button type="button" className="self-start" disabled={pending} onClick={apply}>
          {pending ? "Ukladám…" : "Použiť vybrané návrhy"}
        </Button>
      )}

      {p.technical_reports.length > 0 && (
        <section>
          <h3 className="mb-2 font-semibold text-slate-900">Ďalší krok: technické údaje</h3>
          <p className="text-slate-600">AI vytiahne z technických správ profesiu a parametre (betón, výstuž, požiarna odolnosť…) s odkazom na stranu.
            Otvorte dokument a kliknite na „Prečítať technické údaje“:</p>
          <ul className="mt-1 list-disc pl-5">
            {p.technical_reports.slice(0, 10).map((id) => (
              <li key={id}><Link className="text-accent-700 hover:underline" href={`/projects/${projectId}/documents/${id}`}>otvoriť technickú správu</Link></li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
