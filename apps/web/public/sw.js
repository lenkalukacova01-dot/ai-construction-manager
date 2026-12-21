/* Service worker pre push notifikácie (Web Push). Nič neukladá do vyrovnávacej pamäte – iba zobrazí upozornenie. */
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));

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
      icon: "/icons/icon.svg",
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
