"use server";
import { revalidatePath } from "next/cache";
import { api, toFormState, type FormState } from "@/lib/api";

type Sub = { endpoint: string; keys: { p256dh: string; auth: string }; device_label?: string | null };

// Odber vytvorí prehliadač; server ho overí (iba známe push služby) a uloží k prihlásenému používateľovi.
export async function savePushSubscription(sub: Sub): Promise<FormState> {
  try {
    await api("/me/push-subscriptions", {
      method: "POST",
      body: { endpoint: sub.endpoint, keys: { p256dh: sub.keys.p256dh, auth: sub.keys.auth }, device_label: sub.device_label ?? null },
    });
  } catch (err) {
    return toFormState(err);
  }
  revalidatePath("/settings/notifications");
  return { ok: true, message: "Push notifikácie sú na tomto zariadení zapnuté." };
}

export async function removePushSubscription(endpoint: string): Promise<FormState> {
  try {
    await api("/me/push-subscriptions/remove", { method: "POST", body: { endpoint } });
  } catch (err) {
    return toFormState(err);
  }
  revalidatePath("/settings/notifications");
  return { ok: true, message: "Push notifikácie sú na tomto zariadení vypnuté." };
}

export async function removePushDevice(id: string): Promise<FormState> {
  if (!/^[0-9a-f-]{36}$/.test(id)) return { ok: false, message: "Neplatný identifikátor." };
  try {
    await api(`/me/push-subscriptions/${id}`, { method: "DELETE" });
  } catch (err) {
    return toFormState(err);
  }
  revalidatePath("/settings/notifications");
  return { ok: true, message: "Zariadenie bolo odobraté." };
}

export async function sendTestPush(): Promise<FormState> {
  try {
    const r = await api<{ devices: number }>("/me/push-subscriptions/test", { method: "POST" });
    revalidatePath("/settings/notifications");
    return { ok: true, message: `Skúšobná notifikácia odoslaná na ${r.devices} ${r.devices === 1 ? "zariadenie" : "zariadenia"}.` };
  } catch (err) {
    return toFormState(err);
  }
}
