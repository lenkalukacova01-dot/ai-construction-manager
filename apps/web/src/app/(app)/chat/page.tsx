import type { Metadata } from "next";
import Link from "next/link";
import { api } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import { formatDateTime } from "@/lib/i18n";
import type { Page, Project } from "@/lib/types";
import type { Colleague, ConversationItem } from "@/lib/types-chat";
import { Badge, Card, EmptyState, PageHeader } from "@/components/ui";
import { NewChatForms } from "@/components/chat-forms";

export const metadata: Metadata = { title: "Chat" };

export default async function ChatPage() {
  const { membership } = await getActiveMembership();
  const org = membership.organization_id;
  const [convs, colleagues, projects] = await Promise.all([
    api<ConversationItem[]>(`/organizations/${org}/chat/conversations`),
    api<Colleague[]>(`/organizations/${org}/chat/colleagues`),
    api<Page<Project>>(`/organizations/${org}/projects`, { query: { limit: "200" } }).catch(() => ({ items: [] as Project[] })),
  ]);
  return (
    <div className="flex flex-col gap-6">
      <PageHeader title="Chat" subtitle="Správy s kolegami z firmy – súkromne alebo v skupine k stavbe." />
      <div className="grid gap-6 lg:grid-cols-[1fr_360px]">
        <Card title="Konverzácie">
          {convs.length === 0 ? <EmptyState title="Zatiaľ žiadne konverzácie" text="Napíšte kolegovi alebo založte skupinu pre stavbu." /> : (
            <ul className="divide-y divide-slate-100">
              {convs.map((c) => (
                <li key={c.id}>
                  <Link href={`/chat/${c.id}`} className="flex items-center gap-3 py-3 hover:bg-slate-50">
                    <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-navy-800 text-sm font-bold text-white">
                      {c.title.slice(0, 2).toUpperCase()}
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="flex items-center gap-2">
                        <span className={c.unread ? "truncate font-semibold" : "truncate"}>{c.title}</span>
                        {c.kind === "group" && <Badge>{c.project_number ? `stavba ${c.project_number}` : `${c.member_count} členov`}</Badge>}
                        {c.muted && <span className="text-xs text-slate-400" title="Stlmené">🔕</span>}
                      </span>
                      <span className="block truncate text-sm text-slate-500">
                        {c.last_message ? `${c.last_sender_name ? c.last_sender_name + ": " : ""}${c.last_message}` : "Bez správ"}
                      </span>
                    </span>
                    <span className="flex flex-col items-end gap-1 text-xs text-slate-500">
                      {c.last_message_at && formatDateTime(c.last_message_at)}
                      {c.unread > 0 && <span className="rounded-full bg-accent-600 px-2 py-0.5 font-semibold text-on-accent">{c.unread}</span>}
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Card>
        <NewChatForms orgId={org} colleagues={colleagues} projects={projects.items.map((p) => ({ id: p.id, label: `${p.project_number} ${p.name}` }))} />
      </div>
    </div>
  );
}
