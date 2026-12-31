"use strict";
/* Search: the sidebar's search box (#side-search, on every page) and the Search results page (#search-pane, a page of its own at
   /search?q=…). Enter in the box opens the page, in a new tab where the browser allows it (app.js), with the box's defaults: the last 6 hours, front agents only, messages only. The page
   is the results list under its own query box (#shell-se-query) and the When / Agents / Content filters; Enter in that box runs the search again
   with the filters as they are, and an empty query does nothing, as in the sidebar's box. The query and every filter are in the
   address (the same parameters api/search takes), so a reload, Back and a shared link open the same search; changing a filter runs
   the search again and rewrites the address in place (no new history entry: Back still leaves the page). The search runs ON THE
   SERVER (api/search, search.py), which sends back only the matches as short snippets, never a transcript. The query is plain words
   (every word must be in the same entry; "quoted words" are one phrase).
   Boxes: Agents (front, background, their subagents, and "role unknown": an agent whose role nobody knows is shown, never dropped) and
   Content (messages, tool calls, tool output and thinking). The number beside a box is what it adds to the answer (the server counts
   every box whatever is ticked), so a box says what it hides before it is ticked.
   Results are the server's: newest first, at most its cap, each with the agent's CURRENT name (the server keys them on the agent's
   permanent id, so a rename or a /clear never splits one). A result of an agent that is running opens its chat at that entry however
   far back it is (app.js openAt: the server's `pos` is the entry's line in the transcript, and the chat loads the page around it);
   a subagent's opens its agent's chat at the Agent/Task call that started the subagent (the server's `target` and `pos`). Every text
   is set as a text node (the snippet comes in parts: [text, 1] is a matched word, marked), never as HTML. The last search's results
   stay in memory, so Back from a result's chat (the same address) shows them again without asking the server. Opening a result is
   a history entry at every width (go's push option: on a phone the other moves replace the entry, this one does not), so Back from
   the chat returns to the results page, with the query and filters read from its address.
   Where the board is on the page's own origin (SalaAddress.board.base), the page searches it too (GET <origin>/search.json), beside
   api/search, and each group is drawn and fails on its own. The chips All / Chat / Board pick what shows (`in=chat|board` in the
   address; none is All: the newest 3 of each, the filters hidden). Elsewhere the page is the conversation search alone, with one link
   to the board's own search when a board is set. The board's titles and lines are someone else's text: text nodes only, and a result
   links only to a full https:// href or a relative href on the board's origin.
   `el`, `apiFetch`, `state`, `openAt`, `openRetired`, `zone`, `zoneFormat`, `go` and `replaceHash` come from app.js and shared.js, `SalaAddress` from
   address.js (used at call time). Everything else stays in this closure. */
const search = (() => {
const PAGE = 25;                      // results shown at first, and each "Show more"
const BOXES = ["front", "back", "sub", "unknown", "messages", "tools", "output", "thinking"];
// a search started from the box: front agents' messages; on the page the background agents' too (v3-advanced.js adds `scope=all` to the request)
const DEFAULT_ON = new Set(document.documentElement.dataset.ui === "v3" ? ["front", "back", "messages"] : ["front", "messages"]);
const DEFAULT_HOURS = "6";                           // ... of the last 6 hours (an address that names its hours keeps them)
const HOURS = ["1", "6", "24", "72", "168"];
const ROLE_WORD = { front: "srch.role.front", back: "srch.role.back", unknown: "srch.role.unknown" };
const KIND_WORD = { messages: "srch.kind.messages", tools: "srch.kind.tools", output: "srch.kind.output", thinking: "srch.kind.thinking" };
const PRESET_WORD = { 1: "ui.se.h1", 6: "ui.se.h6", 24: "ui.se.h24", 72: "ui.se.d3", 168: "ui.se.d7" };
/* error: what failed, as { status, detail } (an HTTP status the page words itself, or a text from the server or the browser, shown as it is);
   msg: the page's own line while there is no answer ({ key, cls }). Both are worded when drawn, so a language change words them again. */
const se = { in: "all", hours: DEFAULT_HOURS, ran: null, hash: "", data: null, shown: PAGE, seq: 0, ctl: null, error: null, msg: null };
/* the retired chats are asked for on their own, after the rest, here and on each machine that says it has some: se.arch holds the answers by
   host ("" is this machine), null for one that failed; se.pending counts those still out */
/* the board's answer for the query q: data { results, total, missing, building, problem }, or error { status }; while neither, the request is out */
const bd = { q: null, data: null, error: null, ctl: null, shown: PAGE };
const TOP = 3;                        // results of each group under All
const BOARD_LIMIT = 100, BOARD_WAIT_MS = 10000, BOARD_MIN_CHARS = 2;
const BOARD_KIND = { item: "app.pick.item.hk", history: "srch.board.history", project: "ui.col.project", session: "common.session" };
const BOARD_PROBLEM = { short: "srch.board.short", wide: "srch.board.wide" };   // why the board did not search the query
const BOARD_STATE = { open: "srch.board.open", closed: "v3.board.done" };
const $in = (sel) => document.querySelector("#search-pane " + sel);
const num = (n) => SalaI18n.number(Number(n));
const errText = (er) => tl("srch.err.failed", { error: er.status ? tl("common.serverAnswered", { status: er.status }) : er.detail });

/* ---------- the address: search?<the api/search parameters> (the view "#search?…", address.js) ---------- */
function params(f) {
  const p = new URLSearchParams();
  p.set("q", f.q);
  if (f.hours === "dates") {
    p.set("from", f.from);
    if (f.to) p.set("to", f.to);
  } else p.set("hours", f.hours);
  for (const b of BOXES) p.set(b, f.boxes[b] ? "1" : "0");
  return p;
}
const keyOf = (f) => "#search?" + params(f);                      // what api/search is asked
const hashOf = (f) => keyOf(f) + (f.in === "all" ? "" : "&in=" + f.in);   // the page's address
// a search the box starts: its defaults
function fresh(q) {
  const boxes = {};
  for (const b of BOXES) boxes[b] = DEFAULT_ON.has(b);
  return { q, in: "all", hours: DEFAULT_HOURS, from: "", to: "", boxes };
}
// the search an address describes; what it leaves out is the box's default
function parse(h) {
  const i = h.indexOf("?"), p = new URLSearchParams(i < 0 ? "" : h.slice(i + 1));
  const f = fresh((p.get("q") || "").trim().slice(0, 200));
  if (p.get("from")) { f.hours = "dates"; f.from = p.get("from"); f.to = p.get("to") || ""; }
  else if (HOURS.includes(p.get("hours"))) f.hours = p.get("hours");
  for (const b of BOXES) if (p.has(b)) f.boxes[b] = p.get(b) === "1";
  if (p.get("in") === "chat" || p.get("in") === "board") f.in = p.get("in");
  return f;
}
function readForm() {
  const boxes = {};
  for (const b of BOXES) boxes[b] = $in("#se-" + b).checked;
  return { q: se.ran ? se.ran.q : "", in: se.in, hours: se.hours, from: $in("#se-from").value, to: $in("#se-to").value, boxes };
}
function fillForm(f) {
  for (const b of BOXES) $in("#se-" + b).checked = f.boxes[b];
  $in("#se-from").value = f.from;
  $in("#se-to").value = f.to;
  setRange(f.hours);
  se.in = f.in;
  for (const box of [$in("#shell-se-query"), document.getElementById("side-q")]) if (box && document.activeElement !== box) box.value = f.q;
}

/* run the search f describes; a newer one cancels the one still running */
async function run(f) {
  se.ran = f;
  se.hash = keyOf(f);
  loadBoard(f.q);
  if (se.ctl) { se.ctl.abort(); se.ctl = null; }
  const seq = ++se.seq;
  se.data = null; se.error = null; se.local = null; se.far = new Map();
  se.arch = new Map(); se.pending = 0;   // the retired chats' answers by host ("": this machine; null: it failed), and how many are out
  if (!f.q) { se.msg = { key: "srch.msg.type", cls: "error" }; render(); return; }
  if (f.hours === "dates" && !f.from) { se.msg = { key: "srch.msg.pickFrom", cls: "error" }; render(); return; }
  const ctl = se.ctl = new AbortController();
  se.msg = { key: "srch.msg.searching", cls: "" };
  render();
  runFar(f, ctl, seq);   // beside this machine's search, never ahead of it
  try {
    const r = await apiFetch("api/search?" + params(f), { cache: "no-store", signal: ctl.signal }, { tries: 1 });
    const d = await r.json().catch(() => ({}));
    if (seq !== se.seq) return;
    if (!r.ok) throw d.error ? new Error(d.error) : Object.assign(new Error("the server answered " + r.status), { status: r.status });
    se.local = d;
    if (d.archived) askArchive("", f, ctl, seq);
    se.data = merged(); se.shown = PAGE; se.msg = null;
  } catch (e) {
    if (seq !== se.seq || (e && e.name === "AbortError")) return;
    se.error = { status: e && e.status, detail: e && e.message ? e.message : String(e) };
    se.msg = null;
  }
  if (!se.farLeft && !se.pending) se.ctl = null;
  render();
}

/* the retired chats' part of the search f, on `host` ("": this machine): asked once that machine's own results are in, so it delays none */
async function askArchive(host, f, ctl, seq) {
  se.pending++;
  const url = "api/search?" + params(f) + "&archive=1", opts = /** @type {RequestInit} */ ({ cache: "no-store", signal: ctl.signal });
  let got = null;
  try {
    const r = await (host ? fetch(SalaHost.on(url, host), opts) : apiFetch(url, opts, { tries: 1 }));
    if (r.ok) got = await r.json();
  } catch { /* said below */ }
  if (seq !== se.seq || ctl.signal.aborted) return;
  se.pending--;
  se.arch.set(host, got && got.archive === true ? got : null);
  if (se.local) { se.data = merged(); render(); }
  if (se.local && !se.farLeft && !se.pending && se.ctl === ctl) se.ctl = null;
}

/* other machines' chats, each asked through this server (?host=) and drawn as it answers; one that is slow or down is named
   under the summary and holds nothing back */
async function runFar(f, ctl, seq) {
  se.farLeft = 0;
  if (!document.querySelector('meta[name="sala-forward"]')) return;   // forwarding off: nothing to ask
  se.farLeft = 1;
  let hosts = [];
  try {
    const r = await fetch("api/peers", { cache: "no-store", signal: ctl.signal });
    if (r.ok) hosts = ((await r.json()).peers || []).filter((p) => p.chat).map((p) => String(p.name));   // only those this server forwards to
  } catch { /* this machine's search stands alone */ }
  await Promise.all(hosts.map(async (host) => {
    let got = null;
    try {
      const r = await fetch(SalaHost.on("api/search?" + params(f), host), { cache: "no-store", signal: ctl.signal });
      if (r.ok) got = await r.json();
    } catch { /* named below */ }
    if (seq !== se.seq || ctl.signal.aborted) return;
    se.far.set(host, got);
    if (got && got.archived) askArchive(host, f, ctl, seq);
    if (se.local) { se.data = merged(); render(); }
  }));
  if (seq !== se.seq) return;
  se.farLeft = 0;
  if (se.local && !se.pending && se.ctl === ctl) se.ctl = null;
}

/* this machine's answer with the others' results and the retired chats' in it, newest first. A message two machines hold (the same
   conversation id and entry) is listed once: this machine's */
function merged() {
  const d = structuredClone(se.local);
  Object.assign(d, { failed: [], archivePending: se.pending > 0, archiveTimedOut: false, archiveFailed: false });
  const key = (h) => (h.session && h.uuid ? h.session + "\n" + h.uuid : "");
  const seen = new Set(d.results.map(key));
  const add = (got) => {
    for (const h of got.results) {
      if (!key(h) || !seen.has(key(h))) { d.results.push(h); continue; }
      got.matches--;
      const agents = h.sub ? "sub" : h.role;
      if (got.counts.agents[agents]) got.counts.agents[agents]--;
      if (got.counts.content[h.kind]) got.counts.content[h.kind]--;
    }
    for (const h of got.results) seen.add(key(h));
    d.matches += got.matches;
    d.capped = d.capped || got.capped;
    for (const g of ["agents", "content"]) for (const k of Object.keys(d.counts[g])) d.counts[g][k] += got.counts[g][k] || 0;
  };
  const archive = (host) => {
    const got = se.arch.get(host);
    if (got === undefined) return;
    if (!got) { d.archiveFailed = true; return; }
    d.archiveTimedOut = d.archiveTimedOut || got.timedOut;
    add(structuredClone(got));
  };
  archive("");
  for (const [host, far] of se.far) {
    if (!far || !Array.isArray(far.results)) { d.failed.push(host); continue; }
    d.timedOut = d.timedOut || far.timedOut;
    add(structuredClone(far));
    archive(host);
  }
  d.results.sort((a, b) => b.ts - a.ts);
  d.results.length = Math.min(d.results.length, d.cap);
  d.shown = d.results.length;
  d.capped = d.capped || d.matches > d.shown;
  return d;
}

/* a filter changed on the page: the address follows (in place) and the search runs again */
function rerun() {
  const f = readForm();
  if (f.hours === "dates" && !f.from) return;      // no From yet: nothing to search, the address keeps the last search
  replaceHash(hashOf(f));
  run(f);
}

/* Enter in the page's own box: the query changes, the filters stay; the address follows in place, as for a filter. Empty: nothing, as in the sidebar's box */
function rerunQuery() {
  const q = $in("#shell-se-query").value.trim().slice(0, 200);
  if (!q) return;
  $in("#shell-se-query").value = q;   // trimmed, as the address will have it
  const f = { ...readForm(), q };
  if (f.hours === "dates" && !f.from) return;
  bd.q = null;                  // Enter asks the board again too
  replaceHash(hashOf(f));
  const side = document.getElementById("side-q");
  if (side && document.activeElement !== side) side.value = q;   // the sidebar's box follows
  run(f);
}

/* ---------- the board's search ---------- */
const boardAt = () => SalaAddress.board.base();   // the board's address when it is on this page's origin, else null (then no call is made)

/* ask the board for q, unless its answer (or its request) for q is already held */
async function loadBoard(q) {
  if (bd.q === q) return;
  if (bd.ctl) bd.ctl.abort();
  const base = boardAt();
  Object.assign(bd, { q, data: null, error: null, ctl: null, shown: PAGE });
  if (!base || q.length < BOARD_MIN_CHARS) return;
  const ctl = bd.ctl = new AbortController();
  const late = setTimeout(() => ctl.abort(), BOARD_WAIT_MS);
  let data = null, error = null;
  try {
    const r = await fetch(base.origin + "/search.json?" + new URLSearchParams({ q, limit: BOARD_LIMIT }), { cache: "no-store", signal: ctl.signal });
    if (!r.ok) error = { status: r.status };
    else {
      const d = await r.json();
      if (!d || !Array.isArray(d.results) || !Number.isFinite(d.total)) error = {};
      else {
        const results = d.results.filter((x) => x && typeof x === "object").sort((a, b) => (Number(b.updated) || 0) - (Number(a.updated) || 0));
        const names = (list) => (Array.isArray(list) ? list.map(String) : []);
        data = { results, total: d.total, missing: names(d.missing), building: names(d.building), problem: String(d.problem || "") };
      }
    }
  } catch { error = {}; }
  clearTimeout(late);
  if (bd.ctl !== ctl) return;   // a newer query, or the page was left
  Object.assign(bd, { data, error, ctl: null });
  render();
}

/* a result's href as an address to follow: a full https:// one (a session's may be), or a relative one on the board's origin; else null
   (no link: every other scheme, and a protocol-relative string) */
function boardHref(href) {
  const base = boardAt();
  if (!base || typeof href !== "string" || !href) return null;
  if (/^https:\/\//i.test(href)) { try { return new URL(href).href; } catch { return null; } }
  if (/^\s*(?:[a-z][a-z0-9+.-]*:|[/\\]{2})/i.test(href)) return null;
  try {
    const u = new URL(href, base.origin + "/");
    return u.origin === base.origin ? u.href : null;
  } catch { return null; }
}

/* text as nodes, the words api/search returned in <mark> */
function markNodes(text) {
  const words = ((se.data && se.data.words) || []).filter(Boolean).map((w) => String(w).replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  if (!words.length) return [document.createTextNode(text)];
  return String(text).split(new RegExp("(" + words.join("|") + ")", "i" + "g")).map((part, i) => (i % 2 ? el("mark", { text: part }) : document.createTextNode(part)));
}

const boardTime = zoneFormat("en-US", { month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
function boardWhen(epoch) {
  const d = new Date(Number(epoch) * 1000);
  if (!Number(epoch) || Number.isNaN(d.getTime())) return "";
  const p = Object.fromEntries(boardTime.formatToParts(d).map((x) => [x.type, x.value]));
  return `${p.month}-${p.day} ${p.hour}:${p.minute}`;
}

function boardRow(h) {
  const kind = String(h.kind || ""), board = String(h.board || "");
  const meta = el("div", { class: "se-meta" },
    el("span", { class: "se-t", text: boardWhen(h.updated) }),
    el("span", { class: "se-name", text: (kind === "item" || kind === "history") && h.id ? board + "#" + h.id : board }),
    el("span", { class: "se-role unknown", text: BOARD_KIND[kind] ? tl(BOARD_KIND[kind]) : kind }),
    BOARD_STATE[h.state] ? el("span", { class: "se-gone", text: tl(BOARD_STATE[h.state]) }) : null);
  const title = el("div", { class: "se-title" }, ...markNodes(String(h.title || "")));
  const line = h.line ? el("div", { class: "se-x" }, ...markNodes(String(h.line))) : "";   // none when only the title matched
  const href = boardHref(h.href);
  const li = el("li", { class: "se-hit" + (href ? " open" : "") });
  if (href) li.append(el("a", { class: "se-link", href }, meta, title, line));
  else li.append(meta, title, line);
  return li;
}

/* a group's "show more": under All it opens the group's own scope, in the scope it adds the next page */
function drawMore(button, total, rows, scope) {
  const left = total - rows;
  button.hidden = left <= 0;
  if (left > 0) button.textContent = tl("srch.more", { n: num(scope === "all" ? left : Math.min(PAGE, left)) });
}

function renderBoard(scope) {
  const status = $in("#se-board-status"), list = $in("#se-board-hits"), more = $in("#se-board-more");
  const say = (...lines) => status.replaceChildren(...lines.filter(Boolean).map((text) => el("div", { text })));
  const d = bd.data;
  status.className = "se-summary" + (bd.error ? " error" : "");
  list.replaceChildren(); more.hidden = true;
  if (!bd.q) { say(); return; }
  if (bd.q.length < BOARD_MIN_CHARS) { say(tl("srch.board.short")); return; }
  if (bd.error) { say(tl("srch.board.unavailable"), bd.error.status === 401 ? tl("v3.board.signin") : ""); return; }
  if (!d) { say(tl("srch.msg.searching")); return; }
  if (BOARD_PROBLEM[d.problem]) { say(tl(BOARD_PROBLEM[d.problem])); return; }
  const rows = d.results.slice(0, scope === "all" ? TOP : bd.shown).map(boardRow);
  list.replaceChildren(...rows);
  say(d.missing.length ? tl("srch.board.missing", { list: d.missing.join(", ") }) : "",
    d.building.length ? tl("srch.board.building", { list: d.building.join(", ") }) : "",
    scope !== "all" && d.total > d.results.length ? tl("srch.board.capped", { shown: num(d.results.length), matches: num(d.total) }) : "",
    !d.results.length && !d.missing.length ? tl("srch.none") : "");
  drawMore(more, d.results.length, rows.length, scope);
}

/* which groups, chips and filters show: with no board on this origin the page is the chat's search alone, with the link to the board's */
function layout() {
  const on = !!boardAt(), scope = on ? se.in : "chat";
  $in("#se-scope").hidden = !on;
  for (const c of document.querySelectorAll("#search-pane #se-scope [data-in]")) c.setAttribute("aria-pressed", String(c.dataset.in === scope));
  $in("#se-filters").hidden = scope !== "chat";
  $in("#se-chat").hidden = scope === "board";
  $in("#se-chat-head").hidden = !on;
  $in("#se-board").hidden = scope === "chat";
  const link = document.getElementById("v3-board"), at = link && (link.dataset.at || link.getAttribute("href")), q = se.ran ? se.ran.q : "";
  let to = "";
  if (!on && at && q) {
    try { to = new URL(at, location.href).origin + "/sessions/search?" + new URLSearchParams({ q }); } catch { to = ""; }
  }
  $in("#se-elsewhere").hidden = !to;
  if (to) $in("#se-board-link").href = to;
  return scope;
}

function setScope(scope) {
  se.in = scope;
  if (se.ran) { se.ran = { ...se.ran, in: scope }; replaceHash(hashOf(se.ran)); }
  render();
}

/* ---------- drawing ---------- */
function say(text, cls) {
  const s = $in("#se-summary");
  s.className = "se-summary" + (cls ? " " + cls : "");
  s.textContent = text;
}

/* a snippet's parts as text nodes, the matched words in <mark> */
function snippetNodes(parts) {
  return parts.map(([text, hit]) => (hit ? el("mark", { text }) : document.createTextNode(text)));
}

function hitRow(h) {
  const name = h.host ? `${h.name}@${h.host}` : h.name;   // the id a row of another machine goes by (address.js)
  const retired = h.retired === true;   // a retired session's chat: its read-only view, at the conversation it was found in
  const live = !retired && state.byName.has(name);
  const kind = (h.kind === "tools" && h.tool ? tl(KIND_WORD.tools) + " · " + h.tool : KIND_WORD[h.kind] ? tl(KIND_WORD[h.kind]) : h.kind);
  const meta = el("div", { class: "se-meta" },
    el("span", { class: "se-t", title: h.at || null, text: h.when || "" }),
    el("span", { class: "se-name", text: h.name }),
    h.host ? el("span", { class: "hosttag", text: SalaHost.tag(h.host) }) : null,
    retired ? el("span", { class: "se-gone", text: tl("srch.hit.retired") }) : el("span", { class: "se-role " + h.role, text: ROLE_WORD[h.role] ? tl(ROLE_WORD[h.role]) : h.role }),
    h.sub ? el("span", { class: "se-sub", text: tl("srch.hit.sub") }) : null,
    live || retired ? null : el("span", { class: "se-gone", text: tl("srch.hit.gone") }),
    el("span", { class: "se-kind", text: kind }));
  const body = el("div", { class: "se-x" + (h.kind === "tools" ? " code" : "") }, ...snippetNodes(h.snippet));
  const li = el("li", { class: "se-hit" + (live || retired ? " open" : ""), "data-agent": h.host ? `${h.agent}@${h.host}` : h.agent });
  if (retired) {
    const to = encodeURIComponent(h.agent);
    const a = el("a", { class: "se-link", href: viewHref("#s=" + to, "s/" + to), title: tl("srch.hit.openRetired", { name }) }, meta, body);
    a.addEventListener("click", (e) => {
      if (e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
      e.preventDefault();
      openRetired(h.agent, h.session, h.host);
    });
    li.append(a);
    return li;
  }
  if (!live) { li.append(meta, body); return li; }
  const a = el("a", { class: "se-link", href: viewHref("#s=" + encodeURIComponent(name), "s/" + encodeURIComponent(name)), title: tl("srch.hit.open", { name }) }, meta, body);
  a.addEventListener("click", (e) => {
    if (e.button !== 0 || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
    e.preventDefault();
    // the server says where in the agent's chat the entry is (pos, target): its own line, or for a subagent's entry the Agent/Task call
    // that started the subagent; an older server sends neither, and a subagent's entry then opens the chat at its end
    const target = h.target !== undefined ? h.target : (h.sub ? "" : h.uuid);
    // a line the chat session sent (`sent`) is in its chat view alone, at no transcript line: opened there, paged back to until it is in the thread
    openAt(name, target, { pos: Number.isInteger(h.pos) ? h.pos : null, session: h.session, chat: !!h.sent, answer: !!h.sent });
  });
  li.append(a);
  return li;
}

/* the number beside each box: what it adds (the server counts every box whatever is ticked) */
function drawCounts() {
  const c = se.data && se.data.counts;
  for (const b of BOXES) {
    const n = c ? (c.agents[b] !== undefined ? c.agents[b] : c.content[b]) : undefined;
    $in("#se-" + b).parentElement.querySelector("small").textContent = n === undefined ? "" : "(" + num(n) + ")";
  }
}

function summaryLine(d) {
  const from = se.ran.hours === "dates" ? d.fromText : PRESET_WORD[se.ran.hours] ? tl(PRESET_WORD[se.ran.hours]) : tl("srch.preset.hours", { n: se.ran.hours });
  const range = tl("srch.range", { from, to: d.toText });
  const secs = d.elapsedMs < 950 ? (d.elapsedMs / 1000).toFixed(1) : String(Math.round(d.elapsedMs / 100) / 10);
  const n = d.matches;
  return tl("srch.summary", { n, count: num(n), q: se.ran.q, range, secs });
}

/* what a search that found nothing can say: which unticked box has matches */
function emptyHint(d) {
  const off = [];
  const names = { front: tl("ui.se.front"), back: tl("ui.se.back"), sub: tl("ui.se.sub"), unknown: tl("ui.se.unknown"),
                  messages: tl("ui.se.messages"), tools: tl("ui.se.tools"), output: tl("ui.se.output"), thinking: tl("ui.se.thinking") };
  for (const b of BOXES) {
    const n = b in d.counts.agents ? d.counts.agents[b] : d.counts.content[b];
    if (!se.ran.boxes[b] && n > 0) off.push(`${names[b]} (${num(n)})`);
  }
  return off.length ? " " + tl("srch.hint.more", { list: off.join(", ") }) : "";
}

function render() {
  const scope = layout();
  if (scope !== "chat") renderBoard(scope);
  renderChat(scope);
}

function renderChat(scope) {
  const sum = $in("#se-summary"), list = $in("#se-hits"), more = $in("#shell-se-more");
  drawCounts();
  $in("#se-think-note").hidden = !$in("#se-thinking").checked;
  const d = se.data;
  const range = se.ran && PRESET_WORD[se.ran.hours] ? tl(PRESET_WORD[se.ran.hours]) : d ? tl("srch.range", { from: d.fromText, to: d.toText }) : "";
  $in("#se-chat-range").textContent = range;
  sum.hidden = false;
  if (!d) {
    list.replaceChildren(); more.hidden = true;
    if (se.error) say(errText(se.error), "error");
    else if (se.msg) say(tl(se.msg.key), se.msg.cls);
    return;
  }
  sum.className = "se-summary";
  sum.replaceChildren(summaryLine(d));
  if (!d.matches && !d.archivePending) sum.append(" " + tl("srch.none") + (scope === "all" ? "" : emptyHint(d)));
  if (d.capped) sum.append(el("div", { class: "se-warn", text: tl("srch.capped", { shown: num(d.shown), matches: num(d.matches) }) }));
  if (d.timedOut) sum.append(el("div", { class: "se-warn", text: tl("srch.timedOut", { secs: num(d.deadlineS) }) }));
  if (d.failed.length) sum.append(el("div", { class: "se-warn", text: tl("srch.host.failed", { list: d.failed.join(", ") }) }));
  if (d.archivePending) sum.append(el("div", { class: "se-note", text: tl("srch.archive.pending") }));
  if (d.archiveTimedOut) sum.append(el("div", { class: "se-warn", text: tl("srch.archive.timedOut", { secs: num(d.deadlineS) }) }));
  if (d.archiveFailed) sum.append(el("div", { class: "se-warn", text: tl("srch.archive.failed") }));
  sum.hidden = scope === "all" && d.matches > 0 && !d.timedOut && !d.failed.length && !d.archivePending && !d.archiveTimedOut && !d.archiveFailed;   // All: the heading says the range; the count line is the Chat scope's
  const rows = d.results.slice(0, scope === "all" ? TOP : se.shown).map(hitRow);
  list.replaceChildren(...rows);
  drawMore(more, d.results.length, rows.length, scope);
}

/* ---------- the filters ---------- */
function setRange(h) {
  se.hours = h;
  for (const c of document.querySelectorAll("#search-pane #se-range .se-chip")) c.setAttribute("aria-pressed", String(c.dataset.hours === h));
  $in("#se-dates").hidden = h !== "dates";
  if (h === "dates") $in("#se-zone").textContent = zone.label ? tl("srch.inZone", { zone: zone.label }) : "";
}

let bound = false;
function bind() {
  if (bound) return;
  bound = true;
  $in("#shell-se-form").addEventListener("submit", (e) => e.preventDefault());
  $in("#shell-se-query").addEventListener("keydown", (e) => {
    if (e.key !== "Enter" || e.isComposing) return;
    e.preventDefault();
    rerunQuery();
  });
  for (const c of document.querySelectorAll("#search-pane #se-range .se-chip")) {
    c.addEventListener("click", () => { setRange(c.dataset.hours); rerun(); });
  }
  for (const id of ["#se-from", "#se-to"]) $in(id).addEventListener("change", () => { if (se.hours === "dates") rerun(); });
  for (const b of BOXES) $in("#se-" + b).addEventListener("change", () => { $in("#se-think-note").hidden = !$in("#se-thinking").checked; rerun(); });
  for (const c of document.querySelectorAll("#search-pane #se-scope [data-in]")) c.addEventListener("click", () => setScope(c.dataset.in));
  $in("#shell-se-more").addEventListener("click", () => { if (layout() === "all") setScope("chat"); else { se.shown += PAGE; render(); } });
  $in("#se-board-more").addEventListener("click", () => { if (se.in === "all") setScope("board"); else { bd.shown += PAGE; render(); } });
}

/* the page is shown for the address h: the same search as the last one is drawn from memory (Back from a result's chat), any other runs */
function show(h) {
  bind();
  const f = parse(h);
  fillForm(f);
  if (keyOf(f) === se.hash && (se.data || se.error || se.ctl)) { se.ran = f; loadBoard(f.q); render(); return; }
  run(f);
}
/* the language changed: the page is worded again from the answer it holds (no new search); the typed query and filters are not touched */
SalaI18n.onChange(() => { if (bound) { setRange(se.hours); render(); } });
function hide() {
  if (se.ctl) { se.ctl.abort(); se.ctl = null; se.hash = ""; }   // a search cut short is not kept: the page asks again when it comes back
  if (bd.ctl) { bd.ctl.abort(); bd.ctl = null; bd.q = null; }
}
/* Enter in the sidebar's box: the address of the results page with the box's defaults ("" for a blank box) */
function boxHash(q) {
  q = q.trim().slice(0, 200);
  return q ? hashOf(fresh(q)) : "";
}
/* ... and that page opened in this tab (app.js opens it in a new tab where it can, and falls back to this) */
function fromBox(q) {
  const h = boxHash(q);
  if (!h) return false;
  go(h);
  return true;
}
// the search shown, run again; nothing before a first one
async function reload() { if (!se.ran) return; bd.q = null; await run(se.ran); }
return { show, hide, reload, boxHash, fromBox };
})();
