/* Service Worker: macht die App offline-fähig.
   - App-Dateien: zuerst Netz (damit Updates sofort ankommen), sonst Cache
   - Pyodide/numpy/scipy vom CDN: versionierte URLs -> Cache zuerst */
const APP = 'gg-app-2.0.1';
const CDN = 'gg-pyodide-0.26.4';
const SHELL = ['./', 'index.html', 'app.js', 'worker.js', 'bruecke.py', 'Geometrie_Glaetten.py', '../desktop/Geometrie_Glaetten.py',
  'manifest.webmanifest', 'beispiel.dxf', 'icons/icon-180.png', 'icons/icon-192.png', 'icons/favicon.png'];

self.addEventListener('install', (e) => {
  // einzeln cachen: fehlt eine Datei (je nach Veröffentlichung), bricht nicht alles ab
  e.waitUntil(caches.open(APP).then(c => Promise.all(SHELL.map(u => c.add(u).catch(() => {})))).then(() => self.skipWaiting()));
});
self.addEventListener('activate', (e) => {
  e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== APP && k !== CDN).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener('fetch', (e) => {
  const url = new URL(e.request.url);
  if (e.request.method !== 'GET') return;
  if (url.hostname === 'cdn.jsdelivr.net' && url.pathname.startsWith('/pyodide/')) {
    e.respondWith(caches.open(CDN).then(async c => {
      const hit = await c.match(e.request, { ignoreSearch: true });
      if (hit) return hit;
      const r = await fetch(e.request);
      if (r.ok) await c.put(e.request, r.clone());
      return r;
    }));
    return;
  }
  if (url.origin === location.origin) {
    e.respondWith(fetch(e.request).then(r => {
      if (r.ok) { const kopie = r.clone(); caches.open(APP).then(c => c.put(e.request, kopie)); }
      return r;
    }).catch(() => caches.match(e.request, { ignoreSearch: true })));
  }
});
