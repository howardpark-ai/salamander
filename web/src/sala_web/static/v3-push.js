"use strict";
/* Notifications (notify.py): the switch in the sidebar's Settings box, and the page saying when it is visible, so that nothing is pushed while
   the owner is looking. The full-size terminal page (terminal.html) loads this file for the second alone.

   v3-menu.js calls SalaPush.mount(box, tipButton, rowIcon) when it builds the box. The row is there only in a browser that can take a push (a service
   worker, PushManager and Notification: on iOS, the installed app) and only for the owner. On = this browser has a subscription and the server
   holds it; the switch asks the browser for permission, which needs the press itself. A subscription is bound to the server's key: one made
   with another key is dropped, and the switch reads off.

   Visibility: while any browser has notifications on (GET api/push, asked again each minute), a visible page says so every 10 s, and says it
   is hidden as it goes. */
(function () {
  const I = typeof SalaI18n === "undefined" ? null : SalaI18n;
  const able = "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
  const post = (path, body, more) => fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), ...more });

  /* ---- visibility ---- */
  const PAGE = Math.random().toString(36).slice(2) + Date.now().toString(36);
  let active = false, asked = 0;
  function beat() {
    if (active) post("api/push/presence", { page: PAGE, visible: !document.hidden }, { keepalive: true }).catch(() => {});
  }
  async function look() {
    asked = Date.now();
    try {
      const r = await fetch("api/push", { cache: "no-store" });
      active = r.ok && (await r.json()).active === true;
    } catch { return; /* asked again later */ }
    if (!document.hidden) beat();
  }
  if (document.documentElement.dataset.owner !== "0") {
    look();
    setInterval(() => { if (document.hidden) return; if (Date.now() - asked >= 60000) look(); else beat(); }, 10000);
    document.addEventListener("visibilitychange", () => { if (document.hidden) beat(); else look(); });
    window.addEventListener("pagehide", () => { if (active) post("api/push/presence", { page: PAGE, visible: false }, { keepalive: true }).catch(() => {}); });
  }

  /* ---- the switch ---- */
  const bytes = (text) => Uint8Array.from(atob(text.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
  const same = (a, b) => !!a && a.byteLength === b.length && new Uint8Array(a).every((v, i) => v === b[i]);
  async function serverKey() {
    const r = await fetch("api/push/key", { cache: "no-store" });
    if (!r.ok) throw new Error(String(r.status));
    return bytes((await r.json()).publicKey);
  }
  async function save(sub) {
    const r = await post("api/push/subscribe", { subscription: sub.toJSON(), lang: I.lang });
    if (!r.ok) throw new Error(String(r.status));
    active = true;
    beat();
  }
  async function current() {
    const reg = await navigator.serviceWorker.getRegistration();
    return reg ? reg.pushManager.getSubscription() : null;
  }
  async function turnOn() {
    if ((await Notification.requestPermission()) !== "granted") throw new Error("blocked");
    const key = await serverKey();
    await navigator.serviceWorker.register("sw.js");
    const reg = await navigator.serviceWorker.ready;
    let sub = await reg.pushManager.getSubscription();
    if (sub && !same(sub.options.applicationServerKey, key)) { await sub.unsubscribe(); sub = null; }
    sub = sub || await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key });
    await save(sub);
  }
  async function turnOff() {
    const sub = await current();
    if (!sub) return;
    const r = await post("api/push/unsubscribe", { endpoint: sub.endpoint });
    if (!r.ok) throw new Error(String(r.status));
    await sub.unsubscribe();
    look();
  }
  // as the page opens: a browser that has a subscription hands it to the server again (it also carries the language the page is in now)
  async function resume() {
    if (Notification.permission !== "granted") return false;
    const sub = await current();
    if (!sub) return false;
    if (!same(sub.options.applicationServerKey, await serverKey())) { await sub.unsubscribe(); return false; }
    await save(sub);
    return true;
  }

  function mount(box, tipButton, rowIcon) {
    if (!able || !I || !box || document.documentElement.dataset.owner === "0") return;
    const word = (tag, cls, key, props) => {
      const n = document.createElement(tag);
      n.className = cls;
      n.textContent = I.t(key);
      n.setAttribute("data-i18n", key);
      for (const [k, v] of Object.entries(props || {})) n.setAttribute(k, v);
      return n;
    };
    const sw = document.createElement("input");
    Object.assign(sw, { type: "checkbox", id: "v3-push", className: "v3-switch" });
    sw.setAttribute("role", "switch");
    const row = document.createElement("div");
    row.className = "v3-row v3-push";
    row.append(rowIcon("notifications"), word("label","v3-grow v3-push-l", "v3.push.label", { for: "v3-push" }), tipButton("v3.push.tip"), sw);
    const fail = word("div", "v3-row v3-push-fail", "v3.push.fail", { role: "alert" });
    fail.hidden = true;
    box.append(row, fail);
    const say = (key) => { fail.textContent = I.t(key); fail.setAttribute("data-i18n", key); fail.hidden = false; };
    sw.addEventListener("change", async () => {
      const want = sw.checked;
      sw.disabled = true;
      fail.hidden = true;
      try {
        await (want ? turnOn() : turnOff());
      } catch (e) {
        sw.checked = !want;
        say(e && e.message === "blocked" ? "v3.push.blocked" : "v3.push.fail");
      } finally { sw.disabled = false; }
    });
    resume().then((on) => { sw.checked = on; }).catch(() => {});
    I.onChange(() => { if (sw.checked) resume().catch(() => {}); });
  }

  window.SalaPush = { mount };
})();
