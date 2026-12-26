// SPDX-License-Identifier: Apache-2.0
// Keeps the app's own files on the device, so that it opens when the computer cannot be reached. Places, photos and anything else under /api are never kept here.
"use strict";
const KEPT = "franklin-environments-3";
const FILES = ["/", "/app.css", "/app.js", "/capture.js", "/record.js", "/house.js", "/house-plan.js", "/house-sim.js", "/house-things.js", "/manifest.webmanifest", "/icon-192.png"];

self.addEventListener("install", (event) => { event.waitUntil(caches.open(KEPT).then((kept) => kept.addAll(FILES)).then(() => self.skipWaiting())); });
self.addEventListener("activate", (event) => { event.waitUntil(caches.keys().then((names) => Promise.all(names.filter((name) => name !== KEPT).map((name) => caches.delete(name)))).then(() => self.clients.claim())); });
self.addEventListener("fetch", (event) => {
  const { request } = event, url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== location.origin || url.pathname.startsWith("/api/")) return;
  event.respondWith((async () => {
    const kept = await caches.open(KEPT), key = url.pathname, large = key === "/house.pack", had = await kept.match(key);
    // The furniture is large and rarely changes. Everything else is asked for first, so that an update shows at once.
    if (large && had) return had;
    try {
      const fresh = await fetch(request, had ? { signal: AbortSignal.timeout(4000) } : {});
      if (fresh.ok) event.waitUntil(kept.put(key, fresh.clone()).catch(() => {}));
      return fresh;
    } catch (error) { if (had) return had; throw error; }
  })());
});
