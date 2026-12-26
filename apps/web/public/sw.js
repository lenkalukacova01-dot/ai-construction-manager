/* Service worker: push notifikácie a otvorenie skenovania, zápisu do denníka a dochádzkového panela bez signálu.
   Z vyrovnávacej pamäte podáva iba tieto stránky (neobsahujú údaje firmy) a ich skripty; napĺňajú ju samy stránky. */
const PAGES = { "/scan": "acm-scan-v1", "/diary": "acm-diary-v1", "/panel": "acm-panel-v1" };
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));

const OFFLINE_HTML = `<!doctype html><html lang="sk"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Bez pripojenia</title>
<body style="font-family:system-ui,sans-serif;padding:2rem;color:#14181f;background:#faf8f5"><h1>Bez pripojenia</h1><p>Táto časť aplikácie potrebuje internet. Zápis do denníka a skladové skenovanie fungujú aj bez neho.</p>
<p><a href="/diary" style="display:inline-block;padding:.8rem 1.2rem;background:#f95704;color:#14181f;font-weight:600;border-radius:.6rem;text-decoration:none">Zápis do denníka</a></p>
<p><a href="/scan" style="display:inline-block;padding:.8rem 1.2rem;background:#f95704;color:#14181f;font-weight:600;border-radius:.6rem;text-decoration:none">Skenovať QR</a></p></body></html>`;

async function openCached(request, path) {
  const cached = async () => (await caches.open(PAGES[path])).match(path);
  try {
    // Pri veľmi slabom signáli sa nečaká donekonečna.
    return await Promise.race([
      fetch(request),
      new Promise((_, reject) => setTimeout(() => cached().then((c) => c && reject(new Error("slow"))), 5000)),
    ]);
  } catch {
    return (await cached()) || new Response(OFFLINE_HTML, { headers: { "Content-Type": "text/html; charset=utf-8" } });
  }
}
self.addEventListener("fetch", (event) => {
  const { request } = event;
  const url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== self.location.origin) return;
  if (request.mode === "navigate") {
    if (PAGES[url.pathname]) event.respondWith(openCached(request, url.pathname));
    else event.respondWith(fetch(request).catch(() => new Response(OFFLINE_HTML, { status: 503, headers: { "Content-Type": "text/html; charset=utf-8" } })));
  } else if (url.pathname.startsWith("/_next/static/")) {
    event.respondWith(caches.match(request).then((hit) => hit || fetch(request)));
  }
});

self.addEventListener("push", (event) => {
  let data = {};
  try {
    data = event.data ? event.data.json() : {};
  } catch {
    data = { title: "Nové upozornenie" };
  }
  const url = typeof data.url === "string" && data.url.startsWith("/") && !data.url.startsWith("//") ? data.url : "/notifications";
  event.waitUntil(
    self.registration.showNotification(String(data.title || "AI Construction Manager").slice(0, 120), {
      body: String(data.body || "").slice(0, 180),
      tag: String(data.tag || "acm"),
      icon: "/icons/icon-192.png",
      data: { url },
    }),
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const target = new URL(event.notification.data?.url || "/notifications", self.location.origin).href;
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((list) => {
      for (const c of list) {
        if (c.url.startsWith(self.location.origin) && "focus" in c) {
          c.navigate(target);
          return c.focus();
        }
      }
      return self.clients.openWindow(target);
    }),
  );
});

// Prehliadač vymenil odber (napr. po vypršaní) – nový sa uloží pri ďalšom otvorení nastavení; starý server zmaže po 410.
self.addEventListener("pushsubscriptionchange", () => {});
