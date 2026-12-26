import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { api, ApiError } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import type { ChatMessage, Colleague, ConversationDetail } from "@/lib/types-chat";
import { ChatWindow } from "@/components/chat-window";

export const metadata: Metadata = { title: "Chat" };

export default async function ConversationPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!/^[0-9a-f-]{36}$/.test(id)) notFound();
  const { me, membership } = await getActiveMembership();
  let detail: ConversationDetail;
  try {
    detail = await api<ConversationDetail>(`/chat/conversations/${id}`);
  } catch (e) {
    if (e instanceof ApiError && e.status === 404) notFound();
    throw e;
  }
  const [messages, colleagues] = await Promise.all([
    api<ChatMessage[]>(`/chat/conversations/${id}/messages`, { query: { limit: "50" } }),
    detail.kind === "group" && detail.is_admin ? api<Colleague[]>(`/organizations/${membership.organization_id}/chat/colleagues`) : Promise.resolve([]),
  ]);
  const inGroup = new Set(detail.members.map((m) => m.user_id));
  return (
    <div className="flex flex-col gap-3">
      <Link href="/chat" className="text-sm text-accent-700 underline">← Všetky konverzácie</Link>
      <ChatWindow meId={me.id} initialDetail={detail} initialMessages={messages}
        candidates={colleagues.filter((c) => !inGroup.has(c.user_id))} />
    </div>
  );
}
