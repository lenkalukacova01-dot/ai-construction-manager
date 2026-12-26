import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import { formatDateTime } from "@/lib/i18n";
import type { ConversationDetail } from "@/lib/types-ai";
import { Card, PageHeader } from "@/components/ui";
import { ActionButton } from "@/components/action-button";
import { AskForm } from "@/components/ai-forms";
import { archiveConversation } from "../../ai-actions";

export const metadata: Metadata = { title: "AI konverzácia" };

const EXAMPLES: Record<string, string[]> = {
  assistant: ["Koľko nás zatiaľ stáli stavby?", "Ktoré faktúry čakajú na schválenie?", "Kto dnes chýba?"],
  project_manager: ["Aké sú najväčšie riziká stavby?", "Ktoré úlohy sú po termíne?"],
  cost_controller: ["Ktoré stavby prekračujú rozpočet?", "Aký bude konečný zisk pri súčasnom vývoji?"],
  financial_analyst: ["Ktoré faktúry sú po splatnosti?", "Aké máme pohľadávky a záväzky?"],
  schedule_planner: ["Čo máme realizovať budúci týždeň?", "Ktoré činnosti meškajú?"],
  material_manager: ["Ktorý materiál musíme objednať?", "Čo budú stavby potrebovať najbližší mesiac?"],
  fleet_manager: ["Ktoré vozidlá majú najvyššie náklady?", "Čo treba preveriť pri palive a kilometroch?"],
  procurement_assistant: ["Ktoré objednávky čakajú na schválenie?"],
  attendance_analyst: ["Koľko pracovníkov máme dnes na stavbách?"],
  quality_inspector: ["Ktoré nedostatky sú po termíne?", "Aké hlásenia BOZP sú otvorené?"],
};

export default async function ConversationPage({ params }: { params: Promise<{ conversationId: string }> }) {
  const { conversationId } = await params;
  if (!/^[0-9a-f-]{36}$/.test(conversationId)) notFound();
  let c: ConversationDetail;
  try {
    c = await api<ConversationDetail>(`/ai/conversations/${conversationId}`);
  } catch (e) {
    if (e instanceof ApiError && (e.status === 404 || e.status === 403)) notFound();
    throw e;
  }
  return (
    <>
      <PageHeader title={c.title} subtitle={`${c.agent_name}${c.project_number ? " · stavba " + c.project_number : " · všetky moje stavby"}`}
        actions={<ActionButton action={archiveConversation} fields={{ conversation_id: c.id }} variant="ghost" confirm="Odstrániť konverzáciu zo zoznamu?">Odstrániť</ActionButton>} />
      <p className="mb-4 text-sm"><Link className="text-accent-700 hover:underline" href="/ai">← AI asistent</Link></p>
      <div className="mx-auto flex max-w-3xl flex-col gap-4">
        {c.messages.length === 0 && (
          <Card><p className="text-sm text-slate-600">Opýtajte sa prirodzenou rečou. Odpoveď vychádza iba z údajov, ktoré smiete vidieť, a uvádza zdroje.
            AI nič v aplikácii nemení a nepotvrdzuje statickú bezpečnosť ani zákonnú zhodu.</p></Card>
        )}
        {c.messages.map((msg) => msg.role === "user" ? (
          <div key={msg.id} className="self-end rounded-2xl rounded-br-sm bg-accent-600 px-4 py-2 text-sm text-on-accent whitespace-pre-line">{msg.content}</div>
        ) : (
          <div key={msg.id} className="rounded-2xl rounded-bl-sm bg-surface px-4 py-3 text-sm shadow-sm ring-1 ring-slate-200">
            <div className="whitespace-pre-line text-slate-800">{msg.content}</div>
            <div className="mt-2 border-t border-slate-100 pt-2 text-xs text-slate-500">
              Zdroje: {msg.sources.map((s) => s.label).join(" · ") || "—"}
              <br />{msg.provider === "mock" ? "Skúšobný režim" : `${msg.provider} · ${msg.model}`} · {formatDateTime(msg.created_at)} · AI odpoveď overte pred rozhodnutím
            </div>
          </div>
        ))}
        <Card><AskForm conversationId={c.id} examples={c.messages.length === 0 ? EXAMPLES[c.agent] ?? [] : []} /></Card>
      </div>
    </>
  );
}
