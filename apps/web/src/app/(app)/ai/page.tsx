import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { api } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import { can } from "@/lib/permissions";
import { formatDateTime } from "@/lib/i18n";
import type { Page, Project } from "@/lib/types";
import type { AgentInfo, AiSettings, Conversation } from "@/lib/types-ai";
import { Alert, Card, EmptyState, PageHeader } from "@/components/ui";
import { NewConversationForm } from "@/components/ai-forms";

export const metadata: Metadata = { title: "AI asistent" };

export default async function AiPage() {
  const { membership: m } = await getActiveMembership();
  if (!can(m, "ai.use")) notFound();
  const org = m.organization_id;
  const [agents, convs, settings, projects] = await Promise.all([
    api<AgentInfo[]>(`/organizations/${org}/ai/agents`),
    api<Conversation[]>(`/organizations/${org}/ai/conversations`),
    api<AiSettings>(`/organizations/${org}/ai/settings`),
    api<Page<Project>>(`/organizations/${org}/projects`, { query: { limit: "200" } }),
  ]);
  const options = projects.items.filter((p) => p.status !== "archived").map((p) => ({ id: p.id, label: `${p.project_number} ${p.name}` }));
  return (
    <>
      <PageHeader title="AI asistent" subtitle={`Poskytovateľ: ${settings.provider_label}${settings.effective_model ? " · " + settings.effective_model : ""}`}
        actions={can(m, "ai.settings.manage") ? <Link className="text-sm font-semibold text-accent-700 hover:underline" href="/settings/ai">Nastavenie AI</Link> : undefined} />
      {!settings.enabled && <div className="mb-4"><Alert tone="warn">AI je vo firme vypnutá. Zapnúť ju môže správca v Nastavenie AI.</Alert></div>}
      {settings.provider === "mock" && <div className="mb-4"><Alert tone="info">Beží skúšobný režim: odpovede zostaví aplikácia priamo z údajov, bez jazykového modelu.
        Správca môže kedykoľvek zapnúť skutočného poskytovateľa.</Alert></div>}
      <div className="grid gap-6 xl:grid-cols-3">
        <div className="grid gap-4 sm:grid-cols-2 xl:col-span-2">
          {agents.map((a) => (
            <Card key={a.code} title={a.name}>
              <p className="text-sm text-slate-600">{a.description}</p>
              <p className="mt-1 text-xs text-slate-500">Údaje: {a.tools.join(", ")}</p>
              <NewConversationForm orgId={org} agent={a.code} projects={options} />
            </Card>
          ))}
          {agents.length === 0 && <Card><EmptyState title="Žiadny agent" text="K údajom, s ktorými agenti pracujú, zatiaľ nemáte prístup." /></Card>}
        </div>
        <Card title="Moje konverzácie">
          {convs.length === 0 ? <p className="text-sm text-slate-500">Zatiaľ žiadne. Konverzácie vidíte iba vy.</p> : (
            <ul className="divide-y divide-slate-100">
              {convs.map((c) => (
                <li key={c.id} className="py-2">
                  <Link href={`/ai/${c.id}`} className="text-sm font-medium text-accent-700 hover:underline">{c.title}</Link>
                  <div className="text-xs text-slate-500">{[c.agent_name, c.project_number, formatDateTime(c.updated_at)].filter(Boolean).join(" · ")}</div>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
    </>
  );
}
