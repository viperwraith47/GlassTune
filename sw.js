/* GlassTune service worker — offline app shell + metadata caching.
   NOTE: This caches the app UI and your saved track/playlist *metadata* only.
   It does NOT (and cannot) download YouTube audio/video — the iframe player
   gives no access to the stream, and caching it would violate YouTube's ToS. */
const CACHE = 'glasstune-v1';
const SHELL = ['./', './index.html', './sw.js'];

self.addEventListener('install', e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener('activate', e => {
  e.waitUntil(
    caches.keys().then(keys => Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k))))
      .then(() => self.clients.claim())
  );
});

self.addEventListener('fetch', e => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);

  // Never cache the YouTube player, its API, or the app's own API calls.
  if (/youtube\.com|ytimg\.com|googleapis\.com|googlevideo\.com/.test(url.host) ||
      url.pathname.startsWith('/api/')) {
    return; // let the network handle it
  }

  // App navigations: network first, fall back to cached shell when offline.
  if (req.mode === 'navigate') {
    e.respondWith(fetch(req).catch(() => caches.match('./index.html')));
    return;
  }

  // Same-origin static assets: cache-first, then update in the background.
  if (url.origin === self.location.origin) {
    e.respondWith(
      caches.match(req).then(hit => {
        const net = fetch(req).then(res => {
          if (res && res.ok) { const copy = res.clone(); caches.open(CACHE).then(c => c.put(req, copy)); }
          return res;
        }).catch(() => hit);
        return hit || net;
      })
    );
  }
});
