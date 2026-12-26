import { cardLabels } from "@/components/data-table";
import type { Metadata } from "next";
import { api } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import { formatDateTime } from "@/lib/i18n";
import type { AiRun, AiSettings } from "@/lib/types-ai";
import { Badge, Card, PageHeader } from "@/components/ui";
import { AiSettingsForm, TestProviderButton } from "@/components/ai-forms";

export const metadata: Metadata = { title: "Nastavenie AI" };

const STATUS: Record<string, { label: string; tone: "ok" | "crit" | "warn" | "neutral" | "info" }> = {
  ok: { label: "OK", tone: "ok" }, error: { label: "Chyba", tone: "crit" }, limited: { label: "Limit", tone: "warn" },
  disabled: { label: "Vypnuté", tone: "neutral" }, test: { label: "Test", tone: "info" },
};

export default async function AiSettingsPage() {
  const { membership: m } = await getActiveMembership();
  const org = m.organization_id;
  const s = await api<AiSettings>(`/organizations/${org}/ai/settings`);
  const runs = s.can_manage ? await api<AiRun[]>(`/organizations/${org}/ai/runs`) : [];
  return (
    <>
      <PageHeader title="Nastavenie AI" subtitle="Poskytovateľa a model môžete kedykoľvek prepnúť; zmena platí hneď pre celú firmu." />
      <div className="grid gap-6 xl:grid-cols-3">
        <div className="flex flex-col gap-6 xl:col-span-2">
          <Card title="Poskytovateľ a limity">
            {s.can_manage ? <AiSettingsForm orgId={org} settings={s} /> : (
              <p className="text-sm text-slate-600">Aktuálne: <strong>{s.provider_label}</strong>{s.effective_model && ` · ${s.effective_model}`}.
                Meniť ho môže správca firmy.</p>
            )}
          </Card>
          {s.can_manage && (
            <Card title="Audit AI (posledných 200 behov)">
              {runs.length === 0 ? <p className="text-sm text-slate-500">Zatiaľ žiadne otázky.</p> : (
                <div className="overflow-x-auto">
                  <table className="cards w-full min-w-[640px] text-sm" style={cardLabels("Čas", "Používateľ", "Agent", "Poskytovateľ", "Údaje", "Stav")}>
                    <thead><tr className="text-left text-xs uppercase text-slate-500">
                      <th className="py-2 pr-3">Čas</th><th className="py-2 pr-3">Používateľ</th><th className="py-2 pr-3">Agent</th>
                      <th className="py-2 pr-3">Poskytovateľ</th><th className="py-2 pr-3">Údaje</th><th className="py-2 pr-3">Stav</th>
                    </tr></thead>
                    <tbody className="divide-y divide-slate-100">
                      {runs.map((r) => (
                        <tr key={r.id}>
                          <td className="py-2 pr-3 whitespace-nowrap">{formatDateTime(r.created_at)}</td>
                          <td className="py-2 pr-3">{r.user_name ?? "—"}</td>
                          <td className="py-2 pr-3">{r.agent}</td>
                          <td className="py-2 pr-3">{r.provider}{r.model && <span className="text-xs text-slate-500"> · {r.model}</span>}</td>
                          <td className="py-2 pr-3 text-xs text-slate-500">{r.tools.join(", ")}</td>
                          <td className="py-2 pr-3"><Badge tone={STATUS[r.status]?.tone ?? "neutral"}>{STATUS[r.status]?.label ?? r.status}</Badge>
                            {r.error && <div className="text-xs text-crit-600">{r.error}</div>}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>
          )}
        </div>
        <div className="flex flex-col gap-6">
          <Card title="Stav">
            <dl className="grid gap-2 text-sm">
              <div><dt className="text-slate-500">Aktívny poskytovateľ</dt><dd>{s.provider_label}{s.effective_model && ` · ${s.effective_model}`}</dd></div>
              <div><dt className="text-slate-500">AI asistent</dt><dd>{s.enabled ? "zapnutý" : "vypnutý"}</dd></div>
              <div><dt className="text-slate-500">Otázky tento mesiac</dt><dd>{s.month_runs} / {s.monthly_limit}</dd></div>
            </dl>
            {s.can_manage && <div className="mt-4"><TestProviderButton orgId={org} /></div>}
          </Card>
          <Card title="Ako pridať poskytovateľa">
            <p className="text-sm text-slate-600">Kľúč sa z bezpečnostných dôvodov nezadáva v aplikácii. Vloží ho správca servera ako premennú prostredia API
              (napr. <code>ACM_AI_MISTRAL_API_KEY</code>, <code>ACM_AI_GEMINI_API_KEY</code>, <code>ACM_AI_GROQ_API_KEY</code>,
              <code> ACM_AI_OPENROUTER_API_KEY</code>, <code>ACM_AI_OPENAI_API_KEY</code>, pre Ollamu <code>ACM_AI_OLLAMA_URL</code>). Potom sa poskytovateľ dá vybrať tu.</p>
            <p className="mt-3 text-xs text-slate-500">AI odpovedá iba z údajov, ktoré smie vidieť používateľ, uvádza zdroje a nič v aplikácii nemení.
              Nepotvrdzuje statickú bezpečnosť ani zákonnú zhodu.</p>
          </Card>
        </div>
      </div>
    </>
  );
}
