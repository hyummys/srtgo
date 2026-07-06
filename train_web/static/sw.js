// App-shell files use network-first (fresh code wins, cache is just the
// offline fallback); icons/manifest use cache-first (rarely change, and a
// stale icon is harmless). /api/* and /ws/* are always network-only (live
// data, must never be served stale).
const CACHE_NAME = "train-static-v2";
const PRECACHE = [
  "/",
  "/index.html",
  "/style.css",
  "/app.js",
  "/manifest.json",
  "/icons/icon-192.png",
  "/icons/icon-512.png",
];
// App shell: always try the network first so an installed PWA picks up new
// app.js/style.css immediately; only fall back to the cache when offline.
const APP_SHELL_PATHS = new Set(["/", "/index.html", "/app.js", "/style.css"]);

self.addEventListener("install", (event) => {
  event.waitUntil(
    caches.open(CACHE_NAME)
      .then((cache) => cache.addAll(PRECACHE))
      .then(() => self.skipWaiting())
  );
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    ).then(() => self.clients.claim())
  );
});

self.addEventListener("fetch", (event) => {
  const { request } = event;
  const url = new URL(request.url);

  // Network-only: API calls and WebSocket upgrade requests must never be cached.
  if (url.pathname.startsWith("/api/") || url.pathname.startsWith("/ws/")) {
    event.respondWith(fetch(request));
    return;
  }

  // Only handle same-origin GET requests for the static cache.
  if (request.method !== "GET" || url.origin !== self.location.origin) {
    return;
  }

  if (APP_SHELL_PATHS.has(url.pathname)) {
    // Network-first, bypassing the browser HTTP cache ({cache:"reload"}) so a
    // stale max-age response can never shadow a fresh deploy; fall back to the
    // SW cache only when offline.
    event.respondWith(
      fetch(request, { cache: "reload" }).then((response) => {
        if (response.ok) {
          const copy = response.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(request, copy));
        }
        return response;
      }).catch(() => caches.match(request))
    );
    return;
  }

  // Cache-first for everything else (icons, manifest): rarely change, so
  // serving stale is harmless and saves a network round-trip.
  event.respondWith(
    caches.match(request).then((cached) => {
      if (cached) return cached;
      return fetch(request).then((response) => {
        if (response.ok) {
          const copy = response.clone();
          caches.open(CACHE_NAME).then((cache) => cache.put(request, copy));
        }
        return response;
      }).catch(() => cached);
    })
  );
});
