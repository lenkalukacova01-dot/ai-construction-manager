"use server";
import { redirect } from "next/navigation";
import { api, ApiError, toFormState, type FormState } from "@/lib/api";
import type { ChatMessage, ConversationDetail, ConversationItem } from "@/lib/types-chat";

/** Akcie chatu. Členstvo, firmu a oprávnenia vždy overí API a databáza. */
type Result<T> = { ok: true; data: T } | { ok: false; message: string };
const UUID = /^[0-9a-f-]{36}$/;

function check(...ids: (string | null | undefined)[]) {
  for (const i of ids) if (i && !UUID.test(i)) throw new ApiError(400, "Neplatný identifikátor.");
}

async function run<T>(f: () => Promise<T>): Promise<Result<T>> {
  try {
    return { ok: true, data: await f() };
  } catch (e) {
    if (e instanceof ApiError) return { ok: false, message: e.fieldErrors[0]?.message ?? e.message };
    return { ok: false, message: "Akciu sa nepodarilo vykonať." };
  }
}

export async function startDirect(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const org = String(fd.get("org_id") ?? "");
  const user = String(fd.get("user_id") ?? "");
  let conv: ConversationDetail;
  try {
    check(org, user);
    if (!user) return { ok: false, message: "Vyberte kolegu." };
    conv = await api<ConversationDetail>(`/organizations/${org}/chat/direct`, { method: "POST", body: { user_id: user } });
  } catch (e) {
    return toFormState(e);
  }
  redirect(`/chat/${conv.id}`);
}

export async function createGroup(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const org = String(fd.get("org_id") ?? "");
  const project = String(fd.get("project_id") ?? "");
  const users = fd.getAll("user_ids").map(String);
  let conv: ConversationDetail;
  try {
    check(org, project, ...users);
    conv = await api<ConversationDetail>(`/organizations/${org}/chat/groups`, {
      method: "POST", body: { title: String(fd.get("title") ?? "").trim(), user_ids: users, project_id: project || null },
    });
  } catch (e) {
    return toFormState(e);
  }
  redirect(`/chat/${conv.id}`);
}

export async function poll(convId: string, after: string | null) {
  return run(async () => {
    check(convId);
    const [messages, detail] = await Promise.all([
      api<ChatMessage[]>(`/chat/conversations/${convId}/messages`, { query: after ? { after, limit: "200" } : { limit: "50" } }),
      api<ConversationDetail>(`/chat/conversations/${convId}`),
    ]);
    return { messages, detail };
  });
}

export async function olderMessages(convId: string, before: string) {
  return run(() => { check(convId); return api<ChatMessage[]>(`/chat/conversations/${convId}/messages`, { query: { before, limit: "50" } }); });
}

export async function markRead(convId: string) {
  return run(async () => { check(convId); await api(`/chat/conversations/${convId}/read`, { method: "POST" }); return true; });
}

export async function sendMessage(convId: string, body: { body?: string | null; markup_version_id?: string | null; markup_page?: number | null }) {
  return run(() => { check(convId, body.markup_version_id); return api<ChatMessage>(`/chat/conversations/${convId}/messages`, { method: "POST", body }); });
}

export async function startAttachment(convId: string, body: { file_name: string; mime_type: string; size_bytes: number; body: string | null }) {
  return run(() => {
    check(convId);
    return api<{ message_id: string; upload_url: string; method: string; headers: Record<string, string> }>(
      `/chat/conversations/${convId}/attachments`, { method: "POST", body });
  });
}

export async function completeAttachment(msgId: string) {
  return run(() => { check(msgId); return api<ChatMessage>(`/chat/messages/${msgId}/attachment/complete`, { method: "POST" }); });
}

export async function editMessage(msgId: string, body: string) {
  return run(() => { check(msgId); return api<ChatMessage>(`/chat/messages/${msgId}`, { method: "PATCH", body: { body } }); });
}

export async function deleteMessage(msgId: string) {
  return run(() => { check(msgId); return api<ChatMessage>(`/chat/messages/${msgId}`, { method: "DELETE" }); });
}

export async function addMembers(convId: string, userIds: string[]) {
  return run(() => { check(convId, ...userIds); return api<ConversationDetail>(`/chat/conversations/${convId}/members`, { method: "POST", body: { user_ids: userIds } }); });
}

export async function setMuted(convId: string, muted: boolean) {
  return run(async () => { check(convId); await api(`/chat/conversations/${convId}/mute`, { method: "POST", body: { muted } }); return muted; });
}

export async function leaveConversation(convId: string) {
  const r = await run(async () => { check(convId); await api(`/chat/conversations/${convId}/leave`, { method: "POST" }); return true; });
  if (!r.ok) return r;
  redirect("/chat");
}

export async function listConversations(orgId: string) {
  return run(() => { check(orgId); return api<ConversationItem[]>(`/organizations/${orgId}/chat/conversations`); });
}
