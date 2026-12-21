"use strict";
/* The Jobs page (/jobs; #jobs-pane in index.html, jobs.css): every recurring job of both machines in ONE table, one job a row. It writes nothing of its
   own but the switch: the list is api/jobs (jobs.py: this machine from the Schedules reading, the other over ssh, read only) and the on/off switch is
   POST api/jobs/<job>/switch, the same `sala job on|off` the command line runs. Columns: a big arrow that opens the row, the on/off switch, Job (the
   job's own one-line description in bold, its name small under it; the name alone when the unit has no description), Schedule (in words) and Last
   result. An open row holds the machine, the lane, the last and the next run, the job's last five runs (api/schedules/<job>/runs, this machine's jobs
   only: time, length, result, and the line of what the run processed when the run record has one) and an "All runs" link to the job's own page
   (/jobs/<name>, #job=<name>): the same pane, the job's facts and every run in the record, a table at a desktop width and a card a run at a phone's. The list order is fixed: the off jobs first, then by name; the chips above the table filter by machine.
   A column's name is a button: a click opens a short explanation of the column, a second click, a press elsewhere or Escape shuts it, and hover or focus
   alone never open it (so the table has no (?) icons). The table and the phone's list are both drawn; jobs.css shows one of them by the page's OWN width
   (a container query on #jobs-pane, never the window's): the table down to 480 px, under that a list of one line a job (the description; a tap shows
   the name and the All runs link). Every text is set as a text node, never as HTML.
   A crontab line is a row too (kind "cron"): it has no switch and keeps no run record, so its switch place and its open row say so in words, and the row has no runs.
   An open row and the job's page also hold, only when the job has them, its category (X-Project=), flags, failure flow and lane note; the reason behind a
   flag or a failure flow opens on a click, like a column's explanation.
   `el`, `apiFetch`, `tl`, `laneLabel`, `explainPlace`, `expEl` and `scheduleWords` come from app.js, shared.js, i18n.js and schedules-words.js (used at call time).
   Everything else stays in this closure. */
const jobsPage = (() => {
const jb = { job: null, data: null, error: null, filter: "all", open: new Set(), runs: new Map(), busy: new Set(), swErr: new Map(), named: new Set(), seq: 0, tries: 0, timer: 0, bound: false, active: false };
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
/* a job that is on but held back by a start condition on this machine (the row's `held`, read from systemd) says so in the result place, whatever its last run was */
const resultKey = (r) => (r.held && r.state === "on" ? "held" : r.last && r.last.result ? (Object.hasOwn(RESULT_WORD, r.last.result) ? r.last.result : "unknown") : "none");
const resultWord = (k) => (k === "none" ? tl("jobs.res.none") : k === "held" ? tl("jobs.res.held") : tl(RESULT_WORD[k]));
/* the other machines that run the same job name right now (their row is on and not held): the only ground for saying a held job runs elsewhere */
const elsewhere = (r) => (jb.data ? jb.data.jobs.filter((x) => x.name === r.name && x.machine !== r.machine && x.state === "on" && !x.held).map((x) => x.machine) : []);
const elsewhereKv = (r) => (r.held && r.state === "on" && elsewhere(r).length ? [kv(tl("jobs.f.elsewhere"), el("span", { class: "jb-mach", text: elsewhere(r).join(", ") }))] : []);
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
const TIPS = "#jobs-pane .jb-th, #jobs-pane .jb-flagb";
const openTips = () => [...document.querySelectorAll(TIPS + '[aria-expanded="true"]')];
function tip(btn, on) {
  const pop = document.getElementById(btn.getAttribute("aria-controls"));
  if (!pop) return;
  pop.hidden = !on;
  btn.setAttribute("aria-expanded", String(on));
  if (on && typeof explainPlace === "function") explainPlace(pop);
}

/* ---------- a job's flags and failure flow (moved from the old Schedules tab) ---------- */
const FLAG_KEYS = { failed: "app.ns.sw.failed", "no-service": "sch.flag.noService", "not-git": "sch.flag.notGit", "git-differs": "sch.flag.gitDiffers", "no-lane": "sch.flag.noLane", "bad-lane": "sch.flag.badLane", "no-project": "sch.flag.noProject", cron: "sch.flag.cron" };
const flagWord = (code) => (Object.hasOwn(FLAG_KEYS, code) ? tl(FLAG_KEYS[code]) : code);
const FLOW_CAUSES = { system: "sch.flow.cause.system", type: "sch.flow.cause.type", table: "sch.flow.cause.table", watch: "sch.flow.cause.watch" };
/* what happens when the job fails: the default, the default with no second run (the reason behind it opens on a click: the file's own, in Korean when it has
   one, or the page's words for a `cause`), or no failure alert at all */
function flowNode(f) {
  const key = !f.alert ? "sch.flow.noAlert" : f.retry ? "sch.flow.default" : "sch.flow.noRetry";
  const line = el("span", {}, el("span", { text: tl(key) }));
  const why = f.alert && !f.retry && ((SalaI18n.lang === "ko" && f.why_ko) || f.why);
  const cause = f.alert && !f.retry && FLOW_CAUSES[f.cause];
  if (cause) line.append(" ", expEl(cause));
  else if (why) line.append(" ", expEl(["sch.flow.why", { why }]));
  return line;
}
/* a flag: its word is a button whose click opens the reason (the flag's own text), as a column's name does */
let popN = 0;
function flagNode(f) {
  const pop = "jb-flag-" + ++popN;
  return el("span", { class: "jb-exp jb-flag" },
    el("button", { type: "button", class: "jb-flagb", "aria-expanded": "false", "aria-controls": pop, text: flagWord(f.code) }),
    el("span", { class: "exp-pop jb-pop", id: pop, role: "note", hidden: true }, el("span", { text: f.text || flagWord(f.code) })));
}
/* the rows a job's open row and page add to its facts: each only when the job has it */
function factsKv(r) {
  const out = [];
  if (r.owner) out.push(kv(tl("ui.sc.category"), r.owner));
  if (Array.isArray(r.flags) && r.flags.length) out.push(kv(tl("ui.sc.flags"), el("span", { class: "jb-flags" }, ...r.flags.map(flagNode))));
  if (r.flow) out.push(kv(tl("jobs.f.flow"), flowNode(r.flow)));
  if (r.lane_note) out.push(kv(tl("jobs.f.laneNote"), r.lane_note));
  return out;
}
const isCron = (r) => r.kind === "cron";

/* ---------- the switch ---------- */
function switchEl(r) {
  const on = r.state === "on", k = keyOf(r);
  const b = el("button", { type: "button", class: "jb-sw", role: "switch", "aria-checked": String(on), "aria-label": r.name, "data-sw": k, disabled: jb.busy.has(k) || !r.switchable }, el("span", { class: "jb-knob" }));
  b.addEventListener("click", (e) => { e.stopPropagation(); flip(r); });
  return b;
}
function switchCell(r) {
  if (isCron(r)) return el("div", { class: "jb-swcol" }, el("div", { class: "jb-swnote jb-swcron", text: tl("jobs.sw.cron") }));   // no switch that does nothing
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
  return r.lane ? el("span", { class: "jb-lane", text: r.lane === "none" ? tl("jobs.lane.none") : laneLabel(r.lane) }) : el("span", { class: "jb-muted", text: tl("ov.row.notSet") });
}
/* a run's length in everyday words: "36 s", "2 min 5 s", "1 h 4 min"; a run whose end is not known has none */
function lengthWords(sec) {
  if (typeof sec !== "number" || !(sec >= 0)) return "—";
  const t = Math.round(sec), h = Math.floor(t / 3600), m = Math.floor((t % 3600) / 60), n = t % 60;
  if (h) return tl("jobs.len.h", { h, m });
  return m ? tl("jobs.len.m", { m, s: n }) : tl("jobs.len.s", { n: t });
}
const runKey = (x) => (Object.hasOwn(RESULT_WORD, x.result) ? x.result : "unknown");
/* what the run processed: the record's own `summary` line, shown only when the record has one (the journal's last line, for a job with no record, is not it) */
const processed = (x) => (x.source === "logs" ? "" : x.summary || "");
const whyFailed = (x) => (x.reason ? tl("sch.hist.why", { why: x.reason }) : "");
function runResult(x) {
  const k = runKey(x);
  return el("span", { class: "jb-res jb-res-" + k, text: tl(RESULT_WORD[k]) });
}
function runTable(list) {
  return el("table", { class: "jb-rt" }, el("thead", {}, el("tr", {}, ...["jobs.runs.time", "jobs.runs.length", "jobs.runs.result", "jobs.runs.summary"].map((x) => el("th", { text: tl(x) })))),
    el("tbody", {}, ...list.map((x) => el("tr", { class: runKey(x) === "failed" ? "jb-fail" : "" }, el("td", { class: "jb-nw", text: x.start ? scheduleWords.time(x.start) : "—" }),
      el("td", { class: "jb-nw", text: lengthWords(x.seconds) }), el("td", {}, runResult(x)),
      el("td", {}, processed(x) ? el("div", { class: "jb-sum", text: processed(x) }) : null, whyFailed(x) ? el("div", { class: "jb-why", text: whyFailed(x) }) : null)))));
}
/* the phone's form of a job's runs: a card a run, the time and the result on top, then the length, what it processed and why it failed */
function runCards(list) {
  return el("div", { class: "jb-rcards" }, ...list.map((x) => el("div", { class: "jb-rcard" + (runKey(x) === "failed" ? " jb-fail" : "") },
    el("div", { class: "jb-rtop" }, el("span", { class: "jb-rtime", text: x.start ? scheduleWords.time(x.start) : "—" }), runResult(x)),
    el("div", { class: "jb-rlen", text: tl("jobs.runs.length") + ": " + lengthWords(x.seconds) }),
    processed(x) ? el("div", { class: "jb-sum", text: processed(x) }) : null, whyFailed(x) ? el("div", { class: "jb-why", text: whyFailed(x) }) : null)));
}
/* the state line of a job's runs while they load, or the reason there are none: a node to show in place of the runs, else null */
function runsState(r) {
  if (isCron(r)) return el("div", { class: "jb-k", text: tl("jobs.runs.cron") });
  if (r.machine !== local()) return el("div", { class: "jb-k", text: tl("jobs.runs.other") });
  const h = jb.runs.get(keyOf(r));
  if (!h || h.state === "loading") return el("div", { class: "jb-k", text: tl("sch.hist.loading") });
  if (h.state === "error") return el("div", { class: "jb-k", text: tl("sch.hist.err", { error: h.err }) });
  return h.runs.length ? null : el("div", { class: "jb-k", text: tl("jobs.runs.none") });
}
function runsBox(r) {
  const box = el("div", { class: "jb-runs" }), state = runsState(r);
  if (state) return box.append(state) || box;
  box.append(el("div", { class: "jb-k", text: tl("jobs.runs.title", { n: RUNS_SHOWN }) }), runTable(jb.runs.get(keyOf(r)).runs.slice(0, RUNS_SHOWN)));
  return box;
}
/* the facts a row and a job's page share: the machine, then (a timer) its lane and the last and next run, then what the job has of category, flags, failure flow and lane note */
function baseKv(r) {
  const l = r.last || {};
  const timer = isCron(r) ? [] : [kv(tl("common.lane"), laneNode(r)), kv(tl("jobs.f.last"), l.when ? timeWords(l.when) : "—"), kv(tl("jobs.f.next"), r.state === "off" ? "—" : timeWords(r.next))];
  return [kv(tl("jobs.f.machine"), el("span", { class: "jb-mach", text: r.machine })), ...timer, ...factsKv(r), ...elsewhereKv(r)];
}
function openRow(r) {
  return el("tr", { class: "jb-xr", "data-open": keyOf(r) }, el("td", { colSpan: 5 }, el("div", { class: "jb-xin" },
    el("dl", { class: "jb-kv" }, ...baseKv(r)),
    runsBox(r), el("div", { class: "jb-all" }, allRunsLink(r)))));
}
async function loadRuns(r) {
  const k = keyOf(r);
  if (r.machine !== local() || isCron(r)) return;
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

/* ---------- a job's own page (#job=<name>): its facts and every run in the record ---------- */
function renderJob() {
  const page = $in("#jb-job"), name = jb.job;
  const rows = jb.data ? jb.data.jobs.filter((x) => x.name === name) : [];
  const r = (jb.jobOn && rows.find((x) => x.machine === jb.jobOn)) || rows.find((x) => x.machine === local()) || rows[0];   // the address names a machine, or (the older form) this machine's first
  const back = el("a", { class: "jb-back", href: (window.SalaAddress && SalaAddress.path("#jobs")) || "./", text: "← " + tl("jobs.back") });
  const reload = el("button", { type: "button", class: "jb-reload", text: tl("common.reload") });
  reload.addEventListener("click", () => { jb.error = null; jb.runs.clear(); load(true); });
  const head = el("div", { class: "jb-head" }, back, reload);
  if (!r) {
    page.replaceChildren(head, el("div", { class: jb.data ? "jb-empty" : "jb-line", role: "status", text: jb.data ? tl("jobs.job.missing") : jb.error ? tl("jobs.err", { error: jb.error }) : tl("ui.sc.reading") }));
    return;
  }
  const k = keyOf(r);
  if (r.machine === local() && !isCron(r) && !jb.runs.has(k)) loadRuns(r);
  const state = runsState(r), h = jb.runs.get(k), list = h && h.state === "ok" ? h.runs : [];
  page.replaceChildren(head, el("div", { class: "jb-jobhead" }, ...jobCell(r).map((n) => { n.classList.add("jb-jt"); return n; })),
    el("dl", { class: "jb-kv" }, ...baseKv(r).flatMap((n, i) => (i === (isCron(r) ? 0 : 1) ? [n, kv(tl("ui.sc.schedule"), scheduleWords.schedule({ plain: r.schedule || "", plain_parts: r.plain_parts }) || tl("sch.when.noSchedule"))] : [n]))),
    el("h3", { class: "jb-sub", text: tl("jobs.job.runs") }),
    state || el("div", { class: "jb-runs" }, el("div", { class: "jb-k", text: tl("jobs.job.count", { n: list.length }) }),
      el("div", { class: "jb-rwide" }, runTable(list)), el("div", { class: "jb-rnarrow" }, runCards(list))));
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
function allRunsLink(r) {
  return el("a", { class: "jb-allrun", href: (window.SalaAddress && SalaAddress.path("#job=" + encodeURIComponent(r.name) + (r.machine === local() ? "" : "&on=" + encodeURIComponent(r.machine)))) || "./", text: tl(isCron(r) ? "jobs.details" : "jobs.all") + " →" });
}
function listRows(rows) {
  return rows.flatMap((r) => {
    const k = keyOf(r), d = describe(r), shown = jb.named.has(k);
    const line = el("button", { type: "button", class: "jb-pn", "aria-expanded": String(shown), text: d || r.name });
    line.addEventListener("click", () => { if (jb.named.has(k)) jb.named.delete(k); else jb.named.add(k); render(); });
    return [el("div", { class: "jb-pr" + (failed(r) ? " jb-fail" : ""), "data-key": k }, isCron(r) ? el("span", { class: "jb-swgap", "aria-hidden": "true" }) : switchEl(r), line, el("span", { class: "jb-prs" }, resultNode(r))),
      shown ? el("div", { class: "jb-pname" }, d ? el("div", { text: tl("jobs.name", { name: r.name }) }) : null, ...elsewhereKv(r).map((n) => el("dl", { class: "jb-kv" }, n)),
        ...(isCron(r) ? [el("div", { class: "jb-k", text: tl("jobs.sw.cron") })] : []), el("div", {}, allRunsLink(r)), r.machine === local() || isCron(r) ? null : el("div", { class: "jb-k", text: tl("jobs.runs.other") })) : null].filter(Boolean);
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
  const main = $in("#jb-main"), jobPage = $in("#jb-job");
  main.hidden = jb.job !== null;
  jobPage.hidden = jb.job === null;
  if (jb.job !== null) { renderJob(); return; }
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
  const NOTE = { unreachable: "jobs.mach.unreachable", unreadable: "jobs.mach.unreadable", off: "jobs.mach.off" };
  const bad = (jb.data.machines || []).filter((m) => Object.hasOwn(NOTE, m.state));
  const noSystem = (jb.data.machines || []).filter((m) => m.state === "ok" && m.system_read === false);   // that machine's system timers could not be read, so they are not in the table
  if (bad.length || noSystem.length || jb.error) {
    note.hidden = false;
    note.textContent = [...bad.map((m) => tl(NOTE[m.state], { machine: m.machine })), ...noSystem.map((m) => tl("jobs.mach.noSystem", { machine: m.machine })), jb.error ? tl("jobs.err", { error: jb.error }) : ""].filter(Boolean).join(" ");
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
function show(job = null, machine = "") { bind(); jb.active = true; jb.job = job; jb.jobOn = machine; if (job !== null) jb.runs.clear(); head(); render(); load(); }   // read again each time the page opens
function hide() { jb.active = false; jb.seq++; clearTimeout(jb.timer); for (const b of openTips()) tip(b, false); }
SalaI18n.onChange(() => { if (jb.bound) { head(); render(); } });
return { show, hide };
})();
