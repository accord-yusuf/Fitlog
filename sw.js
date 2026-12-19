// Fitlog service worker: uygulamayı çevrimdışı açar.
// Uygulama dosyalarını önbelleğe alır; yazı tiplerini ve 3D dosyalarını (vendor/three, models) ilk kullanımda saklar.
const VERSION = 'fitlog-v4';
const SHELL = [
  './',
  './index.html',
  './manifest.webmanifest',
  './vendor/body-muscles.js',
  './vendor/exercises.js',
  './icons/icon-192.png',
  './icons/icon-512.png',
  './icons/apple-touch-icon.png',
];

self.addEventListener('install', (event) => {
  event.waitUntil(
    // cache: 'reload' tarayıcının HTTP önbelleğini atlar, böylece yeni sürüm eski dosyalarla karışmaz.
    caches.open(VERSION).then((cache) => cache.addAll(SHELL.map((u) => new Request(u, { cache: 'reload' })))).then(() => self.skipWaiting())
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== VERSION).map((k) => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', (event) => {
  const req = event.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  const isFont = url.hostname === 'fonts.googleapis.com' || url.hostname === 'fonts.gstatic.com';
  if (url.origin !== self.location.origin && !isFont) return;

  // Önce önbellek, arkada güncelle (stale-while-revalidate).
  event.respondWith(
    caches.open(VERSION).then(async (cache) => {
      const cached = await cache.match(req, { ignoreSearch: true });
      const network = fetch(req)
        .then((res) => {
          if (res && (res.ok || res.type === 'opaque')) cache.put(req, res.clone());
          return res;
        })
        .catch(() => null);
      if (cached) {
        event.waitUntil(network);
        return cached;
      }
      const res = await network;
      if (res) return res;
      if (req.mode === 'navigate') return (await cache.match('./index.html')) || Response.error();
      return Response.error();
    })
  );
});

// Bildirim altyapısı bir sonraki adımda eklenecek (push ve bildirime tıklama).
