const CACHE = 'ck-static-v2';
const ASSETS = ['/static/app.css', '/static/icon-192.png', '/static/badge-96.png'];
self.addEventListener('install', e => {
  self.skipWaiting();
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(ASSETS)).catch(() => {}));
});
self.addEventListener('activate', e => e.waitUntil((async () => {
  for (const k of await caches.keys()) if (k !== CACHE) await caches.delete(k);
  await self.clients.claim();
})()));
self.addEventListener('fetch', e => {
  const u = new URL(e.request.url);
  if (e.request.method !== 'GET' || u.origin !== location.origin || !u.pathname.startsWith('/static/')) return;
  e.respondWith(caches.match(e.request).then(r => r || fetch(e.request).then(res => {
    const cp = res.clone(); caches.open(CACHE).then(c => c.put(e.request, cp)); return res;
  })));
});
const APPLE = /iPhone|iPad|Macintosh/.test(navigator.userAgent) && !/Chrome|Android/.test(navigator.userAgent);
self.addEventListener('push', e => {
  let d = {}; try { d = e.data.json(); } catch (_) {}
  e.waitUntil((async () => {
    const cs = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
    cs.forEach(c => c.postMessage({ t: 'ping' }));
    const watching = cs.some(c => c.visibilityState === 'visible' && new URL(c.url).pathname.startsWith('/j'));
    if (watching && !APPLE && !d.test) return;
    await self.registration.showNotification(d.title || 'CalKal', {
      body: d.body || 'ถึงเวลาบันทึกกิจกรรมแล้ว', icon: '/static/icon-192.png', badge: '/static/badge-96.png',
      tag: 'ck-remind', renotify: true
    });
  })());
});
self.addEventListener('notificationclick', e => {
  e.notification.close();
  e.waitUntil((async () => {
    const cs = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
    for (const c of cs) { if ('focus' in c) return c.focus(); }
    return self.clients.openWindow('/');
  })());
});
