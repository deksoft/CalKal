const CACHE = 'ck-static-v4';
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
// เซิร์ฟเวอร์ไม่ส่งแจ้งเตือนมาเครื่องที่เปิดหน้าบันทึกอยู่ จึงแสดงทุกครั้งที่ได้รับ (iPhone บังคับ)
self.addEventListener('push', e => {
  let d = {}; try { d = e.data.json(); } catch (_) {}
  e.waitUntil((async () => {
    const cs = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
    cs.forEach(c => c.postMessage({ t: 'ping' }));
    if (d.badge && self.navigator.setAppBadge) { try { await self.navigator.setAppBadge(d.badge); } catch (_) {} }
    await self.registration.showNotification(d.title || 'CalKal', {
      body: d.body || 'ถึงเวลาบันทึกกิจกรรมแล้ว', icon: '/static/icon-192.png', badge: '/static/badge-96.png',
      tag: d.tag || 'ck-remind', renotify: true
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
