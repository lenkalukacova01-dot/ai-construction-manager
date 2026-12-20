"use server";
import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { api, toFormState, type FormState } from "@/lib/api";
import type { ConversationDetail } from "@/lib/types-ai";

const UUID = /^[0-9a-f-]{36}$/;
function id(fd: FormData, key: string): string {
  const v = String(fd.get(key) ?? "");
  if (!UUID.test(v)) throw new Error("Neplatný identifikátor.");
  return v;
}

export async function saveAiSettings(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const model = String(fd.get("model") ?? "").trim();
  try {
    await api(`/organizations/${id(fd, "org_id")}/ai/settings`, {
      method: "PUT",
      body: {
        provider: String(fd.get("provider") ?? "mock"), model: model || null, enabled: fd.get("enabled") === "on",
        allow_external: fd.get("allow_external") === "on", monthly_limit: Number(fd.get("monthly_limit")),
        user_hourly_limit: Number(fd.get("user_hourly_limit")), version: Number(fd.get("version")) || null,
      },
    });
  } catch (e) {
    return toFormState(e);
  }
  revalidatePath("/", "layout");
  return { ok: true, message: "Nastavenie AI bolo uložené. Platí hneď pre všetkých používateľov firmy." };
}

export async function testAiProvider(_: FormState | undefined, fd: FormData): Promise<FormState> {
  try {
    const r = await api<{ ok: boolean; message: string }>(`/organizations/${id(fd, "org_id")}/ai/settings/test`, { method: "POST" });
    revalidatePath("/settings/ai");
    return { ok: true, message: r.message };
  } catch (e) {
    return toFormState(e);
  }
}

export async function startConversation(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const project = String(fd.get("project_id") ?? "");
  let conv: ConversationDetail;
  try {
    conv = await api<ConversationDetail>(`/organizations/${id(fd, "org_id")}/ai/conversations`, {
      method: "POST", body: { agent: String(fd.get("agent") ?? "assistant"), project_id: UUID.test(project) ? project : null },
    });
  } catch (e) {
    return toFormState(e);
  }
  redirect(`/ai/${conv.id}`);
}

export async function askQuestion(_: FormState | undefined, fd: FormData): Promise<FormState> {
  const question = String(fd.get("question") ?? "").trim();
  if (question.length < 2) return { ok: false, message: "Napíšte otázku." };
  try {
    await api(`/ai/conversations/${id(fd, "conversation_id")}/messages`, { method: "POST", body: { question } });
  } catch (e) {
    return toFormState(e);
  }
  revalidatePath(`/ai/${id(fd, "conversation_id")}`);
  return { ok: true };
}

export async function archiveConversation(_: FormState | undefined, fd: FormData): Promise<FormState> {
  try {
    await api(`/ai/conversations/${id(fd, "conversation_id")}`, { method: "DELETE" });
  } catch (e) {
    return toFormState(e);
  }
  redirect("/ai");
}
