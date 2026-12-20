"use server";
import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { api } from "@/lib/api";
import { getActiveMembership } from "@/lib/session";
import { safeNext } from "@/lib/safe-redirect";

/** Akcie centra upozornení. Používateľ mení iba svoje upozornenia (overí API a RLS). */
const UUID = /^[0-9a-f-]{36}$/;

async function org() {
  return (await getActiveMembership()).membership.organization_id;
}

/** Otvorí upozornenie: označí ho ako prečítané a prejde na súvisiaci záznam. */
export async function openNotification(fd: FormData) {
  const id = String(fd.get("id") ?? "");
  const link = String(fd.get("link") ?? "");
  if (UUID.test(id)) await api(`/organizations/${await org()}/inbox/read`, { method: "POST", body: { ids: [id] } }).catch(() => null);
  revalidatePath("/", "layout");
  redirect(safeNext(link, "/notifications"));
}

export async function markAllRead() {
  await api(`/organizations/${await org()}/inbox/read`, { method: "POST", body: { all: true } });
  revalidatePath("/", "layout");
}

export async function markUnread(fd: FormData) {
  const id = String(fd.get("id") ?? "");
  if (!UUID.test(id)) return;
  await api(`/organizations/${await org()}/inbox/read`, { method: "POST", body: { ids: [id], unread: true } });
  revalidatePath("/", "layout");
}

export async function deleteNotification(fd: FormData) {
  const id = String(fd.get("id") ?? "");
  if (!UUID.test(id)) return;
  await api(`/inbox/${id}`, { method: "DELETE" });
  revalidatePath("/", "layout");
}
