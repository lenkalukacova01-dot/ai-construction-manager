"use client";
import { usePathname, useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { cacheForOffline, loadQueue, QUEUE_EVENT, refreshSnapshot, syncDiary } from "@/lib/diary-store";
import { Alert } from "./ui";

/** Pripraví telefón na zápis bez signálu, na pozadí odošle čakajúce zápisy a povie, že ešte nejaké čakajú. */
export function DiarySync({ owner }: { owner: string }) {
  const router = useRouter();
  const path = usePathname();
  const [count, setCount] = useState({ waiting: 0, problem: 0 });
  const [offline, setOffline] = useState(false);
  const [sent, setSent] = useState<{ path: string; n: number } | null>(null);

  const read = useCallback(async () => {
    const mine = (await loadQueue()).filter((i) => i.key === owner);
    setCount({ waiting: mine.filter((i) => i.status === "waiting").length, problem: mine.filter((i) => i.status !== "waiting").length });
    return mine.some((i) => i.status === "waiting");
  }, [owner]);
  const sync = useCallback(async () => {
    setOffline(!navigator.onLine);
    if (!(await read()) || !navigator.onLine) return;
    const r = await syncDiary(owner);
    if (r.sent.length) { setSent({ path: location.pathname, n: r.sent.length }); router.refresh(); }
  }, [owner, read, router]);

  useEffect(() => {
    if (!("indexedDB" in window)) return;
    const run = () => { sync().catch(() => undefined); };
    const changed = () => { read().catch(() => undefined); };
    // Stránka zápisu a zoznam stavieb sa uložia do telefónu raz za otvorenie aplikácie, až keď je prehliadač voľný.
    const prepare = () => {
      const flag = `acm-diary-ready:${owner}`;
      if (!navigator.onLine || sessionStorage.getItem(flag)) return;
      refreshSnapshot().then(async (r) => { if (r.state === "ready") { await cacheForOffline(); sessionStorage.setItem(flag, "1"); } }).catch(() => undefined);
    };
    run();
    const t = window.setTimeout(prepare, 4000);
    const every = window.setInterval(run, 60_000);
    const off = () => setOffline(true);
    window.addEventListener(QUEUE_EVENT, changed);
    window.addEventListener("online", run);
    window.addEventListener("focus", run);
    window.addEventListener("offline", off);
    return () => { clearTimeout(t); clearInterval(every); window.removeEventListener(QUEUE_EVENT, changed); window.removeEventListener("online", run); window.removeEventListener("focus", run); window.removeEventListener("offline", off); };
  }, [owner, read, sync]);

  // Obyčajný odkaz: bez signálu ho otvorí service worker z telefónu.
  const link = (text: string) => <a href="/diary" className="font-semibold underline">{text}</a>;
  const message = count.problem > 0 ? <Alert tone="warn">Zápis do denníka potrebuje vašu kontrolu ({count.problem}). {link("Skontrolovať")}</Alert>
    : count.waiting > 0 ? <Alert tone="info">V telefóne čakajú zápisy do denníka: {count.waiting}. Odošlú sa po pripojení. {link("Zobraziť")}</Alert>
    : offline ? <Alert tone="info">Ste bez signálu. Do denníka môžete zapisovať aj teraz. {link("Otvoriť zápis")}</Alert>
    : sent && sent.path === path ? <Alert tone="ok">Zápis z telefónu je v denníku{sent.n > 1 ? ` (${sent.n})` : ""}.</Alert> : null;
  return <div aria-live="polite" className="mb-4 empty:hidden print:hidden">{message}</div>;
}
