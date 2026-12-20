export type Colleague = { user_id: string; full_name: string };

export type ConversationItem = {
  id: string; kind: "direct" | "group"; title: string; project_id: string | null; project_number: string | null; member_count: number;
  last_message_at: string | null; last_message: string | null; last_sender_name: string | null; unread: number; muted: boolean;
};

export type ChatMember = { user_id: string; name: string; role: "admin" | "member"; last_read_at: string };
export type ConversationDetail = ConversationItem & { members: ChatMember[]; is_admin: boolean };

export type ChatMessage = {
  id: string; conversation_id: string; sender_id: string | null; sender_name: string | null; kind: "text" | "system"; body: string | null;
  markup: { version_id: string; page: number | null; project_id: string | null; document_id: string | null; title: string | null;
    version_no: number | null; accessible: boolean } | null;
  attachment_name: string | null; attachment_mime: string | null; attachment_size: number | null; attachment_url: string | null;
  pending: boolean; edited_at: string | null; deleted_at: string | null; created_at: string; mine: boolean;
};
