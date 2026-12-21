"use client";
import { useEffect, useState, useTransition } from "react";
import { removePushDevice, removePushSubscription, savePushSubscription, sendTestPush } from "@/app/(app)/push-actions";
import type { FormState } from "@/lib/api";
import { Button } from "./ui";
import { FormMessage } from "./form-message";

export type PushDevice = { id: string; device_label: string | null; created_at: string; last_success_at: string | null; failures: number };

function keyToBytes(base64url: string): Uint8Array<ArrayBuffer> {
  const pad = "=".repeat((4 - (base64url.length % 4)) % 4);
  const raw = atob((base64url + pad).replace(/-/g, "+").replace(/_/g, "/"));
  const out = new Uint8Array(new ArrayBuffer(raw.length));
  for (let i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
  return out;
}

function deviceLabel(): string {
  const ua = navigator.userAgent;
  const os = /iPhone|iPad/.test(ua) ? "iPhone/iPad" : /Android/.test(ua) ? "Android" : /Windows/.test(ua) ? "Windows" : /Mac/.test(ua) ? "Mac" : "Linux";
  const br = /Edg\//.test(ua) ? "Edge" : /Firefox\//.test(ua) ? "Firefox" : /Chrome\//.test(ua) ? "Chrome" : /Safari\//.test(ua) ? "Safari" : "prehliadač";
  return `${br} – ${os}`;
}

type Support = "checking" | "unsupported" | "ios-install" | "ok";

export function PushDeviceToggle({ publicKey, devices }: { publicKey: string | null; devices: PushDevice[] }) {
  const [support, setSupport] = useState<Support>("checking");
  const [endpoint, setEndpoint] = useState<string | null>(null);
  const [permission, setPermission] = useState<NotificationPermission>("default");
  const [state, setState] = useState<FormState | undefined>();
  const [pending, start] = useTransition();

  useEffect(() => {
    (async () => {
      if (!("serviceWorker" in navigator) || !("PushManager" in window) || !("Notification" in window)) {
        // iPhone/iPad: push funguje iba v aplikácii pridanej na plochu (Zdieľať → Pridať na plochu).
        const ios = /iPhone|iPad/.test(navigator.userAgent);
        setSupport(ios ? "ios-install" : "unsupported");
        return;
      }
      setPermission(Notification.permission);
      const reg = await navigator.serviceWorker.getRegistration("/");
      const sub = await reg?.pushManager.getSubscription();
      setEndpoint(sub?.endpoint ?? null);
      setSupport("ok");
    })().catch(() => setSupport("unsupported"));
  }, []);

  const enable = () => start(async () => {
    if (!publicKey) return;
    try {
      const perm = await Notification.requestPermission();
      setPermission(perm);
      if (perm !== "granted") {
        setState({ ok: false, message: "Prehliadač notifikácie nepovolil. Povoľte ich v nastaveniach stránky a skúste znova." });
        return;
      }
      const reg = await navigator.serviceWorker.register("/sw.js", { scope: "/" });
      await navigator.serviceWorker.ready;
      const sub = (await reg.pushManager.getSubscription())
        ?? (await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: keyToBytes(publicKey) }));
      const json = sub.toJSON();
      const res = await savePushSubscription({
        endpoint: sub.endpoint, keys: { p256dh: json.keys?.p256dh ?? "", auth: json.keys?.auth ?? "" }, device_label: deviceLabel(),
      });
      if (res.ok) setEndpoint(sub.endpoint);
      setState(res);
    } catch {
      setState({ ok: false, message: "Zapnutie sa nepodarilo. Skontrolujte, či prehliadač push notifikácie podporuje." });
    }
  });

  const disable = () => start(async () => {
    const reg = await navigator.serviceWorker.getRegistration("/");
    const sub = await reg?.pushManager.getSubscription();
    const ep = sub?.endpoint ?? endpoint;
    await sub?.unsubscribe().catch(() => undefined);
    setEndpoint(null);
    setState(ep ? await removePushSubscription(ep) : { ok: true, message: "Push notifikácie sú na tomto zariadení vypnuté." });
  });

  if (!publicKey) {
    return <p className="text-sm text-slate-500">Push notifikácie zatiaľ nie sú na serveri nastavené. Správca ich zapne nastavením kľúčov VAPID.</p>;
  }
  return (
    <div className="flex flex-col gap-3 text-sm">
      <FormMessage state={state} />
      {support === "checking" && <p className="text-slate-500">Zisťujem podporu prehliadača…</p>}
      {support === "unsupported" && <p className="text-slate-500">Tento prehliadač push notifikácie nepodporuje.</p>}
      {support === "ios-install" && (
        <p className="text-slate-500">Na iPhone a iPad otvorte aplikáciu v Safari, zvoľte Zdieľať → Pridať na plochu a zapnite notifikácie v aplikácii z plochy (iOS 16.4 a novší).</p>
      )}
      {support === "ok" && (
        <div className="flex flex-wrap items-center gap-2">
          {endpoint ? (
            <>
              <span className="font-medium text-emerald-700">Na tomto zariadení zapnuté</span>
              <Button type="button" variant="secondary" disabled={pending} onClick={disable}>Vypnúť na tomto zariadení</Button>
              <Button type="button" variant="secondary" disabled={pending} onClick={() => start(async () => setState(await sendTestPush()))}>
                Poslať skúšobnú
              </Button>
            </>
          ) : (
            <Button type="button" disabled={pending || permission === "denied"} onClick={enable}>Zapnúť na tomto zariadení</Button>
          )}
          {permission === "denied" && <span className="text-red-700">Notifikácie sú v prehliadači zablokované pre túto stránku.</span>}
        </div>
      )}
      {devices.length > 0 && (
        <div>
          <p className="mb-1 font-medium text-slate-900">Moje zariadenia</p>
          <ul className="divide-y divide-slate-100 rounded border border-slate-200">
            {devices.map((d) => (
              <li key={d.id} className="flex items-center justify-between gap-2 px-3 py-2">
                <span>
                  {d.device_label ?? "Zariadenie"}
                  <span className="block text-xs text-slate-500">
                    pridané {new Date(d.created_at).toLocaleDateString("sk-SK")}
                    {d.last_success_at ? `, posledná notifikácia ${new Date(d.last_success_at).toLocaleString("sk-SK")}` : ""}
                  </span>
                </span>
                <Button type="button" variant="secondary" disabled={pending}
                  onClick={() => start(async () => setState(await removePushDevice(d.id)))}>Odobrať</Button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
