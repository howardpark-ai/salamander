"use strict";
/* The Jobs page (/jobs; #jobs-pane in index.html, jobs.css): every recurring job of the user's boards, whatever machine runs it (the page's scope is the boards, not a machine; a job both machines hold is ONE row: the switch is this machine's copy's, the copy that runs gives the next run, a failed result of either copy shows with its machine, a retry of either copy shows on the row, and the open row has the runs of each), one TABLE A CATEGORY SECTION (the groups of the
   owner's job-groups.tsv, in its order, each under a heading with its job count; "Other" last; one flat table when the owner set no groups), one job a row. It writes nothing of its
   own but the switch and run-now: the list is api/jobs (jobs.py: this machine from the schedules reading, the other over ssh) and the writes are
   POST api/jobs/<job>/switch and /run with the copy's machine, the same `sala job on|off|run` the command line runs, on that machine. A job on two machines
   has a switch and a run button a copy. A copy with no switch (a system-scope job) shows its switch at full weight and a click opens a note
   that it is switched where it runs. Switching off a safety job (the row's `safety`) asks once more first. Columns: a big arrow that opens the row, Status (the switch), Job (the
   job's own one-line description in bold, its name small under it; the name alone when the unit has no description), Schedule (in words), Machine and Latest
   result. An open row holds the machine, the board, the lane, the last and the next run, the job's last five runs (api/schedules/<job>/runs for this machine's copy,
   api/jobs/<job>/runs, read over ssh, for a copy on another machine; a job with two copies has both lists, each under its machine: time, length, result, and the line of what the run processed when the run record has one) and an "All runs" link to the job's own page
   (/jobs/<name>, #job=<name>): the same pane, the job's facts and every run in the record, a table at a desktop width and a card a run at a phone's. The
   default order is the off jobs first, then by name; the chips above filter by board. Above the chips, two views (my jobs, the server's) and four
   tabs (recurring, condition, one-off, history): each row carries its own from the job records, and the chips, counts and sections are those of
   the pair on screen.
   Sorting: a column's name is a button (aria-sort on its header); a click sorts by it, a second click reverses it; every section is sorted the same way.
   At a phone's width, where no header shows, a select and a direction button above the list do the same. Filtering: one row of controls above the
   sections, one a column (a select for Status and Latest result, a text box for Job and Schedule); a section with no job left is not drawn.
   A column's explanation is a small button beside its name: a click opens a short text, a second click, a press elsewhere or Escape shuts it, and hover
   or focus alone never open it (so the table has no (?) icons). There is a table and a phone's list; jobs.css shows one of them by the page's OWN width
   (a container query on #jobs-pane, never the window's): the tables down to 760 px, under that a list of one line a job (the description; a tap shows
   the name and the All runs link). Only the one shown is built; a width that crosses over builds the other into the same sections. Every text is set as a text node, never as HTML.
   A row a VM sends (api/jobs: cardfeed.py) has the same switch, run button and runs where that VM takes them (`vm`); where it does not (`say`) it
   has no button and says in words that it cannot be switched here. A press goes to that VM alone, once.
   A crontab line is a row too (kind "cron"): it has no switch and keeps no run record, so its switch place and its open row say so in words, and the row has no runs.
   An open row and the job's page also hold, only when the job has them, its flags, failure flow and lane note; the reason behind a
   flag or a failure flow opens on a click, like a column's explanation.
   `el`, `apiFetch`, `tl`, `laneLabel`, `explainPlace`, `expEl` and `scheduleWords` come from app.js, shared.js, i18n.js and schedules-words.js (used at call time; the
   first rows are drawn before app.js, by early(), which needs no `apiFetch`).
   Everything else stays in this closure. */
const jobsPage = (() => {
const jb = { job: null, jobOn: "", data: null, error: null, filter: "all", view: "mine", tab: "recurring", open: new Set(), runs: new Map(), sort: { col: null, dir: 1 }, fil: { onoff: "", job: "", schedule: "", result: "" }, busy: new Set(), swErr: new Map(), swTip: new Set(), ask: new Map(), ran: new Set(), named: new Set(), seq: 0, tries: 0, timer: 0, bound: false, active: false };
const $in = (sel) => document.querySelector("#jobs-pane " + sel);
const COLUMNS = [   // [id, name, why, what it reads]
  ["onoff", "jobs.col.onoff", "jobs.help.onoff", "jobs.reads.onoff"],
  ["job", "ui.sc.job", "jobs.help.job", "jobs.reads.job"],
  ["schedule", "ui.sc.schedule", "jobs.help.schedule", "jobs.reads.schedule"],
  ["machine", "jobs.col.machine", "jobs.help.machine", "jobs.reads.machine"],
  ["result", "jobs.col.result", "jobs.help.result", "jobs.reads.result"],
];
const RESULT_WORD = { ok: "sch.hist.ok", failed: "sch.hist.failed", skipped: "sch.hist.skipped", unknown: "sch.hist.unknown", running: "jobs.res.running", stopped: "jobs.res.stopped", retry: "jobs.res.retry" };
const RUNS_SHOWN = 5;
/* the page's two views and four tabs; a row says its own (api/jobs: from the job records), and a row that does not is a recurring job of mine */
const VIEWS = [["mine", "jobs.view.mine", "jobs.view.help.mine"], ["server", "jobs.view.server", "jobs.view.help.server"]];   // [id, name, what it holds]
const TABS = [["recurring", "jobs.tab.recurring", "jobs.tab.help.recurring"], ["condition", "jobs.tab.condition", "jobs.tab.help.condition"],
  ["oneoff", "jobs.tab.oneoff", "jobs.tab.help.oneoff"], ["history", "jobs.tab.history", "jobs.tab.help.history"]];
const FOLLOW_MS = 1500;
const FOLLOW_MAX = 40;
const viewOf = (r) => r.view || "mine";
const tabOf = (r) => r.tab || "recurring";
const inView = () => (jb.data ? jb.data.jobs.filter((r) => viewOf(r) === jb.view) : []);
const scoped = () => inView().filter((r) => tabOf(r) === jb.tab);
const keyOf = (r) => r.machine + "/" + r.name;
const copyKey = (r, c) => c.machine + "/" + r.name;
const local = () => (jb.data && jb.data.machines && jb.data.machines[0] ? jb.data.machines[0].machine : "");
const describe = (r) => scheduleWords.description({ summary: r.use || "", summary_ko: r.use_ko || "", name: r.name + ".timer" });
/* a job that is on but that no machine runs (the row's `held`: every copy is held back by a start condition) says so in the result place, whatever its last run was; a row whose copy runs never says it */
/* the row's copies (one a machine that holds the job), and those whose last run failed: any one of them makes the row a failed one */
const copiesOf = (r) => (Array.isArray(r.copies) && r.copies.length ? r.copies : [r]);
const failedOn = (r) => copiesOf(r).filter((c) => c.last && c.last.result === "failed").map((c) => c.machine);
const lastKey = (c) => (c.last && c.last.result ? (Object.hasOwn(RESULT_WORD, c.last.result) ? c.last.result : "unknown") : "none");
/* a copy that was not reached keeps its last answer, which is not current: unless a copy failed, the row says so instead of a result */
const staleOn = (r) => copiesOf(r).some((c) => c.stale);
const retryOn = (r) => copiesOf(r).some((c) => c.last && c.last.result === "retry");
const resultKey = (r) => (failedOn(r).length ? "failed" : staleOn(r) ? "stale" : retryOn(r) ? "retry" : r.held && copiesOf(r).some((c) => c.state === "on") ? "held" : lastKey(r));
const resultWord = (k) => (k === "none" ? tl("jobs.res.none") : k === "stale" ? tl("jobs.res.stale") : k === "held" ? tl("jobs.res.held") : tl(RESULT_WORD[k]));
const machinesOf = (r) => (Array.isArray(r.machines) && r.machines.length ? r.machines : [r.machine]);
/* the machines that run it; when the copies differ (one off, one on), every machine with its own state, so the row's switch is not read as theirs */
const stateWord = (c) => tl(c.state === "off" ? "jobs.sw.off" : c.held ? "jobs.res.held" : "jobs.sw.on");
const machineText = (r) => {
  const differ = new Set(copiesOf(r).map((c) => c.state)).size > 1;
  if (!differ && !staleOn(r)) return machinesOf(r).join(", ");
  return copiesOf(r).map((c) => c.machine + (differ ? ": " + stateWord(c) : "") + (c.stale ? " (" + tl("jobs.res.stale") + ")" : "")).join(", ");
};
const boardText = (r) => r.board || tl("jobs.chip.none");
const failed = (r) => resultKey(r) === "failed";
/* a row with one copy names no machine beside "failed": the Machine column already does */
const resultText = (r) => (failed(r) && copiesOf(r).length > 1 ? tl("jobs.res.failedOn", { machine: failedOn(r).join(", ") }) : resultWord(resultKey(r)));
const timeWords = (when) => (when ? scheduleWords.time(typeof when === "string" ? { when } : when) : "—");

const byDefault = (a, b) => (a.state === "off" ? 0 : 1) - (b.state === "off" ? 0 : 1) || (a.name < b.name ? -1 : a.name > b.name ? 1 : 0) || (a.machine < b.machine ? -1 : 1);
const korean = () => SalaI18n.lang === "ko";
const scheduleText = (r) => scheduleWords.schedule({ plain: r.schedule || "", plain_parts: r.plain_parts }) || tl("sch.when.noSchedule");
/* what a job's cell says, in either language: its one-line description in bold with the name small under it; a job with no description at all, the name
   alone. In the Korean view a job with no Korean line leads with its English description, marked as English. */
function labels(r) {
  const d = describe(r);
  if (!d) return { title: r.name, sub: "", lang: "" };
  return { title: d, sub: r.name, lang: korean() && d === r.use ? "en" : "" };
}
const RANK = { failed: 0, retry: 1, stale: 2, unknown: 3, stopped: 4, skipped: 5, held: 6, none: 7, running: 8, ok: 9 };
const SORT_KEY = {   // a column's sort value; null sorts last whichever way the column goes
  onoff: (r) => (r.state === "on" ? 1 : 0),
  job: (r) => labels(r).title.toLowerCase(),
  schedule: (r) => { const t = !r.next ? NaN : Date.parse(r.next.iso || ""); return Number.isNaN(t) ? null : t; },
  machine: (r) => machineText(r).toLowerCase(),
  result: (r) => RANK[resultKey(r)],
};
function compare(col, dir) {
  const key = SORT_KEY[col];
  return (a, b) => {
    const x = key(a), y = key(b);
    if (x === null || y === null) return x === y ? 0 : x === null ? 1 : -1;
    return dir * (typeof x === "string" ? x.localeCompare(y, SalaI18n.lang) : x - y);
  };
}
/* the rows of the view and tab that pass the board chip and the column filters, in the order asked for */
function visible() {
  const rows = scoped();
  const f = jb.fil, text = (x) => x.trim().toLowerCase();
  const job = text(f.job), sched = text(f.schedule);
  const out = rows.filter((r) => (jb.filter === "all" || (jb.filter === "none" ? !r.board : jb.filter === "b:" + r.board)) && (!f.onoff || r.state === f.onoff) && (!f.result || resultKey(r) === f.result)
    && (!job || [labels(r).title, labels(r).sub, r.name, r.use, r.use_ko].join("\n").toLowerCase().includes(job)) && (!sched || scheduleText(r).toLowerCase().includes(sched)));
  out.sort(byDefault);
  if (jb.sort.col) out.sort(compare(jb.sort.col, jb.sort.dir));   // a stable sort: ties keep the default order
  return out;
}
/* the sections: [{title, label, rows, total}], the owner's groups in order then "Other"; only a section with a job to show. No groups: one section with no heading */
function sections(rows) {
  const groups = (jb.data && jb.data.groups) || [];
  if (!groups.length) return rows.length ? [{ title: null, label: null, rows, total: rows.length }] : [];
  const known = new Set(groups.map((g) => g.title)), all = scoped();
  const inGroup = (r, title) => (known.has(r.group) ? r.group : "") === title;
  return [...groups, { title: "" }].map((g) => ({
    title: g.title, rows: rows.filter((r) => inGroup(r, g.title)), total: all.filter((r) => inGroup(r, g.title)).length,
    label: g.title ? (korean() && g.title_ko) || g.title : tl("sch.group.other"),
  })).filter((x) => x.rows.length);
}

/* ---------- the column names and their click-only explanations ---------- */
function headRow(sec) {
  const tr = el("tr", {}, el("th", { class: "jb-c-arrow", scope: "col" }, el("span", { class: "jb-sr", text: tl("jobs.col.open") })));
  for (const [id, name, why, reads] of COLUMNS) {
    const pop = "jb-help-" + id + "-" + sec, on = jb.sort.col === id;
    const sort = el("button", { type: "button", class: "jb-sort", "data-col": id }, el("span", { text: tl(name) }), el("span", { class: "jb-arr", "aria-hidden": "true", text: on ? (jb.sort.dir > 0 ? "▲" : "▼") : "" }));
    sort.addEventListener("click", () => setSort(id, sec));
    tr.append(el("th", { class: "jb-c-" + id, scope: "col", "aria-sort": on ? (jb.sort.dir > 0 ? "ascending" : "descending") : "none" }, el("span", { class: "jb-exp" }, sort,
      el("button", { type: "button", class: "jb-th", "aria-expanded": "false", "aria-controls": pop, "aria-label": tl("jobs.about", { name: tl(name) }), text: "i" }),
      el("span", { class: "exp-pop jb-pop", id: pop, role: "note", hidden: true }, el("span", { text: tl(why) }), el("span", {}, el("b", { text: tl("jobs.reads") }), tl(reads))))));
  }
  return tr;
}
/* a click on a column's name sorts by it, a second click reverses; the focus stays on the button (the sections are drawn again) */
function setSort(col, sec = 0) {
  if (jb.sort.col === col) jb.sort.dir = -jb.sort.dir; else jb.sort = { col, dir: 1 };
  render();
  const sel = document.querySelectorAll('#jb-sections .jb-sort[data-col="' + col + '"]');
  const b = sel[Math.min(sec, sel.length - 1)];
  if (b) b.focus({ preventScroll: true });
}
/* the filter row: one control a column; the select and the direction button (the phone's sort) share the row */
function filters() {
  const box = $in("#jb-filters");
  const field = (id, name, control) => el("label", { class: "jb-f jb-f-" + id }, el("span", { class: "jb-fl", text: tl(name) }), control);
  const sel = (id, opts) => {
    const c = el("select", { id: "jb-f-" + id, "data-fil": id }, ...opts.map(([v, t]) => el("option", { value: v, text: t })));
    c.value = jb.fil[id];
    c.addEventListener("change", () => { jb.fil[id] = c.value; render(); });
    return c;
  };
  const txt = (id) => {
    const c = el("input", { id: "jb-f-" + id, type: "search", "data-fil": id, placeholder: tl("jobs.fil.text"), autocomplete: "off", enterkeyhint: "search" });
    c.value = jb.fil[id];
    c.addEventListener("input", () => { jb.fil[id] = c.value; render(); });
    return c;
  };
  const any = ["", tl("jobs.fil.any")];
  const clear = el("button", { type: "button", class: "jb-clear", id: "jb-fclear", text: tl("jobs.fil.clear"), hidden: true });
  clear.addEventListener("click", () => { jb.fil = { onoff: "", job: "", schedule: "", result: "" }; filters(); render(); });
  const sortSel = el("select", { id: "jb-sortsel" }, el("option", { value: "", text: tl("jobs.sort.default") }), ...COLUMNS.map(([id, name]) => el("option", { value: id, text: tl(name) })));
  sortSel.value = jb.sort.col || "";
  sortSel.addEventListener("change", () => { jb.sort = sortSel.value ? { col: sortSel.value, dir: 1 } : { col: null, dir: 1 }; render(); });
  const dir = el("button", { type: "button", class: "jb-sortdir", id: "jb-sortdir", "aria-label": tl("jobs.sort.dir"), text: "▲" });
  dir.addEventListener("click", () => { if (jb.sort.col) { jb.sort.dir = -jb.sort.dir; render(); } });
  box.replaceChildren(
    field("onoff", "jobs.col.onoff", sel("onoff", [any, ["on", tl("jobs.sw.on")], ["off", tl("jobs.sw.off")]])),
    field("job", "ui.sc.job", txt("job")), field("schedule", "ui.sc.schedule", txt("schedule")),
    field("result", "jobs.col.result", sel("result", [any, ["failed", tl(RESULT_WORD.failed)], ["retry", tl(RESULT_WORD.retry)], ["stale", tl("jobs.res.stale")], ["ok", tl(RESULT_WORD.ok)], ["skipped", tl(RESULT_WORD.skipped)], ["running", tl(RESULT_WORD.running)], ["stopped", tl(RESULT_WORD.stopped)], ["held", tl("jobs.res.held")], ["unknown", tl(RESULT_WORD.unknown)], ["none", tl("jobs.res.none")]])),
    el("div", { class: "jb-f jb-sortphone" }, el("label", { class: "jb-fl", for: "jb-sortsel", text: tl("jobs.sort.by") }), el("span", { class: "jb-sortrow" }, sortSel, dir)), clear);
  syncControls();
}
/* what the controls show of the state: the clear button when a filter is set, the phone's select and direction */
function syncControls() {
  const clear = $in("#jb-fclear"), sortSel = $in("#jb-sortsel"), dir = $in("#jb-sortdir");
  if (!clear) return;
  clear.hidden = !Object.values(jb.fil).some(Boolean);
  sortSel.value = jb.sort.col || "";
  dir.textContent = jb.sort.dir > 0 ? "▲" : "▼";
  dir.disabled = !jb.sort.col;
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

/* ---------- the views and tabs ---------- */
/* a small "i" whose click opens `keys`, one paragraph each, like a column's explanation */
function about(pop, name, keys) {
  return el("span", { class: "jb-exp" },
    el("button", { type: "button", class: "jb-th", "aria-expanded": "false", "aria-controls": pop, "aria-label": tl(name), text: "i" }),
    el("span", { class: "exp-pop jb-pop", id: pop, role: "note", hidden: true }, ...keys.map((k) => el("span", { text: tl(k) }))));
}
function failMark(n) {
  return n ? el("span", { class: "jb-failn", role: "img", "aria-label": tl("jobs.tab.failed", { n }), text: String(n) }) : null;
}
function switcher(box, name, list, current, rowsOf, pick, info) {
  box.replaceChildren(...list.map(([id, key]) => {
    const b = el("button", { type: "button", class: "jb-" + name, ["data-" + name]: id, "aria-pressed": String(current === id), text: tl("jobs.sec.count", { title: tl(key), n: rowsOf(id).length }) });
    const mark = failMark(rowsOf(id).filter(failed).length);
    if (mark) b.append(mark);
    b.addEventListener("click", () => {
      pick(id);
      render();
      const again = $in('[data-' + name + '="' + id + '"]');
      if (again) again.focus({ preventScroll: true });
    });
    return b;
  }), info);
}
function views() {
  const rows = inView();
  switcher($in("#jb-views"), "view", VIEWS, jb.view, (v) => jb.data.jobs.filter((r) => viewOf(r) === v), (v) => { jb.view = v; },
    about("jb-help-views", "jobs.view.about", VIEWS.map((v) => v[2])));
  switcher($in("#jb-tabs"), "tab", TABS, jb.tab, (t) => rows.filter((r) => tabOf(r) === t), (t) => { jb.tab = t; },
    about("jb-help-tabs", "jobs.tab.about", TABS.map((t) => t[2])));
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
  if (Array.isArray(r.flags) && r.flags.length) out.push(kv(tl("ui.sc.flags"), el("span", { class: "jb-flags" }, ...r.flags.map(flagNode))));
  if (r.flow) out.push(kv(tl("jobs.f.flow"), flowNode(r.flow)));
  if (r.lane_note) out.push(kv(tl("jobs.f.laneNote"), r.lane_note));
  return out;
}
const isCron = (r) => r.kind === "cron";
/* what stands in the switch's place for a job that has none: a finished job (History), a cron line, or a job the page only reads (`readonly`) */
const saidOf = (r) => copiesOf(r).every((c) => c.say);
const noSwitch = (r) => (saidOf(r) ? "jobs.sw.notHere" : tabOf(r) === "history" ? "jobs.sw.finished" : isCron(r) ? "jobs.sw.cron" : r.readonly ? "jobs.sw.viewOnly" : null);
/* "view only" is a button: its click says why */
function viewOnlyNode(cls) {
  const pop = "jb-ro-" + ++popN;
  return el("div", { class: cls + " jb-exp" }, el("button", { type: "button", class: "jb-flagb jb-ro", "aria-expanded": "false", "aria-controls": pop, text: tl("jobs.sw.viewOnly") }),
    el("span", { class: "exp-pop jb-pop", id: pop, role: "note", hidden: true }, el("span", { text: tl("jobs.sw.viewOnlyWhy") })));
}
const noLane = (r) => isCron(r) || (!!r.readonly && !r.lane);

/* ---------- the switch and run-now ---------- */
/* A target is one copy of a row that the page may act on: the row itself when it has one copy, else each copy, under its own machine. A copy that has no
   switch (`switchable` false) keeps it at full weight: a click opens a note (a second click, a press elsewhere or Escape shuts it) that the job is
   switched where it runs; nothing is written. */
const twin = (r) => copiesOf(r).length > 1 && (copiesOf(r).some((c) => c.say) || copiesOf(r).filter((c) => !c.readonly).length > 1);
const targetsOf = (r) => (twin(r)
  ? copiesOf(r).map((c) => ({ r, key: copyKey(r, c), machine: c.machine, state: c.state, held: c.held, switchable: c.switchable, walled: c.walled, readonly: c.readonly, say: c.say }))
  : [{ r, key: keyOf(r), machine: r.machine, state: r.state, held: copiesOf(r).some((c) => c.machine === r.machine && c.held), switchable: r.switchable, walled: r.walled, readonly: r.readonly, say: saidOf(r) }]);
/* the sentence a row that can not be pressed here says: words, never a button */
const notHere = (cls) => el("div", { class: cls, text: tl("jobs.sw.notHere") });
const tipId = (t) => "jb-swtip-" + t.key.replace(/[^A-Za-z0-9_-]/g, "_");
function switchEl(t) {
  const open = !t.switchable && jb.swTip.has(t.key);
  const b = el("button", { type: "button", class: "jb-sw", role: "switch", "aria-checked": String(t.state === "on"), "aria-label": twin(t.r) ? tl("jobs.sw.copy", { name: t.r.name, machine: t.machine }) : t.r.name,
    "data-sw": t.key, "data-away": t.switchable ? null : "1", "aria-describedby": open ? tipId(t) : null, disabled: jb.busy.has(t.key) }, el("span", { class: "jb-knob" }));
  b.addEventListener("click", (e) => { e.stopPropagation(); if (t.switchable) flip(t); else tipToggle(t); });
  return b;
}
const swTip = (t, cls) => (!t.switchable && jb.swTip.has(t.key) ? el("div", { class: cls, id: tipId(t), role: "note", text: tl("jobs.sw.runsOn", { machine: twin(t.r) ? t.machine : machinesOf(t.r).join(", ") }) }) : null);
function tipToggle(t) {
  const was = jb.swTip.has(t.key);
  jb.swTip.clear();
  if (!was) jb.swTip.add(t.key);
  render();
  const b = [...document.querySelectorAll("#jb-sections .jb-sw")].find((x) => x.dataset.sw === t.key);
  if (b) b.focus({ preventScroll: true });
}
const button = (cls, key, text, onClick) => {
  const b = el("button", { type: "button", class: cls, "data-for": key, disabled: jb.busy.has(key), text });
  b.addEventListener("click", (e) => { e.stopPropagation(); onClick(); });
  return b;
};
/* run now: only for a copy that is on and that no start condition holds back (`sala job run` refuses the others) */
const runButton = (t) => (t.switchable && !t.walled && t.state === "on" && !t.held ? button("jb-run", t.key, tl("jobs.run.now"), () => send(t, "run")) : null);
/* what the last press on a copy left to say: the question before a safety job is switched off, a run that was asked for, or an error */
function notes(t) {
  const kind = jb.ask.get(t.key), err = jb.swErr.get(t.key);
  return [kind ? el("div", { class: "jb-swnote jb-ask", role: "alertdialog", "aria-label": t.r.name }, el("div", { text: tl(SAFETY[kind] || SAFETY.unknown, { name: t.r.name, machine: t.machine }) }),
    button("jb-run jb-ask-yes", t.key, tl("jobs.safety.yes"), () => send(t, "off", true)), button("jb-run jb-ask-no", t.key, tl("jobs.safety.no"), () => { jb.ask.delete(t.key); render(); })) : null,
    jb.ran.has(t.key) ? el("div", { class: "jb-swnote", role: "status", text: tl("jobs.run.asked") }) : null,
    err ? el("div", { class: "jb-swnote jb-swerr", role: "alert", text: err }) : null].filter(Boolean);
}
const SAFETY = { fencing: "jobs.safety.fencing", standby: "jobs.safety.standby", backup: "jobs.safety.backup", unknown: "jobs.safety.unknown" };
const stateText = (s) => el("span", { class: "jb-swstate", text: tl(s === "on" ? "jobs.sw.on" : "jobs.sw.off") });
/* one copy's controls; under its machine's name when the job has more than one */
function copyControls(t) {
  const name = twin(t.r) ? el("div", { class: "jb-swmach", text: t.machine }) : null;
  const body = t.say ? [stateText(t.state), notHere("jb-swnote jb-swcron")] : t.readonly ? [stateText(t.state), viewOnlyNode("jb-swnote jb-swcron")]
    : [el("div", { class: "jb-swrow" }, switchEl(t), stateText(t.state)), runButton(t), swTip(t, "jb-swtip"), ...notes(t)];
  return el("div", { class: "jb-swcol", "data-copy": t.key }, name, ...body.filter(Boolean));
}
function switchCell(r) {
  if (noSwitch(r) === "jobs.sw.notHere") return el("div", { class: "jb-swcol" }, stateText(r.state), notHere("jb-swnote jb-swcron"));
  if (noSwitch(r) === "jobs.sw.finished") return el("div", { class: "jb-swcol" }, el("div", { class: "jb-swnote jb-swcron", text: tl("jobs.sw.finished") }));
  if (isCron(r)) return el("div", { class: "jb-swcol" }, el("div", { class: "jb-swnote jb-swcron", text: tl("jobs.sw.cron") }));   // no switch that does nothing
  if (r.readonly) return el("div", { class: "jb-swcol" }, stateText(r.state), viewOnlyNode("jb-swnote jb-swcron"));
  return el("div", { class: "jb-copies" }, ...targetsOf(r).map(copyControls));
}
function flip(t) {
  const to = t.state === "on" ? "off" : "on";
  if (to === "off" && t.r.safety) { jb.ask.set(t.key, t.r.safety); jb.ran.delete(t.key); render(); return; }
  send(t, to);
}
/* the state after a switch, on the row of the current data (a reload may have replaced jb.data while the POST ran; gone: nothing to set) */
function setState(t, to) {
  const cur = jb.data && jb.data.jobs.find((x) => x.name === t.r.name && (keyOf(x) === keyOf(t.r)));
  if (!cur) return;
  if (cur.machine === t.machine) cur.state = to;
  for (const c of copiesOf(cur)) if (c.machine === t.machine) { c.state = to; if (to === "off") c.next = null; }
  if (to === "off") {   // the next run is that of a copy still on, one that runs first (jobs.py `arrange`)
    const left = copiesOf(cur).filter((c) => c.state === "on"), run = left.find((c) => !c.held) || left[0];
    cur.next = (run && run.next) || null;
  }
}
const ERRORS = { unreachable: "jobs.err.unreachable", older: "jobs.err.older", door: "jobs.err.door", refused: "jobs.err.refused" };
async function send(t, action, confirm = false) {
  const k = t.key;
  if (jb.busy.has(k) || !t.switchable) return;
  jb.busy.add(k);
  jb.swErr.delete(k); jb.ask.delete(k); jb.ran.delete(k);
  render();
  const run = action === "run";
  try {
    const body = { ...(run ? {} : { state: action }), machine: t.machine, ...(confirm ? { confirm: true } : {}) };
    const res = await fetch("api/jobs/" + encodeURIComponent(t.r.name) + (run ? "/run" : "/switch"), { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    const d = await res.json().catch(() => null);
    if (d && d.confirm) jb.ask.set(k, d.confirm);   // the list changed since the page was read: ask now
    else if (!res.ok || !d || !d.ok) throw new Error(d && ERRORS[d.code] ? tl(ERRORS[d.code]) : (d && d.error) || tl("common.serverAnswered", { status: res.status }));
    else if (run) jb.ran.add(k);
    else setState(t, action);
  } catch (e) {
    jb.swErr.set(k, tl(run ? "jobs.run.failed" : "jobs.sw.failed", { error: e && e.message ? e.message : String(e) }));
  }
  jb.busy.delete(k);
  render();
  if (!jb.swErr.has(k) && !jb.ask.has(k)) load();   // the next run of a job that was switched on is the server's to say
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
function runsState(r, c = r) {
  if (isCron(r)) return el("div", { class: "jb-k", text: tl("jobs.runs.cron") });
  if (c.readonly) return el("div", { class: "jb-k", text: tl("jobs.runs.viewOnly") });
  if (c.noruns) return el("div", { class: "jb-k", text: tl("jobs.runs.noList") });
  const h = jb.runs.get(copyKey(r, c));
  if (!h || h.state === "loading") return el("div", { class: "jb-k", text: tl("sch.hist.loading") });
  if (h.state === "error") return el("div", { class: "jb-k", text: tl("sch.hist.err", { error: h.err }) });
  return h.runs.length ? null : el("div", { class: "jb-k", text: tl("jobs.runs.none") });
}
/* a copy's runs, loaded when first drawn; a job with two copies says above each list whose it is and how its last run ended */
function copyHead(r, c) {
  if (copiesOf(r).length < 2) return null;
  const k = c.stale && lastKey(c) !== "failed" ? "stale" : lastKey(c), when = c.last && c.last.when;
  return el("div", { class: "jb-copy" }, el("b", { text: c.machine }), " ", el("span", { class: "jb-res jb-res-" + k, text: resultWord(k) }), when ? " " + timeWords(when) : "");
}
function ensureRuns(r, c) { if (!isCron(r) && !c.readonly && !c.noruns && !jb.runs.has(copyKey(r, c))) loadRuns(r, c); }
/* one list a copy; `draw` turns a copy's runs into its nodes */
function runBlocks(r, draw) {
  return copiesOf(r).map((c) => {
    ensureRuns(r, c);
    const state = runsState(r, c);
    return el("div", { class: "jb-runs" }, copyHead(r, c), ...(state ? [state] : draw(jb.runs.get(copyKey(r, c)).runs)));
  });
}
const openRuns = (r) => runBlocks(r, (list) => [el("div", { class: "jb-k", text: tl("jobs.runs.title", { n: RUNS_SHOWN }) }), runTable(list.slice(0, RUNS_SHOWN))]);
/* the facts a row and a job's page share: the machine, then (a timer) its lane and the last and next run, then what the job has of category, flags, failure flow and lane note */
function baseKv(r) {
  const l = r.last || {};
  const timer = isCron(r) ? [] : [...(noLane(r) ? [] : [kv(tl("common.lane"), laneNode(r))]), kv(tl("jobs.f.last"), l.when ? timeWords(l.when) : "—"), kv(tl("jobs.f.next"), timeWords(r.next))];
  return [kv(tl("jobs.f.machine"), el("span", { class: "jb-mach", text: machineText(r) })), kv(tl("jobs.f.board"), boardText(r)), ...timer, ...factsKv(r)];
}
function openRow(r) {
  return el("tr", { class: "jb-xr", "data-open": keyOf(r) }, el("td", { colSpan: 6 }, el("div", { class: "jb-xin" },
    el("dl", { class: "jb-kv" }, ...baseKv(r)),
    ...openRuns(r), el("div", { class: "jb-all" }, allRunsLink(r)))));
}
async function loadRuns(r, c) {
  const k = copyKey(r, c);
  if (isCron(r) || c.readonly || c.noruns) return;
  jb.runs.set(k, { state: "loading", runs: [] });
  try {
    // this machine's copy: its own run records; a copy that runs on another machine: the server reads them there over ssh (read only)
    const mine = c.machine === local();
    const res = await apiFetch((mine ? "api/schedules/" : "api/jobs/") + encodeURIComponent(r.name) + "/runs" + (!mine && c.vm ? "?machine=" + encodeURIComponent(c.machine) : ""), { cache: "no-store" }, { tries: 2 });
    if (mine && res.status === 404) { jb.runs.set(k, { state: "ok", runs: [] }); if (jb.active) render(); return; }
    if (!res.ok) throw new Error(tl("common.serverAnswered", { status: res.status }));
    const d = await res.json();
    if (!mine && d.state !== "ok") throw new Error(d.reason || d.state || "");
    jb.runs.set(k, { state: "ok", runs: Array.isArray(d.runs) ? d.runs : [] });
  } catch (e) {
    jb.runs.set(k, { state: "error", err: e && e.message ? e.message : String(e), runs: [] });
  }
  if (jb.active) render();
}
function toggle(r) {
  const k = keyOf(r);
  if (jb.open.has(k)) jb.open.delete(k); else { jb.open.add(k); for (const c of copiesOf(r)) loadRuns(r, c); }
  render();
  const row = [...document.querySelectorAll("#jb-sections .jb-row")].find((x) => x.dataset.key === k);
  if (row) row.querySelector(".jb-chev").focus({ preventScroll: true });
}

/* The server's answer says when this machine's last reading failed (`error`): with `pending` there are no earlier rows (the jobs.err line, never an empty
   list as the truth), without it the rows are the earlier reading (`generated`: its time, when the server has one). A later good reading carries none. */
function readFailed(d) {
  if (!d || !d.error) return "";
  if (d.pending) return tl("jobs.err", { error: d.error });
  return d.generated && d.generated.text ? tl("jobs.err.stale", { when: d.generated.text }) : tl("jobs.err.staleNoTime");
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
  const failed = readFailed(jb.data), fnote = failed ? el("div", { class: "jb-note", role: "status", text: failed }) : null;
  if (!r) {
    page.replaceChildren(head, ...(fnote ? [fnote] : []), el("div", { class: jb.data ? "jb-empty" : "jb-line", role: "status", text: jb.data ? tl("jobs.job.missing") : jb.error ? tl("jobs.err", { error: jb.error }) : tl("ui.sc.reading") }));
    return;
  }
  page.replaceChildren(head, ...(fnote ? [fnote] : []), el("div", { class: "jb-jobhead" }, ...jobCell(r).map((n) => { n.classList.add("jb-jt"); return n; })),
    el("dl", { class: "jb-kv" }, ...baseKv(r).flatMap((n, i) => (i === (noLane(r) ? 1 : 2) ? [n, kv(tl("ui.sc.schedule"), scheduleText(r))] : [n]))),
    el("h3", { class: "jb-sub", text: tl("jobs.job.runs") }),
    ...runBlocks(r, (list) => [el("div", { class: "jb-k", text: tl("jobs.job.count", { n: list.length }) }),
      el("div", { class: "jb-rwide" }, runTable(list)), el("div", { class: "jb-rnarrow" }, runCards(list))]));
}

/* ---------- the table and the phone's list ---------- */
function resultNode(r) {
  return el("span", { class: "jb-res jb-res-" + resultKey(r), text: resultText(r) });
}
/* a failure known only from copies that were not reached is not current: the phone's line, which has no Machine column, says so under "failed" */
function oldFailureNote(r) {
  const bad = copiesOf(r).filter((c) => c.last && c.last.result === "failed");
  return bad.length && bad.every((c) => c.stale) ? el("div", { class: "jb-res jb-res-stale", text: tl("jobs.res.stale") }) : null;
}
function jobCell(r) {
  const l = labels(r);
  const title = el("div", { class: "jb-ds", text: l.title, lang: l.lang || null });
  return l.sub ? [title, el("div", { class: "jb-nm", text: l.sub })] : [title];
}
/* a failed job that runs once stays on its tab with a red border round it, not only the red edge of a failed row */
const failedOnce = (r) => (failed(r) && tabOf(r) === "oneoff" ? " jb-fail-once" : "");
function tableRows(rows) {
  return rows.flatMap((r) => {
    const k = keyOf(r), open = jb.open.has(k);
    const chev = el("button", { type: "button", class: "jb-chev", "aria-expanded": String(open), "aria-label": tl("jobs.open", { name: r.name }), text: open ? "▾" : "▸" });
    chev.addEventListener("click", (e) => { e.stopPropagation(); toggle(r); });
    const tr = el("tr", { class: "jb-row" + (failed(r) ? " jb-fail" : "") + failedOnce(r) + (open ? " jb-opened" : ""), "data-key": k },
      el("td", { class: "jb-c-arrow" }, chev), el("td", { class: "jb-c-onoff" }, switchCell(r)), el("td", { class: "jb-c-job" }, ...jobCell(r)),
      el("td", { class: "jb-c-schedule", text: scheduleText(r) }), el("td", { class: "jb-c-machine", text: machineText(r) }),
      el("td", { class: "jb-c-result" }, resultNode(r)));
    tr.addEventListener("click", (e) => { if (!e.target.closest("a, button")) toggle(r); });
    return open ? [tr, openRow(r)] : [tr];
  });
}
function allRunsLink(r) {
  return el("a", { class: "jb-allrun", href: (window.SalaAddress && SalaAddress.path("#job=" + encodeURIComponent(r.name) + (r.machine === local() ? "" : "&on=" + encodeURIComponent(r.machine)))) || "./", text: tl(isCron(r) || r.readonly || r.noruns ? "jobs.details" : "jobs.all") + " →" });
}
function listRows(rows) {
  return rows.flatMap((r) => {
    const k = keyOf(r), l = labels(r), shown = jb.named.has(k);
    const line = el("button", { type: "button", class: "jb-pn", "aria-expanded": String(shown), text: l.title, lang: l.lang || null });
    line.addEventListener("click", () => { if (jb.named.has(k)) jb.named.delete(k); else jb.named.add(k); render(); });
    const one = noSwitch(r) || twin(r) ? null : targetsOf(r)[0];   // two copies: their controls have a block of their own under the line
    const extra = one ? [runButton(one), ...notes(one)].filter(Boolean) : [];
    return [el("div", { class: "jb-pr" + (failed(r) ? " jb-fail" : "") + failedOnce(r), "data-key": k }, one ? switchEl(one) : el("span", { class: "jb-swgap", "aria-hidden": "true" }), line, el("span", { class: "jb-prs" }, ...[resultNode(r), oldFailureNote(r)].filter(Boolean))),
      shown ? el("div", { class: "jb-pname" }, l.sub ? el("div", { text: tl("jobs.name", { name: r.name }) }) : null,
        el("div", {}, el("span", { class: "jb-mach", text: machineText(r) })), ...(noSwitch(r) === "jobs.sw.viewOnly" ? [viewOnlyNode("jb-k")] : noSwitch(r) && noSwitch(r) !== "jobs.sw.notHere" ? [el("div", { class: "jb-k", text: tl(noSwitch(r)) })] : []),
        el("div", {}, allRunsLink(r))) : null,
      noSwitch(r) === "jobs.sw.notHere" ? el("div", { class: "jb-pcopies" }, notHere("jb-swnote")) : null,   // on the line itself: no tap needed
      !noSwitch(r) && twin(r) ? el("div", { class: "jb-pcopies" }, ...targetsOf(r).map(copyControls)) : null,
      extra.length ? el("div", { class: "jb-pcopies" }, ...extra) : null, one ? swTip(one, "jb-pname") : null].filter(Boolean);
  });
}
/* the chips are the boards: "All", one a board of the rows (by name), and "No board" for the jobs the table has no entry for */
function chips() {
  const rows = scoped();
  const names = [...new Set(rows.map((r) => r.board).filter(Boolean))].sort();
  const bare = rows.filter((r) => !r.board).length;
  const list = [["all", tl("jobs.chip.all", { n: rows.length })], ...names.map((m) => ["b:" + m, m + " (" + rows.filter((r) => r.board === m).length + ")"]),
    ...(bare ? [["none", tl("jobs.chip.none") + " (" + bare + ")"]] : [])];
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
  const box = $in("#jb-sections");
  const narrow = isNarrow();   // read before this draw changes the page, so it costs no second layout
  note.hidden = true;
  empty.hidden = true;
  if (!jb.data) {
    box.replaceChildren(); $in("#jb-chips").replaceChildren(); $in("#jb-filters").hidden = true;
    $in("#jb-views").replaceChildren(); $in("#jb-tabs").replaceChildren();
    line.textContent = jb.error ? "" : tl("ui.sc.reading");
    if (jb.error) { empty.hidden = false; empty.textContent = tl("jobs.err", { error: jb.error }); }
    return;
  }
  views();
  chips();
  $in("#jb-filters").hidden = false;
  syncControls();
  const rows = visible();
  line.textContent = tl("jobs.count", { n: rows.length, total: scoped().length });
  const NOTE = { unreachable: "jobs.mach.unreachable", unreadable: "jobs.mach.unreadable", off: "jobs.mach.off", stale: "jobs.mach.stale" };
  const noteOf = (m) => (m.kept && (m.state === "unreachable" || m.state === "unreadable") ? "jobs.mach.kept" : NOTE[m.state]);   // `kept`: its last rows are in the table
  const failed = readFailed(jb.data), noRows = !!jb.data.error && !!jb.data.pending;   // no earlier rows: the failure is said where the list would be
  const bad = (jb.data.machines || []).filter((m) => Object.hasOwn(NOTE, m.state));
  const noSystem = (jb.data.machines || []).filter((m) => m.state === "ok" && m.system_read === false);   // that machine's system timers could not be read, so they are not in the table
  const unread = jb.data.records === "unreadable" ? tl("jobs.records.unread") : "";   // every job is then listed as a recurring job of mine
  // a machine that sends its jobs (SALA_CARD_PEERS): that they are read-only here, and their age once old
  // one that takes switches is not read-only; rows its list can not hold are counted, never silently gone
  const fed = (jb.data.machines || []).filter((m) => m.fed).flatMap((m) => (m.fed.none ? [tl("fed.none", { machine: m.machine })] : [m.fed.takes ? "" : tl("fed.readonly", { machine: m.machine }),
    m.fed.old ? tl("fed.age", { machine: m.machine, age: m.fed.at == null ? tl("ov.foot.unknown") : tl("age.updated", { when: relTime(m.fed.at * 1000) }) }) : "",
    m.fed.left ? tl("fed.left", { machine: m.machine, n: m.fed.left }) : ""]));
  if (bad.length || noSystem.length || jb.error || failed || unread || fed.length) {
    note.hidden = false;
    note.textContent = [...fed, ...bad.map((m) => tl(noteOf(m), { machine: m.machine })), ...noSystem.map((m) => tl("jobs.mach.noSystem", { machine: m.machine })), jb.error ? tl("jobs.err", { error: jb.error }) : "", failed, unread].filter(Boolean).join(" ");
  }
  box.replaceChildren(...sections(rows).map((s, i) => sectionEl(s, i, narrow)));
  if (!rows.length && !noRows) { empty.hidden = false; empty.textContent = tl("jobs.empty"); }   // not when the reading failed: the note above says so, an empty list would be a false answer
  if (jb.active && !jb.data.pending && typeof perfShown === "function") { perfShown("jobs:rows"); perfShown("jobs:painted"); }
}

/* which of the two layouts jobs.css shows now: its container query sets --jb-narrow */
const isNarrow = () => getComputedStyle($in("#jb-main")).getPropertyValue("--jb-narrow").trim() === "1";
/* the page's width changed: a section that has no rows yet for the layout now shown gets them */
function fitLayout() {
  if (!jb.active || jb.job !== null) return;
  const narrow = isNarrow();
  for (const sec of $in("#jb-sections").children) sec.jbRows(narrow);
}
/* one section: its heading with the job count, its table (own header, own rows) and its own list for a phone's width */
function sectionEl(s, i, narrow) {
  const hid = "jb-sec-" + i, count = s.rows.length;
  const head = s.label === null ? null : el("h3", { class: "jb-sechd", id: hid, text: tl(count === s.total ? "jobs.sec.count" : "jobs.sec.countOf", { title: s.label, n: count, m: s.total }) });
  const body = el("tbody"), list = el("div", { class: "jb-list" });
  const sec = el("section", { class: "jb-sec", "data-group": s.title === null ? "" : s.title, "aria-labelledby": head ? hid : null }, head,
    el("div", { class: "jb-tablewrap" }, el("table", { class: "jb-table", "aria-labelledby": head ? hid : null }, el("thead", {}, headRow(i)), body)), list);
  sec.jbRows = (small) => {
    const box = small ? list : body;
    if (!box.firstChild) box.append(...(small ? listRows(s.rows) : tableRows(s.rows)));
  };
  sec.jbRows(narrow);
  return sec;
}

/* ---------- reading ---------- */
/* The server answers at once with its last reading (swr.py). `refreshing` on the answer: that reading is the old one and a newer one is on its way (the
   Reload button asks for one; a reading gone stale starts one); `pending`: there is no reading of this machine yet, so the answer is not drawn. In both the page
   asks again every FOLLOW_MS (FOLLOW_MAX times at most), without fresh, and stops when the page is left. An ask that follows another redraws only when the
   answer differs from the one on screen (its flags aside), so an open tip, the focus and the scroll position stay where they are. */
const noFlags = (k, v) => (k === "pending" || k === "refreshing" ? undefined : v);
const sameAnswer = (a, b) => JSON.stringify(a, noFlags) === JSON.stringify(b, noFlags);
async function load(fresh = false, follow = false) {
  const seq = ++jb.seq;
  clearTimeout(jb.timer);
  if (!follow) jb.tries = 0;
  let again = false, redraw = true;
  try {
    const r = await apiFetch("api/jobs" + (fresh ? "?fresh=1" : ""), { cache: "no-store" }, { tries: 2 });
    const d = await r.json().catch(() => null);
    if (seq !== jb.seq) return;
    if (!r.ok || !d || !Array.isArray(d.jobs)) throw new Error(tl("common.serverAnswered", { status: r.status }));
    again = !!(d.refreshing || (d.pending && !d.error));   // a failed reading with nothing to wait for ends the follow-up (the Reload button asks again)
    const drawn = !d.pending || !jb.data;   // a pending answer lists nothing of this machine: it never replaces one that is on screen
    redraw = !follow || jb.error !== null || (drawn && !(jb.data && sameAnswer(jb.data, d)));
    if (drawn) jb.data = d;
    jb.error = null;
  } catch (e) {
    if (seq !== jb.seq) return;
    jb.error = e && e.message ? e.message : String(e);   // the last answer, if any, stays on the page
  }
  if (jb.active && redraw) render();
  if (jb.data) window.SalaLate?.drawn();
  if (again && jb.active && jb.tries++ < FOLLOW_MAX) jb.timer = setTimeout(() => load(false, true), FOLLOW_MS);
}
function bind() {
  if (jb.bound) return;
  jb.bound = true;
  new ResizeObserver(fitLayout).observe(document.getElementById("jobs-pane"));
  document.addEventListener("click", (e) => {
    if (!document.body.classList.contains("jobs-open")) return;
    if (jb.swTip.size && !(e.target.closest && e.target.closest(".jb-swtip, .jb-pname"))) { jb.swTip.clear(); render(); }
    const btn = e.target.closest ? e.target.closest(TIPS) : null;
    const inBox = e.target.closest ? e.target.closest("#jobs-pane .jb-pop") : null;
    for (const b of openTips()) if (b !== btn && !(inBox && inBox.id === b.getAttribute("aria-controls"))) tip(b, false);
    if (btn) { e.preventDefault(); tip(btn, btn.getAttribute("aria-expanded") !== "true"); }
  });
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape" || e.isComposing) return;
    if (jb.ask.size && document.body.classList.contains("jobs-open")) { jb.ask.clear(); render(); e.preventDefault(); e.stopPropagation(); return; }
    if (jb.swTip.size && document.body.classList.contains("jobs-open")) { jb.swTip.clear(); render(); e.preventDefault(); e.stopPropagation(); return; }
    const open = openTips();
    if (!open.length) return;
    for (const b of open) tip(b, false);
    open[0].focus(); e.preventDefault(); e.stopPropagation();
  }, true);
  $in("#jb-reload").addEventListener("click", () => { jb.error = null; load(true); });
}
function show(job = null, machine = "") { bind(); jb.active = true; jb.job = job; jb.jobOn = machine; if (job !== null) jb.runs.clear(); filters(); render(); load(); }   // read again each time the page opens
// first-rows.js: the server's answer, drawn before app.js is in. The reading, the tips and the Reload button come with show().
function early(data) {
  if (jb.data || jb.job !== null || data.pending || !data.jobs?.length) return false;
  jb.data = data;
  filters();
  render();
  return true;
}
function hide() { jb.active = false; jb.ask.clear(); jb.ran.clear(); jb.seq++; clearTimeout(jb.timer); for (const b of openTips()) tip(b, false); }
SalaI18n.onChange(() => { if (jb.bound) { filters(); render(); } });
function reload() { jb.error = null; jb.runs.clear(); return load(true); }   // the page's Reload; an open row's runs are read again too
return { show, hide, reload, early };
})();
