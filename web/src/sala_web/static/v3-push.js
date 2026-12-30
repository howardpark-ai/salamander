"use strict";
/* Notifications (notify.py): the switch in the sidebar's Settings box, and the page saying when it is visible, so that nothing is pushed while
   the owner is looking. The full-size terminal page (terminal.html) loads this file for the second alone.

   v3-menu.js calls SalaPush.mount(box, tipButton, rowIcon) when it builds the box. The row is there only in a browser that can take a push (a service
   worker, PushManager and Notification: on iOS, the installed app) and only for the owner. On = this browser has a subscription and the server
   holds it; the switch asks the browser for permission, which needs the press itself. A subscription is bound to the server's key: one made
   with another key is dropped, and the switch reads off.

   In the Android app (window.salaApp, its page bridge) the web view cannot take a push, so the app holds the subscription. The page asks it,
   {"type":"push","do":"status"|"on"|"off","id":n} ("on" also carries the server's key), the app answers
   {"type":"push","id":n,"on":bool,"subscription":{...},"error":"blocked"|"failed"}, and the page registers that subscription as its own.
   An app from before this does not answer, and gets no row. The server saves no subscription of a phone browser while the app has one
   (webpush.py): that browser drops its own, and a press on its switch says why.

   Visibility: the owner's visible page says so every 10 s, and says it is hidden as it goes, with or without notifications on: a release
   waits for it too (deploy.sh). It also says when it is tapped or typed on (at most every 10 s), which the server records
   (activity.py) and no update script reads yet. A page does not repeat it while its stream is up (live.js): the open stream stands for the release,
   and before the server sends a message it asks over the stream (the topic `here`), which the page answers with the same POST. */
(function () {
  const I = typeof SalaI18n === "undefined" ? null : SalaI18n;
  const able = "serviceWorker" in navigator && "PushManager" in window && "Notification" in window;
  const app = window.salaApp;
  const post = (path, body, more) => fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body), ...more });

  /* ---- visibility ---- */
  // the page's stream is opened under this same id, so the server knows which page it asks (live.js)
  const PAGE = window.SalaLive ? SalaLive.page : Math.random().toString(36).slice(2) + Date.now().toString(36);
  const say = (visible) => post("api/push/presence", { page: PAGE, visible }, { keepalive: true }).catch(() => {});
  function beat() { say(!document.hidden); }
  // closes this browser's notices that were handled elsewhere: no push may be silent here, so the page does it when it is open
  let pruned = 0;
  async function prune(known) {   // the withdrawn tags, when the stream carried them
    pruned = Date.now();
    if (app || !able) return;
    const reg = await navigator.serviceWorker.getRegistration();
    const shown = reg ? await reg.getNotifications() : [];
    if (!shown.length) return;
    let gone = known;
    if (!gone) {
      const r = await fetch("api/push/gone", { cache: "no-store" });
      if (!r.ok) return;
      ({ gone } = await r.json());
    }
    for (const n of shown) if (gone.includes(n.tag)) n.close();
  }
  const owner = document.documentElement.dataset.owner !== "0";
  let told = null;   // the withdrawn tags as the stream last carried them
  if (owner) {
    if (!document.hidden) beat();
    prune().catch(() => {});
    setInterval(() => {
      if (document.hidden) return;
      const streamed = !!window.SalaLive?.serving();
      if (!streamed) beat();   // with a stream the server asks "here"
      // a notice can arrive after its withdrawal was said: the list the stream carried is held against it, with no request
      if (Date.now() - pruned >= 60000) prune(streamed ? told : null).catch(() => {});
    }, 10000);
    document.addEventListener("visibilitychange", () => { beat(); if (!document.hidden) prune().catch(() => {}); });
    window.addEventListener("pagehide", () => say(false));
    let touched = 0;
    const touch = () => {
      if (Date.now() - touched < 10000) return;
      touched = Date.now();
      post("api/push/presence", { page: PAGE, visible: !document.hidden, input: true }, { keepalive: true }).catch(() => {});
    };
    for (const kind of ["pointerdown", "keydown"]) window.addEventListener(kind, touch, { capture: true, passive: true });
    window.SalaLive?.on("here", () => { say(!document.hidden); });
    window.SalaLive?.on("gone", (doc) => { told = doc?.gone ?? null; return prune(told); });
  }

  /* ---- the switch ---- */
  const bytes = (text) => Uint8Array.from(atob(text.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
  const same = (a, b) => !!a && a.byteLength === b.length && new Uint8Array(a).every((v, i) => v === b[i]);
  async function serverKey() {
    const r = await fetch("api/push/key", { cache: "no-store" });
    if (!r.ok) throw new Error(String(r.status));
    return (await r.json()).publicKey;
  }
  // false: the server did not keep it (a phone browser, while the app has notifications)
  async function save(subscription, more) {
    const r = await post("api/push/subscribe", { subscription, lang: I.lang, ...more });
    if (!r.ok) throw new Error(String(r.status));
    if ((await r.json()).saved === false) return false;
    beat();
    return true;
  }
  async function forget(endpoint) {
    const r = await post("api/push/unsubscribe", { endpoint });
    if (!r.ok) throw new Error(String(r.status));
  }

  /* ---- in a browser ---- */
  async function current() {
    const reg = await navigator.serviceWorker.getRegistration();
    return reg ? reg.pushManager.getSubscription() : null;
  }
  // the registration once its worker is active. Not navigator.serviceWorker.ready, which answers only a page under the worker's scope: a page at the
  // root of the address (web/docs/spec/hosts.md) is outside it and would wait for ever
  const activeOf = (reg) => new Promise((resolve, reject) => {
    const w = reg.installing || reg.waiting;
    if (reg.active || !w) return resolve(reg);
    const seen = () => { if (w.state === "activated") resolve(reg); else if (w.state === "redundant") reject(new Error("failed")); };
    w.addEventListener("statechange", seen);
    seen();
  });
  async function turnOn() {
    if ((await Notification.requestPermission()) !== "granted") throw new Error("blocked");
    const key = bytes(await serverKey());
    const reg = await activeOf(await navigator.serviceWorker.register("sw.js"));
    let sub = await reg.pushManager.getSubscription();
    if (sub && !same(sub.options.applicationServerKey, key)) { await sub.unsubscribe(); sub = null; }
    sub = sub || await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key });
    if (!(await save(sub.toJSON()))) { await sub.unsubscribe(); throw new Error("inApp"); }
  }
  async function turnOff() {
    const sub = await current();
    if (!sub) return;
    await forget(sub.endpoint);
    await sub.unsubscribe();
  }
  // as the page opens: a browser that has a subscription hands it to the server again (it also carries the language the page is in now)
  async function resume() {
    if (Notification.permission !== "granted") return false;
    const sub = await current();
    if (!sub) return false;
    if (!same(sub.options.applicationServerKey, bytes(await serverKey()))) { await sub.unsubscribe(); return false; }
    if (await save(sub.toJSON())) return true;
    await sub.unsubscribe();
    return false;
  }

  /* ---- in the Android app ---- */
  const answers = new Map();
  let asks = 0;
  if (app) app.onmessage = (e) => {
    let reply;
    try { reply = JSON.parse(e.data); } catch { return; }
    const done = reply && reply.type === "push" && answers.get(reply.id);
    if (done) { answers.delete(reply.id); done(reply); }
  };
  function ask(what, more, patience = 10000) {
    return new Promise((resolve, reject) => {
      const id = ++asks;
      const timer = setTimeout(() => { answers.delete(id); reject(new Error("no answer")); }, patience);
      answers.set(id, (reply) => { clearTimeout(timer); resolve(reply); });
      app.postMessage(JSON.stringify({ type: "push", do: what, id, ...more }));     // the app matches these words in this order
    });
  }
  async function appRegister(patience) {
    const reply = await ask("on", { key: await serverKey() }, patience);
    if (reply.error || !reply.subscription) throw new Error(reply.error === "blocked" ? "blockedApp" : "failed");
    await save(reply.subscription, { app: true, ...(reply.withdraw && { withdraw: true }) });
  }
  const inApp = {
    turnOn: () => appRegister(120000),     // long: Android may be asking the owner to allow notifications
    async turnOff() {
      const { subscription } = await ask("status");
      if (subscription) await forget(subscription.endpoint);
      await ask("off");
    },
    // as the page opens: the app's subscription goes to the server again. If that fails this time, the app is still on
    async resume() {
      if (!(await ask("status")).on) return false;
      await appRegister(30000).catch(() => {});
      return true;
    },
  };
  const inBrowser = { turnOn, turnOff, resume };
  const SAYS = { blocked: "v3.push.blocked", blockedApp: "v3.push.blockedApp", inApp: "v3.push.inApp" };

  async function mount(box, tipButton, rowIcon) {
    if (!I || !box || document.documentElement.dataset.owner === "0" || !(app || able)) return;
    if (app) {
      try { await ask("status"); } catch { return; /* an app from before notifications */ }
    }
    const way = app ? inApp : inBrowser;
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
        await (want ? way.turnOn() : way.turnOff());
      } catch (e) {
        sw.checked = !want;
        say((e && SAYS[e.message]) || "v3.push.fail");
      } finally { sw.disabled = false; }
    });
    // asked again each time the page comes back into view: Android's settings may have changed, and the server may have dropped the record
    const show = () => way.resume().then((on) => { if (!sw.disabled) sw.checked = on; }).catch(() => {});
    show();
    document.addEventListener("visibilitychange", () => { if (!document.hidden) show(); });
    I.onChange(() => { if (sw.checked) way.resume().catch(() => {}); });
  }

  window.SalaPush = { mount };
})();
