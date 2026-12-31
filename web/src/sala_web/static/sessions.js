"use strict";
/* The sessions overview, a view of index.html's main area (/agents, /usage): every live session's project, role, status,
   model and lane, from api/overview; above it, each account lane's usage limits from api/quota,
   and the API key's spend (metered and sdk lanes) from api/credit, and the
   AWS lanes' month-to-date spend (an estimate at list prices) from api/spend. The page's stream (live.js)
   says when one changed and carries the cards' answers; the timers here ask only while no stream is up, and only while shown: app.js calls overview.start() when the view opens and overview.stop() when it leaves. laneLabel
   and modelLabel come from shared.js. Everything else stays inside this closure, so nothing clashes with app.js's names. */
const overview = (() => {
// the lane cards and API spend are an admin's (access.py): for an account the server marks data-admin="0" nothing of them is asked or drawn
const mayCards = () => document.documentElement?.dataset?.admin !== "0";
const REFRESH_MS = 10000;
const QUOTA_MS = 60000;
const CREDIT_MS = 900000;  // the server asks the Admin API at most this often, so polling faster gains nothing
const QUOTA_STALE_MS = 600000;    // an answer older than this shows "as of": its refreshes have been failing
const CREDIT_STALE_MS = 1200000;
const FOLLOW_MS = 1500;           // while the server refreshes in the background, ask again this soon,
const FOLLOW_MAX = 40;            // for about a minute at most
const PLACEHOLDER_LANES = ["subscription-1", "subscription-2", "subscription-3"];  // the lanes with a quota (app.py), drawn before the first answer
const SPEND_LANES = ["aws-platform", "bedrock"];  // the lanes whose month-to-date spend api/spend counts (spend.py), in their cards' order
const SPEND_TOP = 5;                             // sessions listed on an Overview card; the lane's details page lists all
const SPEND_BRIEF_LANES = ["aws-platform", "bedrock"];       // lanes whose Overview card leaves out By model, Sessions and the "no sessions" line; the details page keeps both
const CARD_RANK = { active: 0, pending: 0, dormant: 1, unconfigured: 2 };  // the Overview's card order by the chip's state
const SPEND_STALE_MS = 900000;                   // an answer older than this shows "as of": the server counts every 5 minutes
const PLACEHOLDER_ROWS = 3;                 // a lane's usual limits: session, week, one model's week
const ROLE_RANK = { front: 1, back: 2 };  // any other role (an old registry row) ranks after back
const STATUS_DOT = { working: "busy", idle: "idle", shell: "shell", "needs input": "waiting", sleeping: "sleeping" };
const STATUS_KEY = { working: "ov.status.working", idle: "ov.status.idle", shell: "ov.status.shell", "needs input": "ov.status.needsInput", sleeping: "ov.status.sleeping", unreachable: "app.unreachable.tag" };
const statusText = (s) => (s && Object.hasOwn(STATUS_KEY, s) ? tl(STATUS_KEY[s]) : s || "");   // a status this page does not know shows as the server sent it

const sp = { laneDrag: false, laneRedraw: false, rows: [], key: null, dir: 1, timer: null, qtimer: null, ctimer: null, follow: null, tries: 0,
  qcards: [], ccard: null, scards: [], bcard: null, active: false,  // key null: the server's order (the sidebar's)
  laneIds: [],   // the lane cards' order as drawn (drawCards): the order of the Agents list's lane groups
  loaded: false, loadedAt: 0, note: null, qerr: null,    // loaded: sp.rows is an answer; note: the sessions line's key and vars; qerr: the cards' load error, so a language change draws them again
  quota: null, credit: null, spend: null, bedrock: null,  // the last answers of api/quota (its lanes), api/credit and api/spend, the details page draws its card from them; bedrock: api/bedrock-key's
  // the rows are the server's kept answer, read at keptAt; asOf: the time they say (takeOverview, load)
  kept: false, keptAt: 0, asOf: 0, hosts: {},
  lane: null };                            // the lane whose details page is open: {id, record, state, error, loaded}
// the project with its scope, as the sidebar groups them: "example/wiki"
const projectLabel = (r) => (r.projectTitle ? r.scope + "/" + r.projectTitle : "");

const cellText = {
  name: (r) => r.name,
  role: (r) => r.role || "",
  status: (r) => r.status || "",
  model: (r) => (r.model ? modelLabel(r.model) : ""),
  effort: (r) => r.effort || "",
  lane: (r) => (r.lane ? laneLabel(r.lane) : ""),
  // the board whose project record lists the agent ("none" from the server: in no record, a blank here, last either way); "a + b" is a fault, shown as it is
  board: (r) => (!r.board || r.board === "none" ? "" : r.board),
};

// the model cell's tooltip: the exact id, and for a --model alias where its version came from
const ALIAS_FROM = { launch: "ov.model.from.launch", record: "ov.model.from.record", default: "ov.model.from.default" };
// a model nothing on the pane names (no launch flag, no record, no reply: a session sala's idle wrap-up cleared) is the CLI's
// default, read from the default lane's settings.json; the effort is that file's too, shown only for the default
// model's family. A pane with its own settings file gets neither.
function modelTitle(r) {
  const a = r.modelAlias;
  if (!a) return r.modelSource === "default" ? r.model + "\n" + tl("ov.model.defaultNote") : r.model;
  const via = {
    reply: tl("ov.model.via.reply"),
    env: tl("ov.model.via.env", { env: "ANTHROPIC_DEFAULT_" + a.name.replace(/\[1m\]$/i, "").toUpperCase() + "_MODEL" }),
    catalog: tl("ov.model.via.catalog", { binary: a.binary || tl("ov.model.itsBinary") }),
  }[a.via] || tl("ov.model.via.unknown");
  const from = Object.hasOwn(ALIAS_FROM, a.from) ? tl(ALIAS_FROM[a.from]) : a.from;
  return r.model + "\n" + tl("ov.model.aliasLine", { alias: a.name, from, via })
    + (r.modelSource === "default" ? "\n" + tl("ov.model.defaultNote") : "");
}

function td(...kids) {
  const n = document.createElement("td");
  n.append(...kids);
  return n;
}
function span(cls, text, title) {
  const n = document.createElement("span");
  n.className = cls;
  n.textContent = text;
  if (title) n.title = title;
  return n;
}

// The model as a family label and a version: one colour per family, the same across its versions; any
// family other than these four is plain grey. The family's rank is the sort order (then the version).
const FAMILIES = ["fable", "opus", "sonnet", "haiku"];
function modelParts(id) {
  const label = modelLabel(id);
  const unknown = / \(version unknown\)$/.test(label);
  const fam = (/^claude-([a-z]+)-\d/.exec(id || "") || /^([a-z]+)(?:\[1m\])?$/i.exec(id || "") || [])[1];
  const family = fam && FAMILIES.includes(fam.toLowerCase()) ? fam.toLowerCase() : "other";
  const v = /^claude-[a-z]+-(\d+)(?:-(\d{1,2}))?(?!\d)/.exec(id || "");
  return { label: unknown ? label.replace(/ \(version unknown\)$/, "") : label, unknown, family,
           version: v ? [+v[1], v[2] ? +v[2] : 0] : null, wide: /\[1m\]/i.test(id || "") };
}
// effort levels from lightest to strongest; a level not in this list is shown neutral and sorts after max
const EFFORTS = ["low", "medium", "high", "xhigh", "max"];

// a column's sort value: a string, a number, or an array compared element by element; "" is a blank, last either way
const sortVal = {
  role: (r) => (r.role in ROLE_RANK ? ROLE_RANK[r.role] : 9),
  // sala before slack; a row with no surface (a back agent, no role) is blank, last either way
  surface: (r) => (r.role === "front" ? (r.surface === "slack" ? 1 : 0) : ""),
  // the family (in FAMILIES' order, others after), then the version; a version unknown after the known ones
  model: (r) => {
    if (!r.model) return "";
    const m = modelParts(r.model), f = FAMILIES.indexOf(m.family);
    return [f < 0 ? FAMILIES.length : f, m.family === "other" ? m.label.toLowerCase() : "",
            m.version ? 0 : 1, ...(m.version || [0, 0]), m.wide ? 1 : 0];
  },
  // by level, never alphabetically: low < medium < high < xhigh < max < an unknown level; none set: blank
  effort: (r) => {
    if (!r.effort) return "";
    const i = EFFORTS.indexOf(r.effort.toLowerCase());
    return [i < 0 ? EFFORTS.length : i, i < 0 ? r.effort.toLowerCase() : ""];
  },
};
function compare(va, vb) {
  if (Array.isArray(va)) {
    for (let k = 0; k < va.length; k++) {
      const c = compare(va[k], vb[k]);
      if (c) return c;
    }
    return 0;
  }
  return typeof va === "number" ? va - vb : va.localeCompare(vb, undefined, { numeric: true, sensitivity: "base" });
}

function sorted() {
  const rows = allRows().map((r, i) => ({ r, i }));  // i: the server's order, the tie-break for every column
  if (!sp.key) return rows.map((x) => x.r);
  const val = sortVal[sp.key] || cellText[sp.key];
  rows.sort((a, b) => {
    const va = val(a.r), vb = val(b.r);
    // blanks last in either direction
    if ((va === "") !== (vb === "")) return va === "" ? 1 : -1;
    const c = va === "" ? 0 : compare(va, vb);
    return c ? c * sp.dir : a.i - b.i;
  });
  return rows.map((x) => x.r);
}

// the model cell: a tinted label in the family's colour, "version unknown" beside it when no version could be read
function modelCell(r) {
  if (!r.model) return span("sp-muted", tl("ov.row.noReply"));
  const m = modelParts(r.model);
  const n = span("sp-model", "", modelTitle(r));
  n.append(span("sp-tag fam-" + m.family, m.label));
  // the space: for a screen reader. A sleeper never says it: its model is the one its wake will start (sala's answer, resolved to a version), and the words would only widen its row
  if (m.unknown && r.sleeping === undefined && !r.unreachable) n.append(" ", span("sp-warn sp-vu", tl("ov.row.versionUnknown")));
  if (r.modelSource === "default") n.append(" ", span("sp-muted sp-def", tl("ov.row.default")));
  return n;
}
// the effort cell: the level in a shade of one colour, lightest for low, strongest for max, "(default)" beside it when it is
// the CLI's default; "not set" when none
function effortCell(r) {
  if (!r.effort) return span("sp-muted", tl("ov.row.notSet"));
  const lvl = r.effort.toLowerCase();
  const tag = span("sp-tag sp-eff eff-" + (EFFORTS.includes(lvl) ? lvl : "other"), r.effort);
  if (r.effortSource !== "default") return tag;
  const n = span("", "", tl("ov.model.defaultEffortNote"));
  n.append(tag, " ", span("sp-muted sp-def", tl("ov.row.default")));
  return n;
}

// The Surface cell, the same in the Agents table, the lane page's table and a phone's card: where a front agent answers the owner, "sala" (the default, the
// key absent) or "slack", each with its own mark before the word (sala's app icon, the Slack logo: decorative, alt "", the word beside it says it); a dash for
// any other row, which a phone's card leaves out. The word stays the cell's text and the column's sort key.
const SURFACE_ICON = { sala: "static/icons/icon-192.png", slack: "static/icons/slack-logo.svg" };
function surfaceCell(r) {
  if (r.role !== "front") {
    const dash = td(span("sp-muted", "–"));
    dash.className = "ag-dash";
    return dash;
  }
  const which = r.surface === "slack" ? "slack" : "sala";
  const icon = document.createElement("img");
  icon.className = "ag-ico-" + which;
  icon.src = document.querySelector?.('meta[name="sala-icon-' + which + '"]')?.content || SURFACE_ICON[which];   // the versioned address (index.html)
  icon.alt = "";
  icon.width = icon.height = 16;
  const cell = span("ag-surf" + (which === "slack" ? " ag-slack" : ""), "");
  cell.append(icon, span("ag-surf-t", which));
  return td(cell);
}

// a role as a person reads it; a word the page does not know shows as it is
const ROLE_WORDS = { front: "app.list.roleFront", back: "app.list.roleBack" };
const roleWord = (role) => (Object.hasOwn(ROLE_WORDS, role) ? tl(ROLE_WORDS[role]) : role);

// one session's row, the same in the overview's table and in a lane's details page
// this machine's rows, then other machines' (peers.js; none unless the server names peers)
const allRows = () => sp.rows.concat(window.SalaPeers ? SalaPeers.rows() : []);
function sessionRow(r) {
  const tr = document.createElement("tr");
  const link = document.createElement("a");
  const at = r.key || r.name;   // another machine's row is opened by its key: its name may be a session's here too
  link.href = viewHref("#s=" + encodeURIComponent(at), "s/" + encodeURIComponent(at));  // opens it in this page (app.js's link handler), which leaves the overview
  link.textContent = r.name;
  link.title = r.name + "\n" + (r.projectTitle ? projectLabel(r) : tl("ov.row.unregistered"));   // the tooltip: the whole name, then the project (no column of its own)
  const st = span("sp-status " + ({ busy: "working", waiting: "waiting" }[STATUS_DOT[r.status]] || ""), "");
  const said = r.movedTo ? tl("ov.row.inOwnVm") : statusText(r.status);
  st.append(span("dot " + (STATUS_DOT[r.status] || ""), ""), span("sp-stext", said));
  // a sleeping session (its claude ended on purpose, its pane stays) says only "sleeping" here: the time it went to sleep is on its own page (the band above its conversation), so the row stays as narrow as any other
  if (r.sleeping !== undefined) {
    st.title = r.movedTo ? tl("ov.row.inOwnVmTip", { vm: r.movedTo }) : tl("ov.row.sleepingTip");
  }
  // a conversation moved into a background job: one row, the job's status above, and where it runs
  if (r.parkedJob) st.append(span("sp-muted", tl("ov.row.inJob", { job: r.parkedJob }), tl("ov.row.jobTitle")));
  tr.append(
    td(link),
    td(r.role ? span("sp-role", r.role, r.role) : span("sp-muted", tl("ov.common.none"))),
    surfaceCell(r),
    td(st),
    td(modelCell(r)),
    td(effortCell(r)),
    td(r.lane ? span("sp-pill lane-" + laneNorm(r.lane), cellText.lane(r), cellText.lane(r)) : span("sp-muted", tl("ov.common.unknown"))),
    td(cellText.board(r) ? span("sp-board", cellText.board(r), cellText.board(r)) : span("sp-muted", tl("ov.common.none"))),
  );
  if (r.machine) tr.firstElementChild.append(" ", span("hosttag", r.tag || r.machine));
  if (r.host) {   // the name without the machine the page's id carries, and the machine beside it
    link.textContent = SalaHost.bare(r.name);
    link.title = link.title.replace(r.name, SalaHost.bare(r.name));
    tr.firstElementChild.append(" ", span("hosttag", SalaHost.tag(r.host)));
  }
  return tr;
}
// A row of the Agents table is a link wherever it is pressed, so a middle-click and "open in new tab" work anywhere on it. The name's link is stretched over
// its own cell (over the whole card when the table is folded: index.html), and each other cell gets a link of its own, which takes over the cell's tooltip
// because it lies on top of the words that have it. One link stretched over the table row would not do: some Safari versions ignore `position` on a row.
function agentRow(r) {
  const tr = sessionRow(r);
  const href = tr.querySelector("a").getAttribute("href");
  for (const cell of [...tr.children].slice(1)) {
    const a = document.createElement("a");
    a.className = "ag-hit";
    a.href = href;
    a.tabIndex = -1;   // the name is the row's one stop for the keyboard and a screen reader
    a.setAttribute("aria-hidden", "true");
    const tip = cell.querySelector("[title]");
    if (tip) a.title = tip.title;
    cell.append(a);
  }
  return tr;
}
// A table here never scrolls sideways, at any width (the owner's rule; web/tests/test_table_width.py holds it). At a phone's width, and at any width where the
// columns do not fit their box, the box gets .fold and CSS (index.html, "Agents as cards") draws each row as a card, which wraps; otherwise the columns stand.
// The table is measured with the fold off (its own width: its columns' nowrap text, or the box's when they are narrower), and the check is made again when
// the box changes width (the window, the sidebar, a font arriving) and after every draw.
const PHONE = window.matchMedia("(max-width: 760px)");
const fitted = new WeakMap();   // a table -> the box width it was last fitted at, so a change of height alone (a fold) does not fit it again
function fitTable(table, force = true) {
  const wrap = table.parentElement;
  if (PHONE.matches) { wrap.classList.add("fold"); fitted.delete(table); return; }   // folded at a phone's width whatever it measures, so the page is not laid out to ask
  if (!force && fitted.get(table) === wrap.clientWidth) return;
  wrap.classList.remove("fold");
  const w = wrap.clientWidth;
  fitted.set(table, w);
  if (table.getBoundingClientRect().width > w + 0.5) wrap.classList.add("fold");
}
if (typeof ResizeObserver === "function") {
  const watch = new ResizeObserver((entries) => { for (const e of entries) fitTable(e.target.querySelector("table"), false); });
  for (const id of ["sp-table", "ld-table"]) watch.observe(document.getElementById(id).parentElement);
}
const refit = () => { for (const id of ["sp-table", "ld-table"]) { const t = document.getElementById(id); if (t) fitTable(t); } };   // the Overview table is out of the page with Advanced off (v3-advanced.js)
if (document.fonts) document.fonts.addEventListener("loadingdone", refit);   // a font that arrives changes the columns' widths, not the box's, so the observer says nothing
PHONE.addEventListener("change", refit);
function emptyRow(text) {
  const tr = document.createElement("tr");
  const c = td(text);
  c.colSpan = 8;
  c.className = "sp-empty";
  tr.append(c);
  return tr;
}

// GROUP BY (the buttons above the list; shared.js agentGroups holds the order). The choice and the folded groups are api/prefs' agentsGroup ("" is the plain
// list, the default) and agentsFolded (keys "<by>:<value>", so a fold belongs to the way of grouping it was made in); a value the page does not know reads as "".
// A group is a heading row (a button, aria-expanded) that folds and unfolds its rows; the header's sort works inside each group.
let earlyPrefs = null;   // the saved choices the first rows are drawn by, before app.js holds them (early, below)
const prefsNow = () => earlyPrefs || (typeof state !== "undefined" && state.prefs) || {};
// Advanced off. In the first rows by the saved choice: v3-advanced.js reads app.js's copy of it, which is not there yet
const dailyView = () => !!window.SalaV3Advanced && (earlyPrefs ? earlyPrefs.v3Advanced !== true : SalaV3Advanced.daily());
const groupBy = () => (AGENT_GROUPS.includes(prefsNow().agentsGroup) ? prefsNow().agentsGroup : "");
const foldedGroups = () => (Array.isArray(prefsNow().agentsFolded) ? prefsNow().agentsFolded : []);
// The projects "Group by project" draws, from the sessions app.js holds (api/sessions: state.scopes), so the groups, their titles and the
// owner's saved order are the ones that list has: "<scope> / <project>", the scope left out where it only repeats the project's name.
function projectList() {
  if (typeof orderedScopes !== "function") return [];   // before app.js has run
  return orderedScopes().flatMap((sc) => orderedGroups(sc).map((g) => ({
    key: g.key,
    title: sc.flat ? tl("app.scope.noProject") : sc.title && sc.title !== g.title ? sc.title + " / " + g.title : g.title,
    names: orderedSessions(g).map((s) => s.name),
  })));
}
function groupLabel(by, g, projects) {
  const key = g.key;
  if (by === "status") return key ? statusText(key) : tl("ov.common.unknown");
  if (by === "lane") return key ? laneLabel(key) : tl("ov.common.unknown");
  if (by === "role") return key ? roleWord(key) : tl("ov.group.noRole");
  const p = projects.find((x) => x.key === key);
  if (p) return p.title;
  const r = g.rows[0];   // a project the sessions list does not hold yet: named from the row itself
  return r.projectTitle ? r.scope + " / " + r.projectTitle : tl("app.scope.noProject");
}
const focusHeading = (k) => {
  const b = [...document.querySelectorAll("#sp-table button[data-gkey]")].find((x) => x.dataset.gkey === k);
  if (b) b.focus({ preventScroll: true });
};
function groupBody(by, g, projects) {
  const k = by + ":" + g.key, open = !foldedGroups().includes(k);
  const tb = document.createElement("tbody");
  const tr = document.createElement("tr");
  tr.className = "ag-g";
  const b = document.createElement("button");
  b.type = "button";
  b.className = "ag-gh";
  b.dataset.gkey = k;
  b.setAttribute("aria-expanded", String(open));
  b.append(span("ag-chev", ""));
  if (by === "status") b.append(span("dot " + (STATUS_DOT[g.key] || ""), ""));
  b.append(span("ag-gname", groupLabel(by, g, projects)), span("ag-gn", String(g.rows.length)));
  b.addEventListener("click", () => {
    const want = !open;   // the saved list is set to the wanted state, never flipped: another device may have changed it since
    saveList("agentsFolded", (cur) => (want ? cur.filter((x) => x !== k) : cur.includes(k) ? cur : [...cur, k]));
    render();
    focusHeading(k);   // a click does not focus a button in every browser (Safari, a scripted click), and render() made a new one: the focus stays on the heading it was on
  });
  const c = td(b);
  c.colSpan = 8;
  tr.append(c);
  tb.append(tr);
  if (open) tb.append(...g.rows.map(agentRow));
  return tb;
}
for (const b of document.querySelectorAll("#ag-bar [data-by]")) {
  b.addEventListener("click", () => {
    savePrefs({ agentsGroup: groupBy() === b.dataset.by ? "" : b.dataset.by });   // a lit button again: back to the plain list
    render();
  });
}

function render() {
  renderHosts();
  const table = document.getElementById("sp-table");   // none with Advanced off: the Agents table is not in the page (v3-advanced.js)
  if (table) renderTable(table);
  const all = allRows(), working = all.filter((r) => r.status === "working").length;
  document.getElementById("sp-count").textContent = tl("ov.row.count", { total: all.length, working }) + asOfPart();
  paintCounts();
}
// what a count of the rows says when they are not from a fresh read
const asOfPart = () => (sp.asOf ? " · " + tl("ov.row.asOf", { time: asOfText(sp.asOf) }) : "");
// a moment's time, with its date when it is not today's
function asOfText(ms) {
  const d = new Date(ms);
  return (zoneDay.format(d) === zoneDay.format(new Date()) ? "" : zoneDate.format(d) + " ") + zoneTime.format(d);
}
// The Machines and Usage pages hide the Agents list, so its api/overview is not polled there. The fleet line
// still shows on Usage analysis: they are then drawn from the session list app.js reads anyway (the same sessions, with its own status word)
const agentsShown = () => !["machines", "usage"].includes(document.getElementById("overview-pane").dataset.tab);
function paintCounts() {
  const rows = agentsShown() ? allRows() : liveSessions().map((s) => ({ status: s.status === "waiting" ? "needs input" : s.status }));
  if (window.SalaV3Advanced) SalaV3Advanced.fleet(rows);   // the one line of the fleet
  if (!agentsShown() && rows.length) window.SalaLate?.drawn();   // with Advanced off that line is what the Overview shows (app.js SalaLate)
}
let projectsDrawn = "";   // the projects the table was last grouped by, "" when it is not grouped by project
// app.js has a new sessions list or a new saved order: the table grouped by project is drawn again if that changed its groups
function regroup() {
  if (!agentsShown()) paintCounts();
  if (sp.loaded && groupBy() === "project" && JSON.stringify(projectList()) !== projectsDrawn) render();
}
function renderTable(table) {
  const rows = sorted();
  const by = groupBy();
  const projects = by === "project" ? projectList() : [];
  projectsDrawn = by === "project" ? JSON.stringify(projects) : "";
  const held = table.contains(document.activeElement) && document.activeElement.dataset.gkey;   // a redraw keeps the focus on the heading it was on
  for (const tb of table.querySelectorAll("tbody")) tb.remove();
  if (by && rows.length) table.append(...agentGroups(rows, by, sp.laneIds, projects, sp.key !== null).map((g) => groupBody(by, g, projects)));
  else {
    const body = document.createElement("tbody");
    body.append(...rows.map(agentRow));
    if (!rows.length) body.append(emptyRow(tl("ov.row.noSessions")));
    table.append(body);
  }
  if (held) focusHeading(held);
  for (const b of document.querySelectorAll("#ag-bar [data-by]")) b.setAttribute("aria-pressed", String(b.dataset.by === by));
  fitTable(table);
  for (const th of document.querySelectorAll("#sp-table th")) {
    th.setAttribute("aria-sort", th.dataset.key === sp.key ? (sp.dir > 0 ? "ascending" : "descending") : "none");
  }
}

// the line above the table: what the last load said, kept as a key with its values so a language change words it again
// a machine whose rows may be missing or old, or that takes no writes: named, never left out in silence
function renderHosts() {
  const box = document.getElementById("sp-hosts");
  if (!box) return;
  const all = Object.entries({ ...(window.SalaPeers ? SalaPeers.errors() : {}), ...sp.hosts });
  const drawn = JSON.stringify([SalaI18n.lang, all]);
  if (box.dataset.drawn === drawn) return;   // an open detail stays open over a poll
  box.dataset.drawn = drawn;
  box.replaceChildren(...all.map(([machine, why]) => {
    const older = why === "older";
    return el("details", {},
      el("summary", { text: tl(older ? "ov.host.other" : "ov.host.unread", { machine }) }),
      el("span", { text: older ? tl("ov.host.otherTip") : tl("ov.host.unreadTip", { why }) }));
  }));
}
function renderNote() {
  const note = document.getElementById("sp-note");
  if (!note) return;   // none with Advanced off: the line sits in the Agents panel, which is not in the page (v3-advanced.js)
  note.className = "sp-note" + (sp.note && sp.note.bad ? " error" : "");
  note.textContent = sp.note ? tl(sp.note.key, sp.note.vars) : "";
}
// GET api/overview's answer, read or brought by the page's stream
// `asOf` (ms) is on the server's kept answer alone (?cached=1); `stale` with it says the rows are older than a poll, and the count line says as of when.
// Kept rows whose fresh read failed say their time however young they are, on the Overview and on a lane's page, beside the failure (load)
function takeOverview(data) {
  if (data.asOf !== undefined && sp.loaded && !sp.kept) return;   // a fresh answer is on screen already
  holdRows(data);
  sp.loaded = true;
  sp.loadedAt = sp.asOf || Date.now();
  window.SalaLate?.drawn();   // runs after the drawing below is painted (app.js)
  renderNote();
  render();
  laneRender();
  if (!sp.lane && agentsShown() && typeof perfShown === "function") { perfShown("overview:rows"); perfShown("overview:painted"); }
}
// an answer of api/overview into what render and renderNote draw from
function holdRows(data) {
  sp.kept = data.asOf !== undefined;
  sp.keptAt = data.asOf || 0;
  sp.asOf = data.stale ? data.asOf : 0;
  sp.rows = (data.sessions || []).map(SalaHost.row);
  sp.note = data.rolesError ? { key: "ov.err.roles", vars: { error: data.rolesError } } : null;
  sp.hosts = data.hostErrors || {};
}
// first-rows.js: the rows of the server's kept answer, drawn before app.js is in, in the saved grouping and folds. False, and nothing drawn, when they cannot
// be drawn as app.js will draw them: grouped by project, whose groups are app.js's. The list is not "loaded" yet: start() reads it as it always does.
function early(data, prefs) {
  earlyPrefs = prefs;
  if (sp.loaded || groupBy() === "project" || !data.sessions?.length) return false;
  if (!sp.ccard) placeholders();   // the lane cards' slots, so the rows stand where they will stay
  holdRows(data);
  renderNote();
  render();
  return true;
}
const hand = () => { earlyPrefs = null; };   // app.js is in: its prefs decide from here
async function load() {
  const done = window.SalaLive?.reading?.("overview");
  try {
    // the first ask takes what the server read last, at once (the same address index.html asks early); a fresh read follows it
    const first = !sp.loaded;
    const r = await fetch(first ? "api/overview?cached=1" : "api/overview", { cache: "no-store" });
    if (!r.ok) throw new Error("HTTP " + r.status);
    takeOverview(await r.json());
    done?.();
    if (first && sp.kept) return load();
    return true;
  } catch (e) {
    sp.note = { key: "ov.err.sessions", vars: { msg: e.message }, bad: true };
    renderNote();
    if (sp.kept) { sp.asOf = sp.keptAt; render(); }
    laneRender();
    return false;
  }
}

// app.js: the Agents tab shows again. Its list is not polled while another tab shows, so rows older than one poll stay unseen until the new ones are in.
function back() {
  const table = document.getElementById("sp-table");
  if (Date.now() - sp.loadedAt > REFRESH_MS) table.style.visibility = "hidden";
  return load().finally(() => { table.style.visibility = ""; });
}

// a header click sorts by that column, a second reverses it, a third goes back to the sidebar's order
for (const th of document.querySelectorAll("#sp-table th")) {
  th.querySelector("button").addEventListener("click", () => {
    const k = th.dataset.key;
    if (sp.key !== k) { sp.key = k; sp.dir = 1; }
    else if (sp.dir > 0) sp.dir = -1;
    else sp.key = null;
    render();
  });
}

// "Resets 7:10 PM" today, "Resets Wed 2:00 PM" within 7 days (a weekly limit), with the date further out; in the SALA_TZ zone (shared.js zoneFormat)
const zoneDay = zoneFormat("en-CA", { year: "numeric", month: "2-digit", day: "2-digit" });
const zoneTime = zoneFormat(SalaI18n.locale, { hour: "numeric", minute: "2-digit" });
const zoneWeekday = zoneFormat(SalaI18n.locale, { weekday: "short" });
const zoneDate = zoneFormat(SalaI18n.locale, { month: "short", day: "numeric" });
const zoneDayParts = zoneFormat(SalaI18n.locale, { weekday: "short", month: "short", day: "numeric" });
// the weekday with the date: "Wed Jan 14"; in Korean the formatter's own order (month, day, weekday)
const zoneWeekdayLong = zoneFormat(SalaI18n.locale, { weekday: "long" });
const weekdayOnly = (d) => (SalaI18n.lang === "ko" ? zoneWeekdayLong.format(d) : zoneWeekday.format(d));   // a bare "Mon" reads well in English; in Korean the short form is one syllable, the full name is clear
const weekdayDate = (d) => (SalaI18n.lang === "ko" ? zoneDayParts.format(d) : zoneWeekday.format(d) + " " + zoneDate.format(d));
function resetsText(iso) {
  // to the nearest minute: the endpoint gives 04:59:59.6 for a 05:00 reset, which would read "1:59 PM"
  const d = new Date(Math.round(Date.parse(iso) / 60000) * 60000);
  if (!iso || isNaN(d)) return "";
  const now = new Date();
  if (zoneDay.format(d) === zoneDay.format(now)) return tl("ov.resets", { when: zoneTime.format(d) });
  const lead = d - now < 7 * 86400000 ? weekdayOnly(d) : weekdayDate(d);
  return tl("ov.resets", { when: lead + " " + zoneTime.format(d) });
}

function div(cls, text) {
  const n = document.createElement("div");
  n.className = cls;
  if (text != null) n.textContent = text;
  return n;
}

// a check that failed, under the head. With a saved answer it is a quiet line in the muted colour: the
// numbers stay, so it says what happened in plain words, their time and the next try; red only when there is nothing
// to show. What happened comes from errorKind, never from the server's own words for a failed check (they name the
// endpoint and its status; those are the line's tooltip). A sign-in problem is already said in plain words, as is.
function quotaError(q) {
  const saved = !!q.fetchedAt;
  const kind = q.errorKind || "failed";
  const line = div("q-err" + (saved ? " q-soft" : ""));
  let text = kind === "rate_limited" ? tl("ov.q.limiting") : kind === "sign_in" ? q.error : kind === "refused" ? tl("ov.q.refused") : tl("ov.q.failed");
  if (saved) text = tl(kind === "sign_in" ? "ov.q.asOfDot" : "ov.q.asOfSemi", { text, when: whenText(new Date(q.fetchedAt).toISOString()) });
  if (kind !== "sign_in" && q.nextTry) text = tl("ov.q.nextTry", { text, when: whenText(new Date(q.nextTry).toISOString()) });
  line.textContent = text;
  if (kind === "failed") line.title = q.error;
  return line;
}

// A DORMANT LANE (sala's lane-state.tsv, read by the server): the card keeps the head an active card has (the
// lane's pill; its plan name is on the details page) with one muted line under it, "No seat since Mon Jan 5th" and a "dormant" chip in the head (laneChip); the server asks
// Anthropic nothing for it. The day is in the SALA_TZ zone, the way every date here is read. (A per-use lane, api or aws-platform or bedrock, is not this
// card: it keeps its spend figures and the same line, see dormantNote.)
// `fmt` is the day formatter: the page's zone by default, kstDayParts for a figure whose month is cut in KST.
const kstDayParts = {   // always Asia/Seoul (zoneFormat would swap in the page's zone)
  get: () => new Intl.DateTimeFormat(typeof SalaI18n.locale === "function" ? SalaI18n.locale() : SalaI18n.locale, { weekday: "short", month: "short", day: "numeric", timeZone: "Asia/Seoul" }),
  format(d) { return this.get().format(d); },
  formatToParts(d) { return this.get().formatToParts(d); },
};
function dayWords(iso, fmt = zoneDayParts) {  // "Mon Jan 5th"; in Korean the month, day and weekday
  const d = new Date(Date.parse(iso));
  if (!iso || isNaN(d)) return "";
  if (SalaI18n.lang === "ko") return fmt.format(d);
  const p = Object.fromEntries(fmt.formatToParts(d).map((x) => [x.type, x.value]));
  const n = Number(p.day), tens = n % 100;
  const suf = tens >= 11 && tens <= 13 ? "th" : { 1: "st", 2: "nd", 3: "rd" }[n % 10] || "th";
  return p.weekday + " " + p.month + " " + n + suf;
}
// "Details ›" at the right end of a card's head: the lane's details page, /lane/<id>; app.js follows it
function detailsLink(lane) {
  const a = document.createElement("a");
  a.className = "q-details";
  a.href = viewHref("#lane=" + encodeURIComponent(lane), "lane/" + encodeURIComponent(lane));
  a.textContent = tl("ov.details");
  a.setAttribute("aria-label", tl("ov.detailsOf", { lane: laneLabel(lane) }));
  return a;
}
// The lane's status chip, left of "Details ›" in a card's head: a pill in the same style as the lane's
// label (sp-pill), its words lower case like the labels: "active" (green), "dormant" (grey), "not configured" (grey outline). Derived from what the card already holds, no state of its own: dormant is sala's
// record (lane-state.tsv, the answer's `dormant`); not configured is a lane with no sign-in file (the usage answer) or no
// Admin API key (the spend answer); anything else that answers is active. NOT_CONFIGURED_WORDS are the server's own words
// for those two (quota.py NO_SIGN_IN, credit.py NO_KEY; a test holds them together). While the first answer is still on its
// way the chip is an invisible stand-in of the same size ("pending"), so a card never says active before it knows and the
// head does not change height when the answer lands.
const NOT_CONFIGURED_WORDS = ["no sign-in on this lane", "No Admin API key on this machine."];
const CHIP_WORDS = { active: "ov.chip.active", dormant: "ov.chip.dormant", unconfigured: "ov.chip.unconfigured", pending: "ov.chip.active" };
function laneChip(state) {
  if (!CHIP_WORDS[state]) return null;
  const chip = span("sp-pill lane-chip lane-chip-" + state, tl(CHIP_WORDS[state]));   // a pill in the lane label's own style
  if (state === "pending") chip.setAttribute("aria-hidden", "true");
  return chip;
}
// the chip and "Details ›" travel together at the head's right end: when a narrow card wraps its head, the pair wraps as one
// and keeps the right end, the link never left alone on a second row
// On the lane's details page (page = true) the head has no right end at all: the lane's
// state is the pill beside the lane's name in the page head, and the link to the page itself has nothing to open. No chip, no
// link, no empty stand-in: headEnd returns null, and a caller appends it only when there is one (headWith).
function headEnd(lane, state, page) {
  if (page) return null;
  const end = span("q-head-end", "");
  const chip = laneChip(state);
  if (chip) end.append(chip);
  if (!dailyView()) end.append(detailsLink(lane));   // with Advanced off: no link to a lane's page
  return end;
}
function headWith(head, lane, state, page) {   // append the head's right end, if the card has one
  const end = headEnd(lane, state, page);
  if (end) head.append(end);
}
function chipState(a, known) {  // a: the card's answer (quota or credit); known: the lane's state from its details page, if loaded
  if (a.dormant || (known && known.state === "dormant")) return "dormant";
  if ((a.error && NOT_CONFIGURED_WORDS.includes(a.error)) || a.configured === false || (known && known.state === "not set up")) return "unconfigured";
  if (a.pending && !a.fetchedAt && !a.error) return "pending";   // the first answer is still on its way
  return "active";
}
// the line under a dormant head: the reason as a sentence, then the day since, "Usage check refused since Tue Jan 6th"
const REASON_WORDS = { "credit used up": "ov.reason.creditUsedUp", "usage check refused": "ov.reason.usageCheckRefused", "login no longer reports max": "ov.reason.loginNotMax", "monthly api usage cap": "ov.reason.monthlyCap", "no seat": "ov.reason.noSeat", "set by hand": "ov.reason.setByHand" };   // the reasons sala writes itself (watch.sh ld_signal, lane.sh by hand), by lower-case key
// A reason set by hand can end in its own "(who, day)" (sala lane dormant api --reason "… (Alex, Tue Jan 6th)"); the card
// says the day itself, so that last parenthesised part goes, once: "Usage check refused (…)" reads "Usage check refused".
function reasonText(reason) {
  const r = String(reason || "").replace(/\s*\([^()]*\)\s*$/, "").trim();
  return r ? (Object.hasOwn(REASON_WORDS, r.toLowerCase()) ? tl(REASON_WORDS[r.toLowerCase()]) : capFirst(r)) : "";
}
function dormantLine(d) {
  const r = reasonText(d.reason);
  const when = dayWords(d.since);
  return r ? (when ? tl("ov.dormant.since", { reason: r, when }) : r) : when ? tl("ov.dormant.sinceOnly", { when }) : "";
}
// A PER-USE LANE (api, aws-platform, bedrock) KEEPS ITS FIGURES WHEN DORMANT: the card is the active card (its
// "This month" figure and its estimate or updated line) with the chip "dormant" and the dormant line, the reason and the day,
// under the head. A subscription lane's card (limits, not spend) stays the head and one line (dormantCard).
function dormantNote(d) {
  return div("q-dormant-line", dormantLine(d));
}
// EVERY CARD ENDS WITH ONE LINE, "updated 7 min ago": the time of the card's last GOOD reading, never of a try
// that failed. A card's note (the dormant reason, an error or soft note, a "not counted" warning) is the line directly above it,
// under the figures. The time is the answer's own fetchedAt (the server's swr.py cache: when the figures were last read); an
// answer that carries none (a lane that never answered) says "updated unknown", never a time of ours. The words come from
// agoLine (shared.js: "as of" instead of "updated" past staleMs, when the refreshes are failing); app.js ages them on its
// 30-second tick (data-t, data-stale); the exact time (with the zone's label) is the tooltip.
function updatedFoot(t, staleMs) {
  const f = div("c-line c-foot c-updated");
  if (typeof t === "number" && isFinite(t) && t > 0) {
    f.dataset.t = String(t);
    f.dataset.stale = String(staleMs);
    f.textContent = agoLine(t, staleMs);
    const d = new Date(t);
    f.title = dayWords(d.toISOString()) + " " + zoneTime.format(d) + " " + zoneLabel(d);
  } else {
    f.textContent = tl("ov.foot.unknown");
    f.title = tl("ov.foot.unknownTitle");
  }
  return f;
}
// the same line, empty, for a card still waiting for its first answer: the answer lands without moving the cards below
const pendingFoot = () => div("c-line c-foot c-updated", " ");
// The card's closing lines (the "not counted" warnings, the notes, the updated line) sit at the bottom of the card: the cards of a
// row share one height, so the first of those lines takes the free room above it (q-end, sessions.css) and the closing lines of
// neighbouring cards sit on one level, the note right above the time.
const END_KINDS = ".c-warn, .q-dormant-line, .q-err, .c-updated";
function pinEnd(card) {
  const kids = [...card.children];
  let i = kids.length;
  while (i > 0 && kids[i - 1].matches(END_KINDS)) i--;
  if (i < kids.length) kids[i].classList.add("q-end");
  return card;
}
const quotaCard = (...args) => pinEnd(quotaCardBody(...args));
const creditCard = (...args) => pinEnd(creditCardBody(...args));
const spendCard = (...args) => pinEnd(spendCardBody(...args));
function dormantCard(lane, d, headKids, page, fetchedAt) {  // headKids: the head's spans, as the active card builds them; page: on the details page; fetchedAt: the last good reading, if the server kept one
  const card = div("q-card q-dormant lane-" + lane);
  const head = div("q-head");
  head.append(...headKids);
  headWith(head, lane, "dormant", page);
  card.append(head, div("q-dormant-line", dormantLine(d)), updatedFoot(fetchedAt, QUOTA_STALE_MS));
  return card;
}

// The plan name ("Max (20x)", "Team", "API (metered)") beside the lane's pill is the details page's (opts.plan): the
// Overview's head is the pill, the chip and "Details ›", which are the same on every card and never wrap.
function quotaCardBody(q, known, opts = {}) {
  if (q && q.lane !== laneNorm(q.lane)) q = { ...q, lane: laneNorm(q.lane) };
  if (q.dormant) return dormantCard(q.lane, q.dormant, [span("sp-pill lane-" + q.lane, laneLabel(q.lane)), ...(opts.plan && q.plan ? [span("q-plan", q.plan)] : [])], opts.page, q.fetchedAt);
  const card = div("q-card lane-" + q.lane);
  const head = div("q-head");
  head.append(span("sp-pill lane-" + q.lane, laneLabel(q.lane)));
  if (opts.plan && q.plan) head.append(span("q-plan", q.plan));
  headWith(head, q.lane, chipState(q, known), opts.page);
  card.append(head);
  // a peer's readings (quota.py, "peer"), and none yet for this lane: one line, no figures and no time
  if (q.peer && !q.pending && !(q.limits || []).length) {
    card.append(div("q-reset", tl("ov.noReading")));
    return card;
  }
  // no answer yet (a first start): the rows a lane usually has, drawn quietly, so the grid keeps its size
  if (q.pending && !q.error) {
    card.classList.add("q-pending");
    for (let i = 0; i < PLACEHOLDER_ROWS; i++) {
      const row = div("q-row");
      const name = div("");
      name.append(div("q-name", "\u00a0"), div("q-reset", "\u00a0"));
      const bar = div("q-bar");
      bar.append(div("q-fill"));
      row.append(name, bar, div("q-pct", "\u2014"));
      card.append(row);
    }
    card.append(pendingFoot());
    return card;
  }
  if (q.stale) card.classList.add("q-stale");   // the figures are old or the last check was refused (quota.py is_stale): "stale" in place of each figure
  for (const l of q.limits || []) {
    const pct = typeof l.percent === "number" && !q.stale ? Math.max(0, Math.min(100, l.percent)) : null;
    const sev = q.stale || !l.severity || l.severity === "normal" ? "" : l.severity === "warning" ? " warning" : " bad";
    const row = div("q-row" + sev);
    const name = div("");
    const shown = limitLabel(l.label);
    name.append(div("q-name", shown), div("q-reset", q.peer && pct == null ? "" : resetsText(l.resetsAt)));   // a peer's reading past its reset: no past time
    const bar = div("q-bar");
    const fill = div("q-fill");
    fill.style.width = (pct ?? 0) + "%";
    bar.append(fill);
    bar.setAttribute("role", "progressbar");
    bar.setAttribute("aria-label", shown);
    if (pct != null) bar.setAttribute("aria-valuenow", String(Math.round(pct)));
    row.append(name, bar, div("q-pct", q.stale ? tl("ov.q.stale") : pct == null ? tl("ov.common.unknown") : tl("ov.q.used", { pct: Math.round(pct) })));
    if (q.peer) /** @type {HTMLElement} */ (row.lastChild).dataset.window = l.label === "Current session" ? "five" : l.label === "This week" ? "week" : "model";   // what the phone's strip chooses by
    if (pct != null) {   // the phone's chip strip shows the figure alone, and a peer's reading over an hour old with its age
      const age = q.peer && Date.now() - l.readAt > 3600000 ? " (" + relTime(l.readAt) + ")" : "";
      const fig = /** @type {HTMLElement} */ (row.lastChild);
      fig.dataset.short = Math.round(pct) + "%" + age;
      if (age) fig.dataset.aged = "1";
    }
    card.append(row);
  }
  if (!q.error && !(q.limits || []).length) card.append(div("q-reset", tl("ov.q.noLimits")));
  if (q.error) card.append(quotaError(q));   // the note sits under the rows, directly above the last line
  card.append(updatedFoot(q.fetchedAt, QUOTA_STALE_MS));
  return card;
}

// the API key's spend (metered and sdk lanes bill the same key; the Admin API cannot tell them apart): today and this
// month in the SALA_TZ zone. Complete UTC days come exact from the cost report; the latest hours, which it does not have yet, are
// estimated from the hourly usage report, and the card says so.
const compact = { format: (n) => SalaI18n.number(n, { notation: "compact", maximumFractionDigits: 1 }) };
const TOKEN_TYPE = {
  uncached_input_tokens: "ov.kind.input", output_tokens: "ov.kind.output", cache_read_input_tokens: "ov.kind.cacheRead",
  "cache_creation.ephemeral_5m_input_tokens": "ov.kind.cacheWrite5m",
  "cache_creation.ephemeral_1h_input_tokens": "ov.kind.cacheWrite1h", web_search_requests: "ov.kind.search",
};
// a failed request's note is kept as a key with its text, so a language change words it again; a server answer's own error stays as it came
const errText = (x) => (x.local ? tl(x.local.key, { msg: x.local.msg }) : x.error);
const usd = (n) => "$" + Math.abs(n).toFixed(2);
// "6:13 PM" today, "Wed 6:13 PM" within a week either way, "Wed Jan 14 6:13 PM" further; in the SALA_TZ zone
function whenText(iso) {
  const d = new Date(Date.parse(iso));
  if (!iso || isNaN(d)) return "";
  const now = new Date();
  if (zoneDay.format(d) === zoneDay.format(now)) return zoneTime.format(d);
  const day = Math.abs(d - now) < 7 * 86400000 ? weekdayOnly(d) : weekdayDate(d);
  return day + " " + zoneTime.format(d);
}

// The API cards' period rows (metered and sdk, aws-platform, bedrock): "This week", "Last week", "This month to date" and "Last month", one
// c-k / c-v pair each, a dash where the figure is not there (never measured, or an answer from before the rows existed): extra is the rows above
// them ("Spent today"). d: the answer's weekUsd, lastWeekUsd, monthUsd and lastMonthUsd.
const WEEK_WHY = { noCount: "ov.c.weekNoCount", noReset: "ov.c.weekNoReset" };
function periodFigs(d, fmt, has, extra = []) {
  const figs = div("c-figs c-periods");
  const rows = [...extra, [tl("ov.c.thisWeek"), d.weekUsd, "c-week"], [tl("ov.c.lastWeek"), d.lastWeekUsd, "c-lastweek"],
    [tl("ov.c.monthToDate"), d.monthUsd, "c-month"], [tl("ov.c.lastMonth"), d.lastMonthUsd, "c-lastmonth"]];
  for (const [k, v, cls] of rows) {
    const f = div("c-fig " + cls);
    // a week the server could not know says why (weekNote), in place of the dash
    const why = !(has && typeof v === "number") && (cls === "c-week" || cls === "c-lastweek") && WEEK_WHY[d.weekNote];
    f.append(span("c-k", k), span("c-v", has && typeof v === "number" ? fmt(v) : why ? tl(why) : "—"));
    figs.append(f);
  }
  return figs;
}
// which week the rows mean: "Weeks start Wed 2:00 PM", from the server's week start (the weekly reset of the ultra card, else Monday 00:00 KST),
// in the SALA_TZ zone. One line, cut with an ellipsis on a narrow card; blank (a no-break space: the same height) while there is no answer
function weeksLine(d) {
  if (typeof d.weekStart !== "number") return div("c-line c-foot c-weeks", " ");
  const at = new Date(d.weekStart * 1000);
  const line = div("c-line c-foot c-weeks", tl("ov.c.weeksStart", { when: weekdayOnly(at) + " " + zoneTime.format(at) }));
  line.title = line.textContent;
  return line;
}

// The quota limits' names come from the server in English ("This week", "Fable this week", "Current session"): said in the page's language here
function limitLabel(label) {
  if (label === "This week") return tl("ov.q.limitWeek");
  if (label === "Current session") return tl("ov.q.limitSession");
  const m = /^(.+) this week$/.exec(label || "");
  return m && m[1] !== "Scoped" ? tl("ov.q.limitScoped", { model: m[1] }) : label;
}

function creditCardBody(c, opts = {}) {  // opts.known: the lane's state from its details page, when that page draws the card; opts.plan: the plan name beside the pills (the details page's)
  // the Billing link belongs to the lane's details page (opts.billing), not to the Overview card
  // dormant: the same card, with the dormant line under the head and the figures the Admin API gives, as when active
  const plan = opts.plan ? [span("q-plan", "API (metered)")] : [];
  const card = div("q-card c-card lane-api" + (c.dormant ? " q-dormant" : ""));
  const head = div("q-head");
  head.append(span("sp-pill lane-api", LANE_LABEL.api), span("sp-pill lane-sdk", LANE_LABEL.sdk), ...plan);
  headWith(head, "api", chipState(c, opts.known), opts.page);
  if (opts.billing) {
    // the billing page is always linked on the details page, also when the figures could not be read
    const bill = document.createElement("a");
    bill.className = "c-bill";
    bill.href = c.consoleUrl || "https://platform.claude.com/settings/billing";
    bill.target = "_blank";
    bill.rel = "noopener";
    bill.textContent = tl("ov.c.billing");
    head.append(bill);
  }
  card.append(head);
  const has = typeof c.todayUsd === "number" && typeof c.monthUsd === "number";
  // the notes come under the figures, directly above the last line: the dormant reason, then the error
  const notes = () => [...(c.dormant ? [dormantNote(c.dormant)] : []), ...(c.error ? [div("q-err", has ? tl("ov.c.refreshFailed", { error: errText(c) }) : errText(c))] : [])];
  if (!has && !(c.pending && !c.error)) {
    card.append(...notes());
    if (c.dormant) card.append(div("c-line", tl("ov.c.usageUnavailable")));   // the figures cannot be had: said beside the reason, not left blank
    card.append(updatedFoot(c.fetchedAt, CREDIT_STALE_MS));
    return card;
  }
  if (!has) card.classList.add("q-pending");  // no answer yet: the same rows, quietly, until the first refresh lands

  card.append(periodFigs(c, usd, has, [[tl("ov.c.spentToday"), c.todayUsd, "c-today"]]), weeksLine(c));

  // the latest hours are priced from usage until the cost report has their day: labelled, with the hours they cover
  const foot = div("c-line c-foot c-estline");
  const parts = has ? [] : [tl("ov.c.notYet")];
  if (has && c.estimatedFrom && c.monthEstimatedUsd > 0) {
    const est = span("c-est", tl("ov.c.estimated", { usd: usd(c.monthEstimatedUsd), range: whenText(c.estimatedFrom) +
      (c.usageThrough ? "–" + whenText(c.usageThrough) : "") }));
    parts.push(est);
  }
  parts.forEach((p, i) => foot.append(...(i ? [" · ", p] : [p])));
  foot.title = foot.textContent;  // one line, cut with an ellipsis on a phone: the whole of it on hover
  if (parts.length) card.append(foot);
  // tokens the cost report has no rate for yet are priced at list prices and counted in the figures: one quiet line says so, and the
  // rows are on the details page (unratedCard), never a token list here. Tokens no list price covers either are in no figure:
  // a short notice, also pointing at the details page
  if (has && (c.listPriced || []).length) card.append(div("c-line c-listest", tl("ov.c.listPriceEst")));
  if ((c.unpriced || []).length) card.append(div("c-line c-warn", tl(opts.page ? "ov.c.notCountedSomeBelow" : "ov.c.notCountedSome")));
  card.append(...notes());
  card.append(has ? updatedFoot(c.fetchedAt, CREDIT_STALE_MS) : pendingFoot());
  return card;
}

// The details page's table of the usage the cost report has no rate for yet: what the card's figures count at list prices (api/credit's
// listPriced: model, type, tokens, USD for the month), a model's rows that round to $0.00 merged into one ("input · output"), a
// total row, and then, outside the total, the tokens no list price covers (unpriced), marked "not counted". Null when there is nothing.
const unratedRows = (c) => {
  const kindOf = (t) => (Object.hasOwn(TOKEN_TYPE, t) ? tl(TOKEN_TYPE[t]) : t);
  const order = Object.keys(TOKEN_TYPE);
  const small = new Map(), rows = [];
  for (const r of c.listPriced || []) {
    if (r.usd >= 0.005) { rows.push({ ...r, kind: kindOf(r.type) }); continue; }
    if (!small.has(r.model)) small.set(r.model, []);
    small.get(r.model).push(r);
  }
  for (const [model, rs] of small) {
    rs.sort((a, b) => order.indexOf(a.type) - order.indexOf(b.type));
    rows.push({ model, kind: rs.map((r) => kindOf(r.type)).join(" · "), count: rs.reduce((n, r) => n + r.count, 0), usd: rs.reduce((n, r) => n + r.usd, 0), small: true });
  }
  // a model's rows together (the model with the most spent first), the most tokens first within it, a merged $0.00 row last
  const spent = new Map();
  for (const r of rows) spent.set(r.model, (spent.get(r.model) || 0) + r.usd);
  return rows.sort((a, b) => spent.get(b.model) - spent.get(a.model) || (a.model < b.model ? -1 : a.model > b.model ? 1 : 0) || (a.small ? 1 : 0) - (b.small ? 1 : 0) || b.count - a.count);
};
function unratedCard(c) {
  const rows = unratedRows(c), none = c.unpriced || [];
  if (!rows.length && !none.length) return null;
  const card = div("q-card c-card ur-card");
  const h = document.createElement("h3");
  h.className = "ur-h";
  h.textContent = tl("ov.unrated.title");
  h.append(" ", expEl("ov.unrated.note"));   // the explainer behind the (?) beside the heading
  card.append(h);
  const table = document.createElement("table");
  table.className = "ur-table";
  const cell = (tag, text, cls) => { const e = document.createElement(tag); e.textContent = text; if (cls) e.className = cls; return e; };
  const tr = (...cells) => { const r = document.createElement("tr"); r.append(...cells); return r; };
  const head = document.createElement("thead");
  head.append(tr(cell("th", tl("ov.unrated.model")), cell("th", tl("ov.unrated.kind")), cell("th", tl("ov.unrated.tokens"), "n"), cell("th", tl("ov.unrated.cost"), "n")));
  const body = document.createElement("tbody");
  for (const r of rows) body.append(tr(cell("td", modelLabel(r.model)), cell("td", r.kind), cell("td", compact.format(r.count), "n"), cell("td", usd(r.usd), "n")));
  if (rows.length) body.append(tr(cell("td", tl("ov.unrated.total")), cell("td", ""), cell("td", compact.format(rows.reduce((n, r) => n + r.count, 0)), "n"), cell("td", usd(rows.reduce((n, r) => n + r.usd, 0)), "n")));
  if (rows.length) body.lastChild.className = "ur-sum";
  for (const u of none) body.append(tr(cell("td", u.model ? modelLabel(u.model) : ""), cell("td", Object.hasOwn(TOKEN_TYPE, u.type) ? tl(TOKEN_TYPE[u.type]) : u.type),
    cell("td", compact.format(u.count), "n"), cell("td", tl("ov.unrated.notCounted"), "n ur-none")));
  table.append(head, body);
  card.append(table);
  return card;
}

// THE AWS LANES' SPEND: the aws-platform and bedrock lanes have no usage or cost API we can read, so the server
// counts the month's spend from this machine's own transcripts (spend.py) and the card says what it is: an ESTIMATE AT LIST
// PRICES, the KST month from the day shown. The real bill can differ. One card per lane: the figure, the models (name, $,
// share), the sessions on the lane (name linked while it runs, $, share; the top few on the Overview, all on the details
// page), what could not be counted in plain words, and when it was counted. A lane that cannot be counted says so in the card.
const usdEst = (n) => (n > 0 && n < 0.005 ? "<$0.01" : usd(n));
const shareText = (x) => (typeof x !== "number" ? "" : x > 0 && x < 0.005 ? "<1%" : Math.round(x * 100) + "%");
// THE API SPEND LIMIT STRIP (the aws-platform Overview card): one line under the figure, "Limit $1,000 · Tier 3 · Paused until Tue Dec 1st",
// from Anthropic's "Monthly Claude API Spend Exceeding Thresholds" emails (the server's api_limit: spend.py read_api_limit, kept by the
// briefing job). It never wraps: a narrow card cuts its end with an ellipsis, and the title is the whole text with the pause instant in
// the SALA_TZ zone, the email's date and the source. A newest email more than 14 days old (api_limit.stale) keeps the figures and
// adds a second line, "as of <that email's day>, no newer email"; after the pause instant "Pause ended <day>" replaces "Paused until".
// No api_limit (null: no email, an unreadable file) draws nothing.
const limitAmount = (n) => "$" + n.toLocaleString("en-US", { maximumFractionDigits: 2 });
const dayTime = (d) => dayWords(d.toISOString()) + " " + zoneTime.format(d) + " " + zoneLabel(d);
function limitStrip(l) {
  if (!l || typeof l.limit !== "number" || typeof l.tier !== "number") return [];
  const until = new Date(Date.parse(l.pausedUntil)), sent = new Date(Date.parse(l.emailDate));
  if (isNaN(until) || isNaN(sent)) return [];
  const amount = limitAmount(l.limit);
  const tier = tl("ov.l.tier", { tier: l.tier });
  const ended = l.pauseEnded === true;
  const pause = tl(ended ? "ov.l.pauseEnded" : "ov.l.pausedUntil", { when: dayWords(until.toISOString()) });
  const title = tl(ended ? "ov.l.tipEnded" : "ov.l.tipPaused", { amount, tier, when: dayTime(until) }) + " "
    + tl("ov.l.tipSource", { org: l.org ? " (" + l.org + ")" : "", when: dayTime(sent) })
    + (l.stale ? " " + tl("ov.l.tipStale", { days: l.staleDays }) : "");
  const bold = (t) => { const b = document.createElement("b"); b.textContent = t; return b; };
  const strip = div("l-strip");
  strip.append(document.createTextNode(tl("ov.l.limit") + " "), bold(amount), document.createTextNode(" \u00b7 "), bold(tier),
    document.createTextNode(" \u00b7 "), span("paused", pause));
  strip.title = title;
  const out = [strip];
  if (l.stale) {
    const asOf = div("l-strip l-asof", tl("ov.l.asOf", { when: dayWords(sent.toISOString()) }));
    asOf.title = title;
    out.push(asOf);
  }
  return out;
}
function spendRow(nameNode, amount, share, title) {
  const row = div("s-row");
  const name = div("s-name");
  name.append(nameNode);
  row.append(name, span("s-usd", usdEst(amount), title), span("s-share", shareText(share)));
  return row;
}
// the bedrock lane card while AWS's counts are not there: a line naming the figures as the transcripts', and for a failed read or no credential the
// reason in plain words (the key card's own sentences); never a zero in place of a figure
// while the answer has not come (no aws yet, or pending), the reason line is held: the words a not-connected card shows, unseen, so the lines the answer fills are
// already there and the cards below do not move when it lands
function awsFallback(aws) {
  const failed = aws.state === "cant_read";
  const why = failed ? tl(BK_READ_WORDS[aws.reason] || BK_READ_WORDS.failed) : aws.state === "not_connected" ? tl("ov.aws.notConnected") : "";
  const hold = !why && aws.state !== "ok" ? div("aw-hold", tl("ov.aws.notConnected")) : null;
  return [...(why ? [div(failed ? "q-err" : "aw-note", why)] : hold ? [hold] : []), div("aw-note aw-from", tl("ov.aws.fromTranscripts"))];
}
// a: this lane's entry of api/spend with the answer's own fields (since, fetchedAt, pending, error); opts.all: every session
// (the details page); opts.known: the lane's state from its details page
function spendCardBody(lane, a, opts = {}) {
  const pill = span("sp-pill lane-" + lane, laneLabel(lane));
  const card = div("q-card c-card s-card lane-" + lane + (a.dormant ? " q-dormant" : ""));   // dormant: the active card with the dormant line under the head
  const head = div("q-head");
  head.append(pill);
  headWith(head, lane, chipState(a, opts.known), opts.page);
  card.append(head);
  const brief = !opts.all && SPEND_BRIEF_LANES.includes(lane);   // the owner does not need the models, the sessions or the "no sessions" line on this Overview card
  const has = typeof a.monthUsd === "number";
  // the notes come under the figures, directly above the last line: the dormant reason, then the error
  const notes = () => [...(a.dormant ? [dormantNote(a.dormant)] : []), ...(a.error ? [div("q-err", has ? tl("ov.c.refreshFailed", { error: errText(a) }) : errText(a))] : [])];
  const foot = () => updatedFoot(a.fetchedAt, SPEND_STALE_MS);
  const onCard = lane === "bedrock" && !opts.all;
  const aws = onCard ? a.aws : null;   // (the Overview card only; the details page keeps its sessions) the bedrock lane's counts as AWS gives them (bedrockcard.py LaneCounts)
  if (aws && aws.state === "ok") {   // AWS's own counts and their list-price dollars, in place of the transcripts' figures
    card.append(awsCounts(aws), ...notes(), awsFoot(aws.fetchedAt));
    return card;
  }
  if (!has && !(a.pending && !a.error)) {   // the plain-words error is all the card has to say
    card.append(...notes());
    if (a.dormant) card.append(div("c-line", tl("ov.c.usageUnavailable")));
    card.append(foot());
    return card;
  }
  if (!has) card.classList.add("q-pending");           // no answer yet: the same lines, quietly, until the first count lands
  if (has && !a.dormant && (a.configured === false || (opts.known && opts.known.state === "not set up")) && !(a.monthUsd > 0)) {
    card.append(div("q-dormant-line", tl("ov.s.notSetUp")), foot());
    return card;
  }
  card.append(periodFigs(a, usdEst, has));
  if (onCard) card.append(...awsFallback(aws || { state: "pending" }));   // AWS could not be read (yet): the figures above are the transcripts', and the card says so
  if (brief && has) card.append(...limitStrip(a.api_limit));   // the limit, tier and pause date, directly under the figures (aws-platform only: no other lane carries api_limit)
  card.append(weeksLine(a));
  const since = a.since ? dayWords(a.since, kstDayParts) : "";   // the month is cut in KST: its first day is the KST day, whatever zone the page shows
  const est = div("c-line c-foot s-est", has ? (since ? tl("ov.s.estimateSince", { since }) : tl("ov.s.estimate")) : tl("ov.c.notYet"));
  est.title = since ? tl("ov.s.estTitleSince", { since }) : tl("ov.s.estTitle");
  card.append(est);
  if (!has) {
    // the lines a card with figures has (a sentence, the notes, the "updated" foot), blank, so the answer lands without moving the
    // cards below; a brief Overview card has no sentence line, so its blank is the notes and the foot only
    if (!brief) card.append(div("c-line", " "));
    card.append(...notes(), pendingFoot());
    return card;
  }
  if (opts.all) {   // the explainer behind a (?) beside the estimate line, outside it: the line stays one line with its own tooltip, and its cut does not cut the box
    const row = div("s-est-row");
    est.replaceWith(row);
    row.append(est, expEl("ov.s.counted"));
  }
  if (!brief && !(a.calls > 0) && !(a.unpriced || []).length) card.append(div("c-line", tl("ov.s.noSessionsUsed")));
  const total = a.monthUsd || 0;
  if (!brief && (a.models || []).length) {
    const list = div("s-list");
    list.append(div("s-h", tl("ov.s.byModel")));
    for (const m of a.models) list.append(spendRow(document.createTextNode(modelLabel(m.model)), m.usd, total > 0 ? m.usd / total : null, m.model));
    card.append(list);
  }
  const sess = brief ? [] : a.sessions || [];
  if (sess.length) {
    const list = div("s-list");
    list.append(div("s-h", tl("ov.s.sessions")));
    const shown = opts.all ? sess : sess.slice(0, SPEND_TOP);
    for (const s of shown) {
      let node;
      if (s.live) {
        node = document.createElement("a");
        node.href = viewHref("#s=" + encodeURIComponent(s.name), "s/" + encodeURIComponent(s.name));
        node.textContent = s.name;
      } else {
        node = span("sp-muted", s.name, tl("ov.s.notRunning"));
      }
      list.append(spendRow(node, s.usd, s.share, s.name));
    }
    if (shown.length < sess.length && !dailyView()) {   // with Advanced off: no link to a lane's page
      const more = document.createElement("a");
      more.className = "s-more";
      more.href = viewHref("#lane=" + encodeURIComponent(lane), "lane/" + encodeURIComponent(lane));
      more.textContent = tl("ov.s.more", { n: sess.length - shown.length });
      list.append(more);
    }
    card.append(list);
  }
  const unpriced = (a.unpriced || []).map((u) => tl("ov.s.unpriced", { n: u.calls, count: compact.format(u.calls), model: modelLabel(u.model) }));
  if (unpriced.length) card.append(div("c-line c-warn", tl("ov.s.notCountedPrice", { list: unpriced.join(" · ") })));
  const lost = a.unmatched || [];
  if (lost.length) card.append(div("c-line c-warn", tl("ov.s.lost", { n: lost.length, names: lost.join(", ") })));
  card.append(...notes(), foot());
  return card;
}
// this lane's entry of the api/spend answer joined with the answer's own fields: what spendCard draws
function spendOf(lane, answer) {
  const ans = answer || { pending: true };
  const entry = (ans.lanes || []).find((x) => laneNorm(x.lane) === lane) || {};
  const own = { ...ans };
  delete own.lanes;
  return { ...own, ...entry, lane };
}

/* THE TEMPORARY BEDROCK KEY CARD (bedrockcard.py, api/bedrock-key): one more card in the grid while SALA_BEDROCK_SM_CARD is on, built from the
   spend card's own parts (the head, the chip, the estimate line, the (?) box) and nothing redrawn: today's tokens against the daily line, then the
   AWS counts block (awsCounts) as the bedrock lane card draws it, and the closing lines. Its lane class is its own (lane-bedrock-key), so the order, the drag and the strip treat it as one more lane; the pill is the bedrock lane's
   colour. Off (the server's answer {on: false}, or no answer): no card at all. States: ok, pending (quiet), not_connected, cant_read. */
const BK_LANE = "bedrock-key";
const BK_READ_WORDS = { denied: "ov.bk.read.denied", refused: "ov.bk.read.refused", timeout: "ov.bk.read.timeout", nocli: "ov.bk.read.nocli", failed: "ov.bk.read.failed" };
const bkTok = (n) => compact.format(n);
/* THE AWS COUNTS BLOCK (the bedrock lane card and the key card): the tokens AWS itself counted (CloudWatch: bedrockcard.py), cache included, and
   their dollars at list prices. This week has one row for each model (In, Out, Cost); last week, this month and last month are one total each
   (tokens in and out together, and the dollars). In is the input side: input plus cache reads and writes. A model with no price shows "no price",
   never $0; a total that leaves one out says so in its tooltip. The words behind a (?) are the click-open box only (expEl), never inline. */
const awTok = (n) => SalaI18n.number(n, { notation: "compact", maximumFractionDigits: 2 });
const awIn = (f) => f.in + f.cacheRead + f.cacheWrite;
const awDay = (sec, fmt = zoneDayParts) => {   // a day in its short form ("Dec 14"; Korean: month and day): the month and the day of the formatter's own parts, so a range stays on one line
  const p = Object.fromEntries(fmt.formatToParts(new Date(sec * 1000)).map((x) => [x.type, x.value]));
  return p.month + " " + p.day;
};
const awMonth = (sec) => new Intl.DateTimeFormat(SalaI18n.locale(), { month: "long", timeZone: "Asia/Seoul" }).format(new Date(sec * 1000));
function awCost(f) {
  return span("s-usd aw-cost", typeof f.usd === "number" ? usdEst(f.usd) : tl("ov.bk.noPrice"), f.partial ? tl("ov.bk.partial") : "");
}
// one entry of the block, in the spend card's own rows: a name and an amount, then a line of smaller words under it
function awRow(name, title, cost, left, right) {
  const row = div("s-row aw-row"), nm = div("s-name aw-name", name);
  nm.title = title || name;
  row.append(nm, cost);
  const sub = div("s-row sub aw-subrow");
  sub.append(left);
  if (right) sub.append(right);
  return [row, sub];
}
function awsCounts(a) {
  const box = div("aw-counts");
  const head = div("aw-h");
  const hint = expEl("ov.aws.costTip");
  head.append(span("aw-title", tl("ov.c.thisWeek")), span("aw-range", tl("ov.aws.toNow", { from: awDay(a.weekStart) })), hint);
  box.append(head);
  for (const m of a.models) {
    const f = m.week, name = m.model ? modelLabel(m.model) : m.name;
    box.append(...awRow(name, name, awCost(f), span("s-in", tl("ov.aws.inOut", { in: awTok(awIn(f)), out: awTok(f.out) }))));
  }
  const lastEnd = a.weekStart - 1;
  const totals = [
    ["lastWeek", tl("ov.c.lastWeek"), tl("ov.aws.range", { from: awDay(a.lastWeekStart), to: awDay(lastEnd) })],
    ["month", tl("ov.aws.thisMonth"), tl("ov.aws.toNow", { from: awDay(a.monthStart, kstDayParts) })],
    ["lastMonth", tl("ov.c.lastMonth"), awMonth(a.lastMonthStart)],
  ];
  const sum = div("aw-sums");
  for (const [key, label, range] of totals) {
    const t = a.total[key];
    const [row, sub] = awRow(label, label, awCost(t), span("aw-sub", range), span("s-in aw-tok", tl("ov.aws.tokens", { n: awTok(awIn(t) + t.out) })));
    row.classList.add("aw-total", "aw-" + key);
    sum.append(row, sub);
  }
  box.append(sum);
  return box;
}
// "from AWS, read Sun Dec 20th 01:35": the closing line of a card whose figures are AWS's
function awsFoot(t) {
  const f = div("c-line c-foot c-updated");
  if (typeof t === "number" && isFinite(t) && t > 0) {
    const d = new Date(t);
    f.textContent = tl("ov.aws.read", { when: dayWords(d.toISOString()) + " " + zoneTime.format(d) });
    f.title = dayWords(d.toISOString()) + " " + zoneTime.format(d) + " " + zoneLabel(d);
  } else {
    f.textContent = tl("ov.foot.unknown");
  }
  return f;
}
function bkLine(a) {   // today's tokens on a bar that runs past the line, the marker where the line is; amber once today is past it
  const today = a.total.today.in + a.total.today.out, scale = Math.max(a.line * 1.2, today) || 1;
  const row = div("line-row" + (today > a.line ? " warning" : ""));
  const bar = div("line-bar"), q = div("q-bar"), fill = div("q-fill"), mark = div("line-mark");
  fill.style.width = (100 * today / scale).toFixed(1) + "%";
  mark.style.left = (100 * a.line / scale).toFixed(1) + "%";
  q.append(fill);
  bar.append(q, mark);
  const lbl = div("line-lbl");
  lbl.append(span("", "0"), span("", tl("ov.bk.lineLabel", { n: bkTok(a.line) })));
  row.append(div("q-name", tl("ov.bk.againstLine")), span("q-pct", bkTok(today) + " / " + bkTok(a.line)), bar, lbl);
  return row;
}
function bkSetting(label, value, tip) {
  const row = div("set-row");
  const k = span("", label);
  if (tip) k.append(expEl(tip));
  row.append(k, document.createElement("code"));
  row.lastChild.textContent = value;
  return row;
}
function bedrockCardBody(a) {
  const card = div("q-card c-card bk-card lane-" + BK_LANE);
  const head = div("q-head");
  head.append(span("sp-pill lane-bedrock", a.label), span("tmp-tag", tl("ov.bk.temporary")), expEl("ov.bk.tempTip"));
  const state = a.state;
  const chip = state === "dormant" ? laneChip("dormant")   // the chip ranks the card and counts it in the phone strip, as for any dormant lane
    : state === "pending" ? laneChip("pending")
    : state === "not_connected" ? span("sp-pill lane-chip lane-chip-unconfigured", tl("ov.bk.chip.notConnected"))
    : state === "cant_read" ? span("sp-pill lane-chip lane-chip-error", tl("ov.bk.chip.cantRead")) : laneChip("active");
  const end = span("q-head-end", "");
  end.append(chip);
  head.append(end);
  card.append(head);
  if (state === "dormant") {   // head only: a setting carries no reason or day for a dormant line, and there is no reading to date
    card.classList.add("q-dormant");
    return card;
  }
  const foot = () => updatedFoot(a.fetchedAt, SPEND_STALE_MS);
  const est = () => {
    const row = div("s-est-row q-end");   // the spend card's own pair: the line keeps to one line and the (?) with its box stands outside it; q-end: it sits at the card's bottom
    row.append(div("c-line c-foot s-est", tl("ov.bk.estimate", { asOf: a.pricesAsOf })), expEl(["ov.bk.estTip", { asOf: a.pricesAsOf }]));
    return row;
  };
  if (state === "not_connected") {
    const set = a.settings || {};
    card.append(div("q-dormant-line", tl("ov.bk.notConnected")));
    for (const [k, key] of [["ov.bk.set.credentials", "credentials"], ["ov.bk.set.profile", "profile"], ["ov.bk.set.profiles", "profiles"]]) {
      card.append(bkSetting(tl(k), tl(set[key] ? "ov.bk.set.on" : "ov.bk.set.off")));
    }
    card.append(bkSetting(tl("ov.bk.lineSetting"), String(a.line)), est(), foot());
  } else if (state === "cant_read") {
    card.append(div("q-dormant-line", tl(BK_READ_WORDS[a.reason] || BK_READ_WORDS.failed)), bkSetting(tl("ov.bk.lineSetting"), String(a.line)), est(), foot());
  } else if (state === "ok") {
    card.append(bkLine(a), bkSetting(tl("ov.bk.lineSetting"), String(a.line), "ov.bk.lineTip"), awsCounts(a));
    const unpriced = a.models.filter((m) => !m.model).map((m) => m.name);
    if (unpriced.length) card.append(div("c-line c-warn", tl("ov.bk.unpriced", { names: unpriced.join(", ") })));
    card.append(awsFoot(a.fetchedAt));
  } else {   // pending: the lines the answer will fill, quiet, until the first read lands
    card.classList.add("q-pending");
    card.append(div("c-line", " "), est(), pendingFoot());
  }
  return card;
}
const bedrockCard = (a) => (a && a.on ? bedrockCardBody(a) : null);   // null: the card is off, and nothing is drawn

// The quota cards and the spend card render together, in one pass: both answers are gathered first (the server answers
// both at once from its last good answer, never waiting on Anthropic), so no card lands late and pushes the grid
// about. Before the first answer the grid holds placeholders of the same size. While the server says a background
// refresh runs, the part it concerns is asked again shortly, and its cards are replaced in their slots.
const getJson = (url) => fetch(url, { cache: "no-store" }).then((r) => { if (!r.ok) throw new Error("HTTP " + r.status); return r.json(); });
// active lanes first, then dormant, then not configured, each group in the order the cards are drawn; the state is
// the chip's own word, so the order can never disagree with what the cards say (Array.sort is stable)
function cardRank(card) {
  const m = /\blane-chip-(\w+)/.exec((card.querySelector(".lane-chip") || {}).className || "");
  return m && m[1] in CARD_RANK ? CARD_RANK[m[1]] : 0;
}
/* THE CARDS' ORDER. With nothing saved the cards keep the order
   above (cardRank). Once the owner has dragged one, his order (api/prefs laneOrder, a flat list of lane ids, as the Schedules page keeps
   its groups) rules whatever a lane's state is, so a lane that goes dormant stays where he put it. A lane not in the list (a new
   one) follows the listed ones, in the default order; an id with no card now is ignored (and kept in the list, in case the lane
   comes back). A card moves by its handle (a mouse, a finger or a pen) or by the arrow keys on the handle, and the order is saved when
   the drag is let go. The details page's card has no handle: only the grid below draws one. mergeOrder, saveList and state come from
   app.js (used at call time, by a press, which first-rows.js holds back until app.js is in); inOrder is shared.js's, since drawCards
   runs before app.js. */
const cardLane = (card) => { const m = /\blane-([\w-]+)/.exec(card.className); return m ? m[1] : ""; };
// the saved order is read through laneNorm (a view saved before the rename says max and team) and is never rewritten for it: the next drag saves the new codes
const laneOrderPref = () => (Array.isArray(prefsNow().laneOrder) ? [...new Set(prefsNow().laneOrder.map(laneNorm))] : []);
function saveLaneOrder() {
  const shown = [...document.querySelectorAll("#q-cards > .q-card")].map(cardLane);
  saveList("laneOrder", (cur) => mergeOrder(shown, shown, [...new Set(cur.map(laneNorm))], 20));
}
// a drag by the handle: the card follows the pointer by taking the place of the card under it (the cards sit in a grid, so the
// place is found by the card the pointer is over, not by a line); a cancelled pointer puts everything back
function laneDragStart(e, card) {
  if (e.button) return;
  e.preventDefault();
  const grip = e.currentTarget, box = card.parentElement, id = e.pointerId;
  try { grip.setPointerCapture(id); } catch { /* released */ }
  card.classList.add("q-dragging");
  sp.laneDrag = true;
  const place = (x, y) => {
    const over = [...box.children].find((c) => {
      if (c === card) return false;
      const r = c.getBoundingClientRect();
      return x >= r.left && x <= r.right && y >= r.top && y <= r.bottom;
    });
    if (!over) return;
    const kids = [...box.children];
    box.insertBefore(card, kids.indexOf(card) > kids.indexOf(over) ? over : over.nextElementSibling);   // before the one it passes going back, after it going on
  };
  dragCard(card, id, place, (moved) => {
    card.classList.remove("q-dragging");
    try { grip.releasePointerCapture(id); } catch { /* released */ }
    sp.laneDrag = false;
    if (moved) saveLaneOrder();
    if (sp.laneRedraw) { sp.laneRedraw = false; drawCards(); }   // an answer landed during the drag: draw it now
  });
}
// the keyboard (and a screen reader): left and up on the handle move the card one place earlier, right and down one later
function laneGripKey(e, card) {
  const back = e.key === "ArrowLeft" || e.key === "ArrowUp", fwd = e.key === "ArrowRight" || e.key === "ArrowDown";
  if (!back && !fwd) return;
  e.preventDefault();
  if (!stepCard(card, back)) return;
  saveLaneOrder();
  e.currentTarget.focus();
}
function laneGrip(card) {
  const lane = cardLane(card), name = laneLabel(lane);
  const grip = document.createElement("button");
  grip.type = "button";
  grip.className = "q-grip";
  grip.title = tl("ov.grip.title");
  grip.setAttribute("aria-label", tl("ov.grip.label", { name }));
  grip.textContent = "⋮⋮";
  grip.addEventListener("pointerdown", (e) => laneDragStart(e, card));
  grip.addEventListener("keydown", (e) => laneGripKey(e, card));
  return grip;
}
/* The phone's chip strip: the lane cards folded into one line of chips, "<lane label> 40% · 10%", "bedrock $12", "1 dormant", read
   off the cards just drawn (so it can never disagree with them); a tap on the strip opens the cards (sessions.css shows the strip
   on a phone only, and the cards below it only while #quota has q-open). */
function stripChips(cards) {
  const chips = [];
  let dormant = 0;
  for (const card of cards) {
    if (card.querySelector(".lane-chip-dormant")) { dormant++; continue; }
    if (card.classList.contains("q-pending")) continue;
    const label = (card.querySelector(".q-head .sp-pill") || {}).textContent;
    if (!label) continue;
    if (card.classList.contains("lane-" + BK_LANE)) { chips.push(label); continue; }   // the key card's figure is against a marker, not a limit: its chip is the name alone
    // a peer's card: the five hour figure and the account's week, never a model's week; two ages do not fit a phone's chip: the week stays
    let pcts = [...card.querySelectorAll(".q-pct")].filter((n) => n.dataset.window !== "model");
    if (pcts.filter((n) => n.dataset.aged).length > 1) pcts = pcts.filter((n) => n.dataset.window === "week");
    const figs = pcts.map((n) => n.dataset.short || n.textContent.replace(/ used$/, "")).filter((t) => /\d/.test(t)).slice(0, 2);
    const money = card.querySelector(".c-v");
    const rest = figs.length ? figs.join(" \u00b7 ") : money ? money.textContent : "";
    chips.push(rest ? `${label} ${rest}` : label);
  }
  if (dormant) chips.push(tl("ov.strip.dormant", { n: dormant }));
  return chips;
}
function stripRender(cards) {
  const box = document.getElementById("q-chips");
  box.replaceChildren(...stripChips(cards).map((t) => span("q-chip", t)));
}
document.getElementById("q-strip").addEventListener("click", () => {
  const q = document.getElementById("quota"), open = !q.classList.contains("q-open");
  q.classList.toggle("q-open", open);
  document.getElementById("q-strip").setAttribute("aria-expanded", String(open));
  stripTitle();
});
function stripTitle() {
  const b = document.getElementById("q-strip");
  if (!b) return;   // none for an account that is no admin (v3-advanced.js)
  b.title = tl(b.getAttribute("aria-expanded") === "true" ? "ov.strip.hide" : "ov.strip.show");
}
// what views-moving.js takes from this file for a moving view's cards
const movingKit = { when: (d) => dayWords(d.toISOString()) + " " + zoneTime.format(d) + " " + zoneLabel(d), limitLabel, usd: usdEst, spendLanes: SPEND_LANES, quotaLanes: PLACEHOLDER_LANES, keyLane: BK_LANE };
function drawCards() {
  if (sp.laneDrag) { sp.laneRedraw = true; return; }   // never swap the cards under a finger that is dragging one
  window.SalaMoving?.cards(sp, movingKit);
  const ranked = [...sp.qcards, ...(sp.ccard ? [sp.ccard] : []), ...sp.scards, ...(sp.bcard ? [sp.bcard] : [])].sort((a, b) => cardRank(a) - cardRank(b));
  const saved = laneOrderPref();
  const cards = saved.length ? inOrder(ranked, saved, cardLane) : ranked;
  for (const c of cards) {
    const head = c.querySelector(".q-head");
    if (head && !head.querySelector(".q-grip")) head.prepend(laneGrip(c));
  }
  document.getElementById("q-cards").replaceChildren(...cards);
  const ids = cards.filter((c) => c !== sp.bcard).map(cardLane);   // the Agents list's lane groups are the lanes' (the temporary card is no lane)
  const moved = ids.join() !== sp.laneIds.join();
  sp.laneIds = ids;
  if (moved && sp.loaded && groupBy() === "lane") render();   // the lane groups follow the cards' order
  stripRender(cards);
  laneRender();
}
// every card from the answers held (none yet: the placeholders), so a language change words them again without a request
function buildCards() {
  sp.qcards = sp.quota ? sp.quota.map((q) => quotaCard(q)) : PLACEHOLDER_LANES.map((lane) => quotaCard({ lane, pending: true }));
  sp.ccard = creditCard(sp.credit || { pending: true });
  sp.scards = SPEND_LANES.map((lane) => spendCard(lane, spendOf(lane, sp.spend)));
  sp.bcard = bedrockCard(sp.bedrock);
}
function placeholders() {
  buildCards();
  drawCards();
}
function renderQNote() {
  const note = document.getElementById("q-note");
  if (!note) return;
  note.className = "q-note" + (sp.qerr ? " error" : "");
  note.textContent = sp.qerr ? tl("ov.err.quota", { msg: sp.qerr }) : "";   // the line is only for an error (the loose "metered and sdk: billed per use" text is gone)
}
async function loadCards(which = { quota: true, credit: true, spend: true, bedrock: true }, follow = false) {
  if (!mayCards()) return;
  if (!follow) sp.tries = 0;
  const [q, c, w, b] = await Promise.all([
    which.quota ? getJson("api/quota").then((ok) => ({ ok }), (err) => ({ err })) : null,
    which.credit ? getJson("api/credit").catch((e) => ({ error: tl("ov.err.apiSpend", { msg: e.message }), local: { key: "ov.err.apiSpend", msg: e.message } })) : null,
    which.spend ? getJson("api/spend").catch((e) => ({ error: tl("ov.err.awsSpend", { msg: e.message }), local: { key: "ov.err.awsSpend", msg: e.message }, failed: true })) : null,
    which.bedrock ? getJson("api/bedrock-key").catch(() => undefined) : undefined,   // a failed ask keeps the last answer's card; no answer ever: no card
  ]);
  applyCards(q, c, w, b);
  const again = { bedrock: !!(b && b.refreshing), quota: !!(q && q.ok && (q.ok.lanes || []).some((l) => l.refreshing)), credit: !!(c && c.refreshing), spend: !!(w && w.refreshing) };
  if ((again.quota || again.credit || again.spend || again.bedrock) && sp.active && sp.tries++ < FOLLOW_MAX) {
    clearTimeout(sp.follow);
    sp.follow = setTimeout(() => loadCards(again, true), FOLLOW_MS);
  }
}
// the answers that came (null or undefined: none this time) into the cards they belong to
function applyCards(q, c, w, b) {
  if (q && q.ok) {
    sp.quota = q.ok.lanes || [];
    sp.qcards = sp.quota.map((q) => quotaCard(q));
    sp.qerr = null;
    renderQNote();
  } else if (q) {
    sp.qerr = q.err.message;
    renderQNote();
  }
  if (c) { sp.credit = c; sp.ccard = creditCard(c); }
  if (w) {
    // a request that failed keeps the last counted figures and says so; the server's own answer (it may carry an error of its own) replaces them
    sp.spend = w.failed ? (sp.spend ? { ...sp.spend, error: w.error, local: w.local } : { pending: true, error: w.error, local: w.local }) : w;
    sp.scards = SPEND_LANES.map((lane) => spendCard(lane, spendOf(lane, sp.spend)));
  }
  if (b !== undefined) { sp.bedrock = b; sp.bcard = bedrockCard(b); }
  drawCards();
}

/* A LANE'S DETAILS PAGE (/lane/<id>, a view of the same pane as the overview, so it polls what the overview polls
   and draws its usage and its sessions from the same answers with the same helpers). Its own part is the lane's record
   and state, from api/lanes/<id> (sala's lane table; the server takes every file path out of it), asked when the page
   opens and with the quota check after that. It shows: the state (a pill in the head, and a line under it unless there is nothing true to add: laneHead), the record, the
   usage as the lane's card shows it (limits for the subscription lanes, spend and the billing link for the API lane), and the
   sessions on the lane, each linked. */
const RECORD_ROWS = [["provider", "ov.rec.provider"], ["client", "ov.rec.client"], ["org", "ov.rec.org"], ["project", "ov.rec.project"],
  ["billing", "ov.rec.billing"], ["payment", "ov.rec.payment"], ["plan", "ov.rec.plan"], ["account", "ov.rec.account"], ["credential", "ov.rec.credential"],
  ["region", "ov.rec.region"]];
const PLAN_WORDS = { max_5x: "Max 5x", max_20x: "Max 20x", team_standard: "Team Standard", team_premium: "Team Premium",
  chatgpt_plus: "ChatGPT Plus", chatgpt_pro: "ChatGPT Pro", chatgpt_business: "ChatGPT Business", google_ai_pro: "Google AI Pro",
  google_ai_ultra: "Google AI Ultra" };
const capFirst = (s) => s.charAt(0).toUpperCase() + s.slice(1);
function recordValue(key, v) {
  if (key === "plan") return PLAN_WORDS[v] || capFirst(v.replace(/_/g, " "));
  if (["billing", "payment", "credential"].includes(key)) return capFirst(v);
  return v;
}
// the lane's name in the details page's title: the lane word the labels use (LANE_LABEL, lower case: "bedrock", "aws-platform"), never the
// record's own capitalised label ("Bedrock", "Claude Platform on AWS"); a lane LANE_LABEL does not know falls back to its record's label in lower case
const laneName = (id, rec) => laneLabelOr(id, ((rec && rec.label) || id).toLowerCase());
// the api lane by either of its words: #lane=sdk draws the API card and says of its state what #lane=api says
const isApiLane = (id) => id === "api" || id === "sdk";
// the sessions that run on this lane: the api lane's page also lists the sdk ones (one lane, two clients)
const onLane = (r, id) => laneNorm(r.lane) === id || (id === "api" && r.lane === "sdk");

// the lane's state in the page head: the status pill the Overview card wears (laneChip: active
// green, dormant grey, not configured a grey outline) right after the lane's name, and, for a lane that is not active, one plain
// line under the head saying what that means. An active lane has no line, nor has one that is dormant only by the shared API-credit
// record (state.source "refusal"): the New session form still offers it, so the line would be false. While the record is loading, or
// sala could not read it, there is no pill: it would say a state nobody has told the page.
function laneHead(l) {
  const s = l.state;
  if (!l.loaded) return { chip: null, line: "" };
  if (l.notFound) return { chip: null, line: tl("ov.lane.unknown") };
  if (!s || s.state === "unknown") return { chip: null, line: tl("ov.lane.unavailable") };
  // the reason and the day are on the card's line under its head, just below: not said twice
  // a per-use lane (api, aws-platform, bedrock) keeps its spend while dormant: only the account lanes are asked nothing
  if (s.state === "dormant") return { chip: laneChip("dormant"), line: s.source === "refusal" ? "" : tl(isApiLane(l.id) || SPEND_LANES.includes(l.id) ?"ov.lane.dormantPerUse" : "ov.lane.dormantAccount") };
  if (s.state === "not set up") return { chip: laneChip("unconfigured"), line: tl("ov.lane.notSetUp") };
  return { chip: laneChip("active"), line: "" };
}

function laneRecord(l) {
  const rec = l.record;
  if (!rec) {
    return div("ld-none", !l.loaded ? tl("common.loading") : l.notFound ? tl("ov.lane.recNone", { id: l.id }) : tl("ov.lane.recUnavailable"));
  }
  const dl = document.createElement("dl");
  dl.className = "ld-dl";
  for (const [key, label] of RECORD_ROWS) {
    if (!rec[key]) continue;
    const dt = document.createElement("dt"), dd = document.createElement("dd");
    dt.textContent = tl(label);
    dd.textContent = recordValue(key, rec[key]);
    dl.append(dt, dd);
  }
  return dl;
}

// the lane's usage, drawn by the card's own helpers from the card's own answers
function laneUsage(l) {
  const id = l.id;
  if (window.SalaMoving?.has("lanes")) return [];
  const moving = window.SalaMoving?.laneUsage(isApiLane(id) ? "api" : id, sp, movingKit);
  if (moving) return moving;
  if (isApiLane(id)) {   // the card, then the table of the usage priced at list prices for want of a rate (when there is any)
    const c = sp.credit || { pending: true };
    return [creditCard(c, { billing: true, known: l.state, plan: true, page: true }), unratedCard(c)].filter(Boolean);
  }
  if (SPEND_LANES.includes(id)) return spendCard(id, spendOf(id, sp.spend), { all: true, known: l.state, page: true });
  if (PLACEHOLDER_LANES.includes(id)) {
    const q = sp.quota && sp.quota.find((x) => laneNorm(x.lane) === id);
    if (q) return quotaCard(q, l.state, { plan: true, page: true });
    return sp.quota ? div("ld-none", tl("ov.lane.noFigures")) : quotaCard({ lane: id, pending: true }, null, { plan: true, page: true });
  }
  return div("ld-none", tl("ov.lane.noCheck"));
}

function laneRender() {
  const l = sp.lane;
  if (!l) return;
  const rec = l.record;
  const pill = span("sp-pill lane-" + l.id, laneLabel(l.id));
  const head = laneHead(l);
  document.getElementById("ld-title").replaceChildren(pill, span("ld-name", tl("ov.lane.title", { name: laneName(l.id, rec) })), ...(head.chip ? [head.chip] : []));
  document.getElementById("ld-line").textContent = head.line;
  const note = document.getElementById("ld-note");
  const unread = sp.note && sp.note.bad ? tl(sp.note.key, sp.note.vars) : "";   // this page's session rows are the Overview's read
  note.className = "sp-note" + (unread ? " error" : "");
  note.textContent = [l.error ? tl("ov.err.laneRecord", { error: l.error }) : "", unread].filter(Boolean).join(" ");
  document.getElementById("ld-record").replaceChildren(laneRecord(l));
  const usage = laneUsage(l);
  document.getElementById("ld-usage").replaceChildren(...[].concat(usage));
  const rows = sp.rows.filter((r) => onLane(r, l.id));
  const body = document.querySelector("#ld-table tbody");
  body.replaceChildren(...rows.map(sessionRow));
  if (!rows.length) body.append(emptyRow(tl("ov.lane.noSessions")));
  fitTable(document.getElementById("ld-table"));
  document.getElementById("ld-count").textContent = tl("ov.lane.count", { n: rows.length }) + asOfPart();
}

// GET api/lanes/<id>'s answer, read or brought by the page's stream (the lane whose page is open)
function takeLane(d) {
  const l = sp.lane;
  if (!l || d.lane !== l.id) return;
  l.record = d.record || null; l.state = d.state || null; l.error = d.error || null; l.notFound = false;
  l.loaded = true;
  laneRender();
}
async function laneLoad() {
  const l = sp.lane;
  if (!l) return;
  const done = window.SalaLive?.reading?.("lane");
  try {
    const r = await fetch("api/lanes/" + encodeURIComponent(l.id), { cache: "no-store" });
    if (sp.lane !== l) return;   // another lane's page (or none) was opened meanwhile
    if (r.status === 404) { l.record = null; l.notFound = true; l.error = null; l.state = null; }
    else if (!r.ok) throw new Error("HTTP " + r.status);
    else {
      const d = await r.json();
      if (sp.lane !== l) return;
      l.record = d.record || null; l.state = d.state || null; l.error = d.error || null; l.notFound = false;
    }
  } catch (e) {
    if (sp.lane !== l) return;
    l.error = e.message;
    l.loaded = true;
    laneRender();
    return false;
  }
  l.loaded = true;
  laneRender();
  done?.();
}

// the details page of a lane opens (id), or closes (null); app.js calls it when the address is /lane/<id> or anything else
function showLane(id) {
  id = laneNorm(id);   // #lane=awsplatform, a link saved before the rename, opens the aws-platform page
  document.body.classList.toggle("lane-open", id != null);
  if (id == null) { sp.lane = null; return; }
  if (!sp.lane || sp.lane.id !== id) sp.lane = { id, record: null, state: null, error: null, notFound: false, loaded: false };
  laneRender();
  laneLoad();
}
const laneId = () => (sp.lane ? sp.lane.id : null);

function schedule() {
  clearInterval(sp.timer);
  clearInterval(sp.qtimer);
  clearInterval(sp.ctimer);
  const asks = () => !document.hidden && !window.SalaLive?.serving();   // the stream says what changed: a timer asks nothing
  sp.timer = setInterval(() => { if (asks() && agentsShown()) load(); }, REFRESH_MS);
  sp.qtimer = setInterval(() => { if (asks()) { loadCards({ quota: true, spend: true, bedrock: true }); laneLoad(); } }, QUOTA_MS);
  sp.ctimer = setInterval(() => { if (asks()) loadCards({ credit: true }); }, CREDIT_MS);
}
// what the view as it stands wants from the page's stream (app.js liveSync)
function watch() {
  if (!sp.active) return { topics: [], lane: null };
  return { topics: [...(agentsShown() ? ["overview"] : []), ...(mayCards() ? ["quota", "credit", "spend", "bedrock"] : []), ...(sp.lane ? ["lane"] : [])], lane: laneId() };
}
// the stream brings each topic's answer. A word with no answer in it (the server's own read failed): the route is read, which says what is wrong
const card = (topic, apply) => (doc) => (doc === undefined ? loadCards({ [topic]: true }) : apply(doc));
for (const [topic, take] of Object.entries({
  overview: (doc) => (doc === undefined ? load() : takeOverview(doc)), lane: (doc) => (doc === undefined ? laneLoad() : takeLane(doc)),
  quota: card("quota", (doc) => applyCards({ ok: doc })), credit: card("credit", (doc) => applyCards(null, doc)),
  spend: card("spend", (doc) => applyCards(null, null, doc)), bedrock: card("bedrock", (doc) => applyCards(null, null, null, doc)),
})) window.SalaLive?.on(topic, (doc) => (sp.active ? take(doc) : true));
// the lane names (sala's, api/lane-names) are asked again with every refresh; a label that changes (sala renamed a lane) is drawn at once from the answers the cards already hold
function refreshAll() { load(); loadCards(); laneLoad(); schedule(); loadLaneNames().then((changed) => { if (changed && sp.active) { load(); loadCards(); laneLoad(); } }); }
document.addEventListener("visibilitychange", () => { if (sp.active && !document.hidden) refreshAll(); });

// a language change words again what the page drew: the table and its count, the line above it, the cards from the answers held, the lane page
SalaI18n.onChange(() => {
  stripTitle();
  renderNote();
  renderQNote();
  if (sp.loaded) render();
  if (sp.ccard) { buildCards(); drawCards(); }   // drawCards draws the lane page too
  else laneRender();
});

// the view opens: read everything now; it leaves: stop the fallback timers (what it showed stays for the next open)
function start() {
  if (sp.active) return;
  sp.active = true;
  if (!sp.ccard && mayCards()) placeholders();  // the first open: the cards' slots are in the first paint
  refreshAll();
}
function stop() {
  sp.active = false;
  showLane(null);
  clearInterval(sp.timer);
  clearInterval(sp.qtimer);
  clearInterval(sp.ctimer);
  clearTimeout(sp.follow);
}
// app.js: the saved choice of grouping or folds has changed under the page (the prefs arrived, another device saved): draw the list again from what it holds
function redraw() { if (sp.loaded) render(); }
// the cards are drawn again from the answers they hold (v3-advanced.js, when Advanced is switched: a card has its lane page's link only with it on)
function recards() { if (sp.ccard) { buildCards(); drawCards(); } }
// a pull to refresh (v3-pull.js): the rows, the cards and, on a lane's page, its record
const refresh = () => Promise.all([load(), loadCards(), laneLoad()]).then(() => {});
return { start, stop, back, refresh, showLane, laneId, redraw, regroup, recards, watch, early, hand };
})();
