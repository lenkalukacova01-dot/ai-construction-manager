/** Uloží stránku (bez údajov firmy) aj s jej skriptami, aby sa otvorila bez signálu. Podáva ju public/sw.js. */
export async function cachePage(path: string, cacheName: string): Promise<void> {
  if (!("serviceWorker" in navigator) || !("caches" in window)) return;
  await navigator.serviceWorker.register("/sw.js", { scope: "/" });
  const res = await fetch(path, { cache: "no-store" });
  if (!res.ok || res.redirected) return;
  const cache = await caches.open(cacheName);
  const html = await res.clone().text();
  const wanted = new Set([...html.matchAll(/\/_next\/static\/[^"'\\\s)<>]+/g)].map((m) => m[0]));
  for (const e of performance.getEntriesByType("resource")) { const u = new URL(e.name); if (u.origin === location.origin && u.pathname.startsWith("/_next/static/")) wanted.add(u.pathname + u.search); }
  await Promise.all([...wanted].map(async (u) => { if (!(await cache.match(u))) await cache.add(u).catch(() => undefined); }));
  await cache.put(path, res);
  for (const k of await cache.keys()) { const u = new URL(k.url); if (u.pathname !== path && !wanted.has(u.pathname + u.search)) await cache.delete(k); }
}
