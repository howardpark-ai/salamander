"use strict";
/* The Jobs page (/jobs; #jobs-pane in index.html, jobs.css): every recurring job of both machines in ONE table, one job a row. It writes nothing of its
   own but the switch: the list is api/jobs (jobs.py: this machine from the Schedules reading, the other over ssh, read only) and the on/off switch is
   POST api/jobs/<job>/switch, the same `sala job on|off` the command line runs. Columns: a big arrow that opens the row, the on/off switch, Job (the
   job's own one-line description in bold, its name small under it; the name alone when the unit has no description), Schedule (in words) and Last
   result. An open row holds the machine, the lane, the last and the next run, the job's last five runs (api/schedules/<job>/runs, this machine's jobs
   only) and an "All runs" link: until the page of a job's runs exists (a later part of this page) the link goes to the Overview's Schedules tab, whose
   History button lists every run. The list order is fixed: the off jobs first, then by name; the chips above the table filter by machine.
   A column's name is a button: a click opens a short explanation of the column, a second click, a press elsewhere or Escape shuts it, and hover or focus
   alone never open it (so the table has no (?) icons). The table and the phone's list are both drawn; jobs.css shows one of them by the page's OWN width
   (a container query on #jobs-pane, never the window's): the table down to 480 px, under that a list of one line a job (the description; a tap shows
   the name). Every text is set as a text node, never as HTML.
   `el`, `apiFetch`, `tl`, `laneLabel`, `explainPlace` and `scheduleWords` come from app.js, shared.js and schedules-words.js (used at call time).
   Everything else stays in this closure. */
const jobsPage = (() => {
const jb = { data: null, error: null, filter: "all", open: new Set(), runs: new Map(), busy: new Set(), swErr: new Map(), named: new Set(), seq: 0, tries: 0, timer: 0, bound: false, active: false };
const $in = (sel) => document.querySelector("#jobs-pane " + sel);
const COLUMNS = [   // [id, name, why, what it reads]
  ["onoff", "jobs.col.onoff", "jobs.help.onoff", "jobs.reads.onoff"],
  ["job", "ui.sc.job", "jobs.help.job", "jobs.reads.job"],
  ["schedule", "ui.sc.schedule", "jobs.help.schedule", "jobs.reads.schedule"],
  ["result", "jobs.col.result", "jobs.help.result", "jobs.reads.result"],
];
const RESULT_WORD = { ok: "sch.hist.ok", failed: "sch.hist.failed", skipped: "sch.hist.skipped", unknown: "sch.hist.unknown" };
const RUNS_SHOWN = 5;
const FOLLOW_MS = 1500;
const FOLLOW_MAX = 40;
const keyOf = (r) => r.machine + "/" + r.name;
const local = () => (jb.data && jb.data.machines && jb.data.machines[0] ? jb.data.machines[0].machine : "");
const describe = (r) => scheduleWords.description({ summary: r.use || "", summary_ko: r.use_ko || "", name: r.name + ".timer" });
const resultKey = (r) => (r.last && r.last.result ? (Object.hasOwn(RESULT_WORD, r.last.result) ? r.last.result : "unknown") : "none");
const resultWord = (k) => (k === "none" ? tl("jobs.res.none") : tl(RESULT_WORD[k]));
const failed = (r) => resultKey(r) === "failed";
const timeWords = (when) => (when ? scheduleWords.time(typeof when === "string" ? { when } : when) : "—");

/* the rows in the page's fixed order, the off jobs first then by name, with the machine chip's filter applied */
function visible() {
  const rows = jb.data ? jb.data.jobs : [];
  return rows.filter((r) => jb.filter === "all" || r.machine === jb.filter)
    .sort((a, b) => (a.state === "off" ? 0 : 1) - (b.state === "off" ? 0 : 1) || (a.name < b.name ? -1 : a.name > b.name ? 1 : 0) || (a.machine < b.machine ? -1 : 1));
}

/* ---------- the column names and their click-only explanations ---------- */
function head() {
  const tr = el("tr", {}, el("th", { class: "jb-c-arrow", scope: "col" }, el("span", { class: "jb-sr", text: tl("jobs.col.open") })));
  for (const [id, name, why, reads] of COLUMNS) {
    const pop = "jb-help-" + id;
    tr.append(el("th", { class: "jb-c-" + id, scope: "col" }, el("span", { class: "jb-exp" },
      el("button", { type: "button", class: "jb-th", "aria-expanded": "false", "aria-controls": pop, text: tl(name) }),
      el("span", { class: "exp-pop jb-pop", id: pop, role: "note", hidden: true }, el("span", { text: tl(why) }), el("span", {}, el("b", { text: tl("jobs.reads") }), tl(reads))))));
  }
  $in("#jb-head").replaceChildren(tr);
}
const TIPS = "#jobs-pane .jb-th";
const openTips = () => [...document.querySelectorAll(TIPS + '[aria-expanded="true"]')];
function tip(btn, on) {
  const pop = document.getElementById(btn.getAttribute("aria-controls"));
  if (!pop) return;
  pop.hidden = !on;
  btn.setAttribute("aria-expanded", String(on));
  if (on && typeof explainPlace === "function") explainPlace(pop);
}

/* ---------- the switch ---------- */
function switchEl(r) {
  const on = r.state === "on", k = keyOf(r);
  const b = el("button", { type: "button", class: "jb-sw", role: "switch", "aria-checked": String(on), "aria-label": r.name, "data-sw": k, disabled: jb.busy.has(k) || !r.switchable }, el("span", { class: "jb-knob" }));
  b.addEventListener("click", (e) => { e.stopPropagation(); flip(r); });
  return b;
}
function switchCell(r) {
  const k = keyOf(r), note = jb.swErr.get(k);
  return el("div", { class: "jb-swcol" }, el("div", { class: "jb-swrow" }, switchEl(r), el("span", { class: "jb-swstate", text: tl(r.state === "on" ? "jobs.sw.on" : "jobs.sw.off") })),
    !r.switchable ? el("div", { class: "jb-swnote", text: tl("jobs.sw.readonly") }) : null, note ? el("div", { class: "jb-swnote jb-swerr", role: "alert", text: note }) : null);
}
async function flip(r) {
  const k = keyOf(r), to = r.state === "on" ? "off" : "on";
  if (jb.busy.has(k) || !r.switchable) return;
  jb.busy.add(k);
  jb.swErr.delete(k);
  render();
  try {
    const res = await fetch("api/jobs/" + encodeURIComponent(r.name) + "/switch", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ state: to }) });
    const d = await res.json().catch(() => null);
    if (!res.ok || !d || !d.ok) throw new Error((d && d.error) || tl("common.serverAnswered", { status: res.status }));
    // a reload may have replaced jb.data while the POST ran: set the state on the row of the current data (gone: nothing to set)
    const cur = jb.data && jb.data.jobs.find((x) => keyOf(x) === k);
    if (cur) { cur.state = to; if (to === "off") cur.next = null; }
  } catch (e) {
    jb.swErr.set(k, tl("jobs.sw.failed", { error: e && e.message ? e.message : String(e) }));
  }
  jb.busy.delete(k);
  render();
  if (!jb.swErr.has(k)) load();   // the next run of a job that was switched on is the server's to say
}

/* ---------- an open row ---------- */
function kv(label, ...kids) { return el("div", {}, el("dt", { text: label }), el("dd", {}, ...kids)); }
function laneNode(r) {
  return r.lane ? el("span", { class: "jb-lane", text: laneLabel(r.lane) }) : el("span", { class: "jb-muted", text: tl("ov.row.notSet") });
}
function runsBox(r) {
  const k = keyOf(r), box = el("div", { class: "jb-runs" });
  if (r.machine !== local()) return box.append(el("div", { class: "jb-k", text: tl("jobs.runs.other") })) || box;
  const h = jb.runs.get(k);
  if (!h || h.state === "loading") return box.append(el("div", { class: "jb-k", text: tl("sch.hist.loading") })) || box;
  if (h.state === "error") return box.append(el("div", { class: "jb-k", text: tl("sch.hist.err", { error: h.err }) })) || box;
  const list = h.runs.slice(0, RUNS_SHOWN);
  if (!list.length) return box.append(el("div", { class: "jb-k", text: tl("jobs.runs.none") })) || box;
  box.append(el("div", { class: "jb-k", text: tl("jobs.runs.title", { n: RUNS_SHOWN }) }),
    el("table", { class: "jb-rt" }, el("thead", {}, el("tr", {}, ...["jobs.runs.time", "jobs.runs.result", "jobs.runs.summary"].map((x) => el("th", { text: tl(x) })))),
      el("tbody", {}, ...list.map((x) => el("tr", {}, el("td", { class: "jb-nw", text: x.start ? scheduleWords.time(x.start) : "—" }),
        el("td", {}, el("span", { class: "jb-res jb-res-" + (Object.hasOwn(RESULT_WORD, x.result) ? x.result : "unknown"), text: tl(RESULT_WORD[Object.hasOwn(RESULT_WORD, x.result) ? x.result : "unknown"]) })),
        el("td", { text: x.summary || (x.reason ? tl("sch.hist.why", { why: x.reason }) : "") }))))));
  return box;
}
function openRow(r) {
  const l = r.last || {};
  return el("tr", { class: "jb-xr", "data-open": keyOf(r) }, el("td", { colSpan: 5 }, el("div", { class: "jb-xin" },
    el("dl", { class: "jb-kv" }, kv(tl("jobs.f.machine"), el("span", { class: "jb-mach", text: r.machine })), kv(tl("common.lane"), laneNode(r)),
      kv(tl("jobs.f.last"), l.when ? timeWords(l.when) : "—"), kv(tl("jobs.f.next"), r.state === "off" ? "—" : timeWords(r.next))),
    runsBox(r), el("div", { class: "jb-all" }, el("a", { class: "jb-allrun", href: (window.SalaAddress && SalaAddress.path("#schedules")) || "./", text: tl("jobs.all") + " →" })))));
}
async function loadRuns(r) {
  const k = keyOf(r);
  if (r.machine !== local()) return;
  jb.runs.set(k, { state: "loading", runs: [] });
  try {
    const res = await apiFetch("api/schedules/" + encodeURIComponent(r.name) + "/runs", { cache: "no-store" }, { tries: 2 });
    if (!res.ok) throw new Error(tl("common.serverAnswered", { status: res.status }));
    const d = await res.json();
    jb.runs.set(k, { state: "ok", runs: Array.isArray(d.runs) ? d.runs : [] });
  } catch (e) {
    jb.runs.set(k, { state: "error", err: e && e.message ? e.message : String(e), runs: [] });
  }
  if (jb.active) render();
}
function toggle(r) {
  const k = keyOf(r);
  if (jb.open.has(k)) jb.open.delete(k); else { jb.open.add(k); loadRuns(r); }
  render();
  const row = [...document.querySelectorAll("#jb-body .jb-row")].find((x) => x.dataset.key === k);
  if (row) row.querySelector(".jb-chev").focus({ preventScroll: true });
}

/* ---------- the table and the phone's list ---------- */
function resultNode(r) {
  const k = resultKey(r);
  return el("span", { class: "jb-res jb-res-" + k, text: resultWord(k) });
}
function jobCell(r) {
  const d = describe(r);
  return d ? [el("div", { class: "jb-ds", text: d }), el("div", { class: "jb-nm", text: r.name })] : [el("div", { class: "jb-ds", text: r.name })];
}
function tableRows(rows) {
  return rows.flatMap((r) => {
    const k = keyOf(r), open = jb.open.has(k);
    const chev = el("button", { type: "button", class: "jb-chev", "aria-expanded": String(open), "aria-label": tl("jobs.open", { name: r.name }), text: open ? "▾" : "▸" });
    chev.addEventListener("click", (e) => { e.stopPropagation(); toggle(r); });
    const tr = el("tr", { class: "jb-row" + (failed(r) ? " jb-fail" : "") + (open ? " jb-opened" : ""), "data-key": k },
      el("td", { class: "jb-c-arrow" }, chev), el("td", { class: "jb-c-onoff" }, switchCell(r)), el("td", { class: "jb-c-job" }, ...jobCell(r)),
      el("td", { class: "jb-c-schedule", text: scheduleWords.schedule({ plain: r.schedule || "", plain_parts: r.plain_parts }) || tl("sch.when.noSchedule") }),
      el("td", { class: "jb-c-result" }, resultNode(r)));
    tr.addEventListener("click", (e) => { if (!e.target.closest("a, button")) toggle(r); });
    return open ? [tr, openRow(r)] : [tr];
  });
}
function listRows(rows) {
  return rows.flatMap((r) => {
    const k = keyOf(r), d = describe(r), shown = jb.named.has(k);
    const line = el("button", { type: "button", class: "jb-pn", "aria-expanded": d ? String(shown) : null, text: d || r.name });
    if (d) line.addEventListener("click", () => { if (jb.named.has(k)) jb.named.delete(k); else jb.named.add(k); render(); });
    return [el("div", { class: "jb-pr" + (failed(r) ? " jb-fail" : ""), "data-key": k }, switchEl(r), line, el("span", { class: "jb-prs" }, resultNode(r))),
      d && shown ? el("div", { class: "jb-pname", text: tl("jobs.name", { name: r.name }) }) : null].filter(Boolean);
  });
}
function chips() {
  const rows = jb.data ? jb.data.jobs : [];
  const names = [...new Set(rows.map((r) => r.machine))].sort();
  const list = [["all", tl("jobs.chip.all", { n: rows.length })], ...names.map((m) => [m, m + " (" + rows.filter((r) => r.machine === m).length + ")"])];
  if (!list.some(([id]) => id === jb.filter)) jb.filter = "all";
  $in("#jb-chips").replaceChildren(...list.map(([id, text]) => {
    const b = el("button", { type: "button", class: "jb-chip", "data-f": id, "aria-pressed": String(jb.filter === id), text });
    b.addEventListener("click", () => { jb.filter = id; render(); });
    return b;
  }));
}
function render() {
  const note = $in("#jb-note"), line = $in("#jb-line"), empty = $in("#jb-empty");
  const body = $in("#jb-body"), list = $in("#jb-list");
  note.hidden = true;
  empty.hidden = true;
  if (!jb.data) {
    body.replaceChildren(); list.replaceChildren(); $in("#jb-chips").replaceChildren();
    line.textContent = jb.error ? "" : tl("ui.sc.reading");
    if (jb.error) { empty.hidden = false; empty.textContent = tl("jobs.err", { error: jb.error }); }
    return;
  }
  chips();
  const rows = visible();
  line.textContent = tl("jobs.count", { n: rows.length, total: jb.data.jobs.length });
  const bad = (jb.data.machines || []).filter((m) => m.state === "unreachable" || m.state === "unreadable");
  if (bad.length || jb.error) {
    note.hidden = false;
    note.textContent = [...bad.map((m) => tl(m.state === "unreachable" ? "jobs.mach.unreachable" : "jobs.mach.unreadable", { machine: m.machine })), jb.error ? tl("jobs.err", { error: jb.error }) : ""].filter(Boolean).join(" ");
  }
  body.replaceChildren(...tableRows(rows));
  list.replaceChildren(...listRows(rows));
  if (!rows.length) { empty.hidden = false; empty.textContent = tl("jobs.empty"); }
}

/* ---------- reading ---------- */
async function load(fresh = false, follow = false) {
  const seq = ++jb.seq;
  clearTimeout(jb.timer);
  if (!follow) jb.tries = 0;
  let again = false;
  try {
    const r = await apiFetch("api/jobs" + (fresh ? "?fresh=1" : ""), { cache: "no-store" }, { tries: 2 });
    const d = await r.json().catch(() => null);
    if (seq !== jb.seq) return;
    if (!r.ok || !d || !Array.isArray(d.jobs)) throw new Error(tl("common.serverAnswered", { status: r.status }));
    again = !!d.pending;   // the server has no reading of this machine yet: ask again a few times
    if (!d.pending || !jb.data) jb.data = d;
    jb.error = null;
  } catch (e) {
    if (seq !== jb.seq) return;
    jb.error = e && e.message ? e.message : String(e);   // the last answer, if any, stays on the page
  }
  if (jb.active) render();
  if (again && jb.active && jb.tries++ < FOLLOW_MAX) jb.timer = setTimeout(() => load(false, true), FOLLOW_MS);
}
function bind() {
  if (jb.bound) return;
  jb.bound = true;
  document.addEventListener("click", (e) => {
    if (!document.body.classList.contains("jobs-open")) return;
    const btn = e.target.closest ? e.target.closest(TIPS) : null;
    const inBox = e.target.closest ? e.target.closest("#jobs-pane .jb-pop") : null;
    for (const b of openTips()) if (b !== btn && !(inBox && inBox.id === b.getAttribute("aria-controls"))) tip(b, false);
    if (btn) { e.preventDefault(); tip(btn, btn.getAttribute("aria-expanded") !== "true"); }
  });
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || e.isComposing) return;
    const open = openTips();
    if (!open.length) return;
    for (const b of open) tip(b, false);
    open[0].focus(); e.preventDefault(); e.stopPropagation();
  }, true);
  $in("#jb-reload").addEventListener("click", () => { jb.error = null; load(true); });
}
function show() { bind(); jb.active = true; head(); render(); load(); }   // read again each time the page opens
function hide() { jb.active = false; jb.seq++; clearTimeout(jb.timer); for (const b of openTips()) tip(b, false); }
SalaI18n.onChange(() => { if (jb.bound) { head(); render(); } });
return { show, hide };
})();
