// sala-web's service worker. It exists so that the page counts as an installable app and can show a notification (below),
// and for nothing else: it keeps no cache and has NO fetch handler, on purpose. A worker with a fetch handler sits in front of every request of the
// site, and the pass-through handler an earlier version had (`event.respondWith(fetch(req))`) broke once sala also
// resolved to the tailnet address: Chrome's private-network rules block a fetch made from a worker installed while the
// host resolved to a public IP, so the installed app window showed ERR_FAILED (a hard reload, which skips the worker,
// worked). Current Chrome no longer asks for a fetch handler before it offers "Install app", so the worker must not
// intercept anything: the browser fetches as if no worker were here. Do not add one back.
//
// /mockup/<n> (the old address of a design page, now a redirect to its canvas, mockup.py) is left alone for the same reason: with no fetch handler the
// worker never sees that request, and the address answers a redirect and no page. If a fetch handler is ever added it must
// return at once for a path that starts with /mockup/ (no respondWith, no cache, no navigation fallback); web/tests/test_mockup_redirect.py holds the worker to both.
//
// install and activate stay: skipWaiting and clients.claim make this worker take over every open client at once, so a
// device that still holds the old pass-through worker drops it at its next /sw.js check (the bytes differ, so the
// browser reinstalls). It is served at the site root (/sw.js, app.py), so its scope is the whole site; app.js
// registers it.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));

// A push from sala (notify.py): {title, body, tag, url, silent?}. A notification with the tag of an earlier one replaces it, and renotify makes
// the replacement sound too, unless the message says silent. Every push shows one: a browser takes the subscription away from a site that
// receives a push and shows nothing.
self.addEventListener("push", (event) => {
  let m = {};
  try { m = event.data.json() || {}; } catch (e) { /* an empty or unreadable push still shows */ }
  event.waitUntil(self.registration.showNotification(m.title || "sala", {
    body: m.body || "", tag: m.tag || "sala", renotify: !m.silent, silent: !!m.silent, data: { url: m.url || "./" },
    icon: "static/icons/icon-192.png",
  }));
});
// A tap: the window already at that address comes forward, else one opens there. An open window is never navigated away from what it shows.
self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const url = new URL((event.notification.data && event.notification.data.url) || "./", self.registration.scope).href;
  event.waitUntil(self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((all) => {
    const there = all.find((w) => w.url === url);
    return there ? there.focus() : self.clients.openWindow(url);
  }));
});
