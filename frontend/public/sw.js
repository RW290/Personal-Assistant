// Caches only the app's own files under /app/, never /api, so my data is never stored on the phone.
const CACHE = "assistant-app-v2";

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));

self.addEventListener("fetch", (event) => {
  const url = new URL(event.request.url);
  const isAppFile =
    event.request.method === "GET" && url.origin === self.location.origin && url.pathname.startsWith("/app/");
  if (!isAppFile) return; // let the browser handle it normally, with no caching

  // Network first, so updates show up right away; the cached copy is only for when offline.
  event.respondWith(
    fetch(event.request)
      .then((response) => {
        if (response.ok) {
          const copy = response.clone();
          caches.open(CACHE).then((cache) => cache.put(event.request, copy));
        }
        return response;
      })
      .catch(() => caches.match(event.request))
  );
});

// An answer from the Action button, sent by the server. Only this phone can read it.
self.addEventListener("push", (event) => {
  const message = event.data ? event.data.json() : {};
  event.waitUntil(
    self.registration.showNotification(message.title || "Assistant", {
      body: message.body || "",
      icon: "/app/icon-192.png",
      badge: "/app/icon-192.png",
      data: { url: message.url || "/app/?screen=ask" },
    })
  );
});

// A tap opens the web app on the screen the answer needs, reusing the open window if there is one.
self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = new URL(event.notification.data?.url || "/app/", self.location.origin);
  if (url.origin !== self.location.origin) return;
  event.waitUntil(
    self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((windows) => {
      const open = windows.find((client) => new URL(client.url).pathname.startsWith("/app"));
      if (open) return open.focus().then((client) => client.navigate(url.href));
      return self.clients.openWindow(url.href);
    })
  );
});
