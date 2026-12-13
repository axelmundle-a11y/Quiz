/* Spieleabend: Offline-Speicher. Holt immer zuerst die neueste Version aus dem Netz, ohne Netz die gespeicherte. */
const C = 'spieleabend-v1';
self.addEventListener('install', e => { self.skipWaiting(); e.waitUntil(caches.open(C).then(c => c.addAll(['./', 'index.html', 'favicon.svg', 'favicon-32.png', 'apple-touch-icon.png', 'manifest.json'])).catch(() => {})); });
self.addEventListener('activate', e => e.waitUntil(self.clients.claim()));
self.addEventListener('fetch', e => {
  const u = new URL(e.request.url);
  if (e.request.method !== 'GET' || u.origin !== location.origin) return;
  const key = u.origin + u.pathname;
  e.respondWith(fetch(e.request).then(r => { if (r.ok) { const cp = r.clone(); caches.open(C).then(c => c.put(key, cp)); } return r; })
    .catch(() => caches.match(key).then(m => m || caches.match(u.origin + u.pathname.replace(/[^/]*$/, '') ) || caches.match('index.html'))));
});
