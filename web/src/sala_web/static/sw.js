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

// The app's name and icon on a notification. On stackshot's address the server serves this line with stackshot's
// (app.py service_worker), so keep it as one line.
const APP = { name: "sala", icon: "static/icons/icon-192.png" };
// A push from sala (notify.py): {title, body, tag, url, id?, silent?}. A notification with the tag of an earlier one replaces it, and renotify makes
// the replacement sound too, unless the message says silent. Every push shows one: a browser takes the subscription away from a site that
// receives a push and shows nothing. A reply's url is `chat?notice=<id>#m=<id>`, the id of its message in the chat's thread (id has the same).
self.addEventListener("push", (event) => {
  let m = {};
  try { m = event.data.json() || {}; } catch (e) { /* an empty or unreadable push still shows */ }
  const data = { url: m.url || "./" };
  if (m.id) data.id = m.id;
  // "sala" as the title is notify.py naming the app (a preview that says the kind only): the address's name stands there
  event.waitUntil(self.registration.showNotification(!m.title || m.title === "sala" ? APP.name : m.title, {
    body: m.body || "", tag: m.tag || "sala", renotify: !m.silent, silent: !!m.silent, data,
    icon: APP.icon,
  }).then(() => close(m.gone, m.tag)));
});
// The notices handled since they were shown (m.gone) close with the next push that shows one, never on a push of their own.
const close = async (gone, keep) => {
  if (!Array.isArray(gone) || !gone.length) return;
  for (const n of await self.registration.getNotifications()) if (n.tag !== keep && gone.includes(n.tag)) n.close();
};
// A tap: the window already at that address (its fragment and `notice` query aside) comes forward, else one opens there. An open window is never navigated away from what it
// shows; one that is sent a message id is told {source: "sala", kind: "open-message", url, id} and scrolls to that message itself (app.js).
self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const data = event.notification.data || {};
  const url = new URL(data.url || "./", self.registration.scope).href;
  const at = (href) => href.split("#")[0].replace(/\?notice=[^&]*$/, "");
  // with the pages at the root of the address (web/docs/spec/hosts.md) the chat's window is at /chat and a session's at /s/<name>, outside the scope
  const top = new URL(self.registration.scope).pathname, to = new URL(at(url));
  const rest = to.pathname.startsWith(top) ? to.pathname.slice(top.length) : "";
  const atRoot = /^(chat$|board$|s\/.)/.test(rest) ? new URL("/" + rest + to.search, to.origin).href : "";
  // a board page's window there is at the page's own path, not at board?<path> (address.js). Its frame has that path too and may be hidden: a nested window is no match
  const atPage = rest === "board" && to.search.startsWith("?/") ? at(to.origin + to.search.slice(1).replace(/%(23|25)/g, (m, x) => (x === "23" ? "#" : "%"))) : "";
  event.waitUntil(self.clients.matchAll({ type: "window", includeUncontrolled: true }).then((all) => {
    const there = all.find((w) => w.url === url) || all.find((w) => at(w.url) === at(url)) || all.find((w) => at(w.url) === atRoot || (w.frameType !== "nested" && at(w.url) === atPage));
    if (!there) return self.clients.openWindow(url);
    if (data.id && there.postMessage) there.postMessage({ source: "sala", kind: "open-message", url: data.url, id: data.id });
    return there.focus();
  }));
});
