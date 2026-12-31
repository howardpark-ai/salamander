"use strict";
/* The Overview's Machines tab (/machines): the machines with the versions each runs and how it stays current, as api/machines reports
   them (machines.py), then the tailnet's devices no machine file names, and under a closed fold those not seen for long. It shows stackshot's LAST reading: nothing here asks GitHub or a machine, and the footer says how old the reading
   is ("updated 4 min ago"). The tab reads when it opens (app.js calls machines.start()), when Reload is pressed, and, while it is open,
   when the window is shown again or another tab of this browser saved a new order; the one timer only re-words the footer's age (no request). When the source is missing the tab says "No reading yet".
   `el` and `apiFetch` come from app.js (used at call time). Everything else stays in this closure. */
const machines = (() => {
const mc = { data: null, error: null, active: false, seq: 0, readAt: 0, timer: 0, drag: false, redraw: false };
const $in = (sel) => document.querySelector("#ov-machines " + sel);

/* how long ago, for the footer: at least 1 min, then hours, then days */
function agoText(s) {
  const m = Math.max(1, Math.floor(s / 60));
  return m < 60 ? tl("time.min", { n: m }) : m < 48 * 60 ? tl("mc.ago.hour", { n: Math.floor(m / 60) }) : tl("mc.ago.day", { n: Math.floor(m / 1440) });
}

/* ---------- the machine cards ---------- */
/* the server sends facts (machines.py); the words are made here, in the page's language */
const HM = zoneFormat("en-GB", { hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
const DAY = zoneFormat(() => SalaI18n.locale(), { weekday: "short", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
const fullTime = (at) => DAY.format(new Date(at * 1000)) + " " + zoneLabel(new Date(at * 1000));
/* "3 h ago (Wed, Nov 4, 10:43 UTC)"; the age is by the server's clock */
const whenText = (at) => (at == null ? tl("mc.tip.noTime") : tl("mc.tip.when", { ago: relTime(at * 1000, mc.data.generated * 1000), date: fullTime(at) }));

function rowText(r) {
  if (r.state === "latest") return tl("mc.row.latest");
  if (r.state === "offline") return tl("mc.status.offline");
  if (r.state === "update") return r.latest ? "→ " + r.latest : "";
  return tl("mc.row.unknown");
}
function versionRow(r) {
  return el("div", { class: "mc-vr" },
    el("span", { class: "mc-pk", text: r.package }),
    el("span", { class: "mc-vv", text: r.version }),
    el("span", { class: "mc-vs mc-vs-" + r.state, text: rowText(r) }));
}
const whatText = (what) => (what === "stackshot checkout" ? tl("mc.what.checkout") : what);
function failLine(a) {
  const reason = a.reason || tl("mc.tip.noReason"), when = whenText(a.at);
  let kind, detail, tip;
  if (a.kind === "setup") {
    kind = tl("mc.kind.setup");
    detail = tl("mc.step", { step: a.step });
    tip = tl("mc.tip.setup", { step: a.step, when, reason });
  } else {
    const what = whatText(a.what), versions = [a.from, a.to].filter(Boolean).join(" → ");
    kind = tl("mc.kind.update");
    detail = [what, a.to].filter(Boolean).join(" ");
    tip = versions ? tl("mc.tip.updateVersions", { what, versions, when, reason }) : tl("mc.tip.update", { what, when, reason });
  }
  return el("div", { class: "mc-fail", title: tip },
    el("span", { class: "mc-failw", text: tl("mc.failed", { kind }) }), " ", el("span", { text: detail }));
}
/* online / offline / unknown, and the words for it */
function statusOf(c) {
  const k = c.online === true ? "online" : c.online === false ? "offline" : "unknown";
  return { k, word: k === "online" ? tl("mc.status.online") : k === "offline" ? tl("mc.status.offline") : tl("mc.status.unknown") };
}
/* a machine's name with its state, the one such mark on every card: the dot stands directly before the name, and its word is the dot's
   text for a screen reader. Only "unknown" is also said in words on screen, after the name (its dot is grey like offline's) */
function namedStatus(c) {
  const { k, word } = statusOf(c);
  return el("span", { class: "mc-who" },
    el("span", { class: "mc-dot mc-dot-" + k, role: "img", "aria-label": word, title: word }),
    el("b", { class: "mc-name", text: c.name }),
    k === "unknown" ? el("span", { class: "mc-unknown", "aria-hidden": "true", text: word }) : null);
}
/* the card's last line, how the machine stays current: { text, tip } */
function followWords(f) {
  if (f.kind === "publisher") return { text: tl("mc.follow.publisher") };
  if (f.kind === "self") return { text: tl("mc.follow.self") };
  if (f.kind === "unreported") return { text: tl("mc.follow.unreported") };
  if (f.kind === "unknown") return { text: tl("mc.follow.unknown"), tip: tl("mc.tip.followUnread") };
  const source = f.source || tl("mc.follow.coordinator");
  if (f.at == null) return { text: tl("mc.follow.follows", { source }), tip: tl("mc.tip.noFollow") };
  return { text: tl("mc.follow.followsAt", { source, time: HM.format(new Date(f.at * 1000)) }), tip: tl("mc.tip.followed", { date: fullTime(f.at) }) };
}
/* ---------- the last 24 hours of CPU and memory ---------- */
const HIGH_USE = 90;   // a peak this high with no overload reads "busy, keeping up"
const GW = 288, GH = 100;
function durText(s) {
  const m = Math.round(s / 60);
  return m < 60 ? tl("mc.hl.min", { m }) : tl("mc.hl.dur", { h: Math.floor(m / 60), m: m % 60 });
}
/* use and waiting as lines, the overloaded readings shaded; the lines break over a gap. Only numbers go into the markup */
function graph(h, kind) {
  const use = kind === "cpu" ? 1 : 3, wait = use + 1, limit = h[kind].limit;
  const at = (t) => Math.min(GW, Math.max(0, (t - h.from) / (h.to - h.from) * GW));
  const x = (t) => at(t).toFixed(1);
  const line = (i) => {
    let d = "", last = null;
    for (const p of h.points) {
      if (p[i] == null) { last = null; continue; }
      const xy = x(p[0]) + " " + (GH - p[i]).toFixed(1);
      d += last != null && p[0] - last <= h.maxStep ? "L" + xy : "M" + xy + "h0.01";
      last = p[0];
    }
    return d;
  };
  const shade = h.points.filter((p) => p[wait] != null && p[wait] >= limit)
    .map((p) => `<rect class="mc-over" x="${x(p[0] - p[5])}" y="0" width="${(at(p[0]) - at(p[0] - p[5])).toFixed(1)}" height="${GH}"/>`).join("");
  const t = document.createElement("template");
  t.innerHTML = `<svg class="mc-graph" viewBox="0 0 ${GW} ${GH}" preserveAspectRatio="none" aria-hidden="true">${shade}`
    + `<path class="mc-use" d="${line(use)}"/><path class="mc-wait" d="${line(wait)}"/></svg>`;
  return t.content.firstChild;
}
function metric(h, kind) {
  const m = h[kind], [at, pct] = m.use;
  const state = m.overS ? "over" : !m.wait ? "unknown" : pct >= HIGH_USE ? "busy" : "ok";
  const verdict = state === "over" ? tl("mc.hl.over", { for: durText(m.overS) }) : state === "unknown" ? tl("mc.hl.noWait")
    : state === "busy" ? tl("mc.hl.busy") : tl("mc.hl.ok");
  const when = (t) => HM.format(new Date(t * 1000));
  return el("div", { class: "mc-m", "data-metric": kind },
    el("div", { class: "mc-mh" }, el("span", { class: "mc-pk", text: kind === "cpu" ? tl("mc.hl.cpu") : tl("mc.hl.mem") }),
      el("span", { class: "mc-vd mc-vd-" + state, text: verdict })),
    graph(h, kind),
    el("div", { class: "mc-peak", text: tl("mc.hl.peak", { pct: Math.round(pct), time: when(at) }) }),
    m.wait ? el("div", { class: "mc-peak", text: tl("mc.hl.peakWait", { pct: Math.round(m.wait[1]), time: when(m.wait[0]) }) }) : null,
    el("div", { class: "mc-ax" }, el("span", { text: tl("mc.hl.from") }), el("span", { text: tl("mc.hl.now") })));
}
/* why a version or a figure is missing (machines.py `why`) */
const whyText = (what, code) => (code === "none_here" ? tl(what === "figures" ? "mc.why.notMeasured" : "mc.why.notInstalled")
  : code === "unreachable" ? tl("mc.why.unreachable") : code === "no_login" ? tl("mc.why.noLogin") : code === "error" ? tl("mc.why.error")
 : tl("mc.why.noReading"));
/* one line for claude and sala where the reason is the same */
function whyLines(why) {
  const keys = ["claude", "sala"].filter((k) => why[k]);
  const groups = keys.length === 2 && why.claude === why.sala ? [keys] : keys.map((k) => [k]);
  return groups.map((g) => el("div", { class: "mc-nr", "data-why": g.join(" "), text: tl("mc.why.line", { what: g.join(", "), why: whyText("versions", why[g[0]]) }) }));
}
/* the last figure with its time, under a graph whose last reading is older than three samples */
const OLD_FIGURE_S = 900;
function lastFigure(h) {
  const p = h.points[h.points.length - 1];
  return h.to - p[0] <= OLD_FIGURE_S ? null
    : el("div", { class: "mc-peak mc-last", text: tl("mc.hl.lastFigure", { cpu: Math.round(p[1]), mem: Math.round(p[3]), when: whenText(p[0]) }) });
}
function healthBlock(h, why) {
  if (window.SalaMoving?.has("graphs")) return window.SalaMoving.note("mc-hl");
  if (!h) return el("div", { class: "mc-hl mc-hl-none", "data-why": "figures", text: tl("mc.why.figures", { why: whyText("figures", why) }) });
  return el("div", { class: "mc-hl" },
    el("div", { class: "mc-hlh" }, el("span", { text: tl("mc.hl.title") }),
      h.side === "wsl" ? el("span", { class: "mc-side", text: tl("mc.hl.wsl") }) : null,
      expEl("mc.hl.tipUse", "mc.hl.tipWait", "mc.hl.tipRule", "mc.hl.tipGap", ...(h.side === "wsl" ? ["mc.hl.tipWsl"] : []))),
    el("div", { class: "mc-key" }, el("span", { class: "mc-k-use", text: tl("mc.hl.keyUse") }), el("span", { class: "mc-k-wait", text: tl("mc.hl.keyWait") }),
      el("span", { class: "mc-k-over", text: tl("mc.hl.keyOver") })),
    el("div", { class: "mc-ms" }, metric(h, "cpu"), metric(h, "mem")),
    lastFigure(h));
}
/* ---------- the owner's order of the cards (api/prefs machineOrder, card names; the server answers the cards in it) ---------- */
/* A card moves by its title row: a mouse or pen press, a long press on a phone, or the up and down arrow keys with the row focused.
   Nothing else on the card starts a drag. */
const HOLD_MS = 450, HOLD_SLOP = 10, EDGE = 96;   // a long press; how far the finger may wander during it; how near an edge (the page's head included) scrolls
const others = "BroadcastChannel" in window ? new BroadcastChannel("sala-machine-order") : null;

function saveOrder(box) {
  const shown = [...box.children].map((c) => c.dataset.machine);
  mc.seq++;   // a read under way was asked before this order: its answer would undo it
  mc.data.machines.cards.sort((a, b) => shown.indexOf(a.name) - shown.indexOf(b.name));   // a later redraw (the language) keeps the order
  saveList("machineOrder", (cur) => mergeOrder(shown, shown, cur, 20)).then(() => others && others.postMessage("saved"));
}
function scrollerOf(node) {
  for (let n = node; n; n = n.parentElement) if (n.scrollHeight > n.clientHeight && /auto|scroll/.test(getComputedStyle(n).overflowY)) return n;
  return document.scrollingElement;
}
function startDrag(card, id) {
  const box = card.parentElement, scroller = scrollerOf(box);
  let x = null, y = null;
  const place = (px, py) => {
    x = px; y = py;
    const rest = [...box.children].filter((c) => c !== card);
    const before = rest.find((c) => { const r = c.getBoundingClientRect(); return y < r.top + r.height / 2; }) || null;
    if (before !== card.nextElementSibling) box.insertBefore(card, before);
  };
  const tick = () => {   // the cards are tall: the page scrolls while the pointer is near its top or bottom
    if (!mc.drag) return;
    if (y !== null) {
      const r = scroller.getBoundingClientRect(), top = Math.max(0, r.top), bottom = Math.min(window.innerHeight, scroller === document.scrollingElement ? window.innerHeight : r.bottom);
      const v = y < top + EDGE ? -Math.ceil((top + EDGE - y) / 4) : y > bottom - EDGE ? Math.ceil((y - bottom + EDGE) / 4) : 0;
      if (v) { scroller.scrollTop += v; place(x, y); }
    }
    requestAnimationFrame(tick);
  };
  mc.drag = true;
  card.classList.add("mc-dragging");
  requestAnimationFrame(tick);
  dragCard(card, id, place, (moved) => {
    mc.drag = false;
    card.classList.remove("mc-dragging");
    if (moved) saveOrder(box);
    if (mc.redraw) { mc.redraw = false; render(); }   // an answer landed during the drag: draw it now
  });
}
function headDown(e, card) {
  if (mc.drag || e.button) return;
  const id = e.pointerId;
  if (e.pointerType !== "touch") {
    e.preventDefault();   // no text selection under the drag
    e.currentTarget.focus({ preventScroll: true });
    startDrag(card, id);
    return;
  }
  const x0 = e.clientX, y0 = e.clientY;   // a finger that moves before the hold is up is scrolling the page
  const off = () => {
    clearTimeout(timer);
    window.removeEventListener("pointermove", moved);
    window.removeEventListener("pointerup", ended);
    window.removeEventListener("pointercancel", ended);
  };
  const moved = (ev) => { if (ev.pointerId === id && Math.hypot(ev.clientX - x0, ev.clientY - y0) > HOLD_SLOP) off(); };
  const ended = (ev) => { if (ev.pointerId === id) off(); };
  const timer = setTimeout(() => { off(); if (card.isConnected && !mc.drag) startDrag(card, id); }, HOLD_MS);
  window.addEventListener("pointermove", moved);
  window.addEventListener("pointerup", ended);
  window.addEventListener("pointercancel", ended);
}
function headKey(e, card) {
  const back = e.key === "ArrowUp", fwd = e.key === "ArrowDown";
  if ((!back && !fwd) || mc.drag) return;
  e.preventDefault();
  if (!stepCard(card, back)) return;
  saveOrder(card.parentElement);
  e.currentTarget.focus();
}
/* `fixed`: a folded card and a new device keep their place, so their head takes no drag */
function headRow(c, card, fixed) {
  if (fixed) return el("div", { class: "mc-head mc-fixed" }, namedStatus(c));
  const head = el("div", { class: "mc-head", tabindex: "0", role: "button", title: tl("mc.move.tip"),
    "aria-label": tl("mc.move.label", { name: c.name, status: statusOf(c).word }), "aria-keyshortcuts": "ArrowUp ArrowDown" },   // the label stands for the head's content, so it says the status too
    namedStatus(c));
  head.addEventListener("pointerdown", (e) => headDown(e, card));
  head.addEventListener("keydown", (e) => headKey(e, card));
  // once the card is held the finger drags it: the page neither scrolls nor pulls to refresh, and no menu opens
  head.addEventListener("touchmove", (e) => { if (mc.drag) { e.preventDefault(); e.stopPropagation(); } }, { passive: false });
  head.addEventListener("contextmenu", (e) => e.preventDefault());
  return head;
}

const unseenLine = (at) => el("div", { class: "mc-unseen", text: tl("mc.fold.since", { date: DAY.format(new Date(at * 1000)) }) });
function machineCard(c) {
  const follow = followWords(c.follow);
  const why = c.why || {};
  const rows = c.rows.filter((r) => r.version || !["claude", "claude code", "sala"].includes(r.package.toLowerCase()));
  const short = !rows.length && !c.alerts.length && !c.health;   // nothing recorded: the card is one short row
  const card = el("div", { class: "mc-card" + (c.alert ? " mc-bad" : "") + (short ? " mc-short" : ""), "data-machine": c.name },
    ...rows.map(versionRow),
    ...whyLines(why),
    c.readAt ? el("div", { class: "mc-nr mc-readat", text: tl("mc.why.readAt", { when: whenText(c.readAt) }) }) : null,
    ...c.alerts.map(failLine),
    el("div", { class: "mc-fl", title: follow.tip || null, text: follow.text }),
    c.figures === false ? null : healthBlock(c.health, why.figures));
  if (c.unseen != null) card.append(unseenLine(c.unseen));
  card.prepend(headRow(c, card, c.unseen != null));
  return card;
}
/* a tailnet device no machine file names */
function newCard(d) {
  const facts = [d.os, ...d.tags, d.shared ? tl("mc.new.shared") : ""].filter(Boolean).join(" · ");
  const card = el("div", { class: "mc-card mc-new", "data-machine": d.name },
    el("div", { class: "mc-nr", text: tl("mc.new.line") }),
    facts ? el("div", { class: "mc-fl", text: facts }) : null,
    d.unseen != null ? unseenLine(d.unseen) : null);
  card.prepend(headRow(d, card, true));
  return card;
}

/* the error is kept as what failed, not as text, so it is worded again when the language changes: `status` is an HTTP status the page
   words itself, `detail` a text from the server or the browser, shown as it is */
const errText = (er) => (er ? tl("mc.err.read", { error: er.status ? tl("common.serverAnswered", { status: er.status }) : er.detail }) : "");

/* ---------- the footer ---------- */
function showAge() {
  const d = mc.data, f = $in("#mc-upd");
  if (!f) return;
  if (!d || d.updated == null) { f.textContent = ""; return; }
  const now = d.generated + (performance.now() - mc.readAt) / 1000;   // the server's clock moved on by the time since the answer: this page's own clock is not trusted
  f.textContent = tl("age.updated", { when: agoText(now - d.updated) });
}

function render() {
  const grid = $in("#mc-grid");
  if (!grid) return;
  if (mc.drag) { mc.redraw = true; return; }   // never swap the cards under a drag
  const note = $in("#mc-note");
  note.textContent = errText(mc.error);
  note.classList.toggle("error", !!mc.error);
  const d = mc.data;
  const read = d && d.machines.readings;   // the collector's file (machines.py): said only when old or unread
  $in("#mc-read").textContent = !read || read.state === "ok" ? ""
    : read.state === "stale" ? tl("mc.readings.stale", { when: whenText(read.at) }) : tl("mc.readings.unread");
  $in("#mc-list").textContent = d && d.machines.listUnread ? tl("mc.listUnread") : "";
  if (!d) {
    grid.replaceChildren();
    $in("#mc-new").replaceChildren();
    $in("#mc-old").toggleAttribute("hidden", true);
    $in("#mc-none").hidden = true;
    $in("#mc-upd").textContent = "";
    return;
  }
  const m = d.machines;
  const all = m.ok ? [...m.cards.map((c) => [c, machineCard]), ...(m.new || []).map((d) => [d, newCard])] : [];
  const here = all.filter(([c]) => c.unseen == null), old = all.filter(([c]) => c.unseen != null);
  if (window.SalaV3Rail) SalaV3Rail.count("machines", m.ok ? here.length : NaN);   // and the sidebar row's
  const none = $in("#mc-none");
  none.hidden = m.ok;
  none.textContent = m.ok ? "" : tl("mc.noReading");
  const made = (list, fresh) => list.filter(([, make]) => (make === newCard) === fresh).map(([c, make]) => make(c));
  grid.replaceChildren(...made(here, false));   // the grid holds the movable cards alone: saveOrder reads its children
  $in("#mc-new").replaceChildren(...made(here, true));
  const fold = $in("#mc-old");
  fold.toggleAttribute("hidden", !old.length);
  fold.querySelector("summary").textContent = old.length ? tl("mc.fold.title", { days: m.foldDays, n: old.length }) : "";
  $in("#mc-old-grid").replaceChildren(...old.map(([c, make]) => make(c)));
  showAge();
}

async function load() {
  const seq = ++mc.seq;
  try {
    const r = await apiFetch("api/machines", { cache: "no-store" }, { tries: 2 });
    if (!r.ok) throw Object.assign(new Error("the server answered " + r.status), { status: r.status });
    const d = await r.json();
    if (seq !== mc.seq) return;
    mc.data = d; mc.error = null; mc.readAt = performance.now();
    if (d.refreshing) setTimeout(() => { if (mc.active && seq === mc.seq) load(); }, 3000);   // another host's answer is on its way
  } catch (e) {
    if (seq !== mc.seq) return;
    mc.error = { status: e && e.status, detail: e && e.message ? e.message : String(e) };   // the last answer stays on screen
  }
  if (mc.active) render();
}
let bound = false;
function bind() {
  if (bound || !$in("#mc-grid")) return;
  bound = true;
  document.getElementById("mc-reload").addEventListener("click", () => { mc.error = null; load(); });
  const again = () => { if (mc.active && document.visibilityState === "visible") load(); };   // the order may have changed on another device
  document.addEventListener("visibilitychange", again);
  if (others) others.onmessage = () => { if (mc.active) load(); };
}
/* the tab opened: read once (no timer for the reading; Reload reads again), and re-word the footer's age twice a minute */
function start() {
  bind();
  mc.active = true;
  render();
  load();
  clearInterval(mc.timer);
  mc.timer = setInterval(showAge, 30000);
}
/* the language changed: the cards and the footer are worded again from the reading this page holds (no request) */
SalaI18n.onChange(() => { if (bound) render(); });
function stop() {
  mc.active = false;
  clearInterval(mc.timer);
  mc.timer = 0;
}
const reload = () => { mc.error = null; return load(); };
return { start, stop, reload, agoText };
})();
