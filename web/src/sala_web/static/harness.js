"use strict";
/* The Harness page (/harness; #harness-pane in index.html, harness.css): the rules sessions must follow and the harness (a hook, a scheduled
   job, an audit, or only text) that enforces each. It writes nothing of its own: it asks api/harness (harness.py), which parses the catalog
   file again on each request, and draws what comes back, one card per row. A missing or unreadable file is an empty state with the path, not
   an error page. Every text is set as a text node, never as HTML. A kind or strength the page does not know is shown as the file gave it
   (a kind is always shown as written), and an empty lead is a dash (the page never works one out). The header line says "generated from
   sources", the file's generated_at and the number of rows shown. The top chips filter the rows: All, Rules (is_code false), Mechanisms (is_code true)
   and Rules with no code (strength text-only, whatever is_code says). The strength chips (block, notify, report, text only) filter on the row's strength too:
   one at a time, a second click clears it, both rows must match and the count follows; the choices are kept in memory only.
   A rule row with a rule_ko line shows it as the row's main line and the English rule under it, smaller; a null or absent rule_ko shows the English
   rule alone. (The chips filter on is_code and strength only; there is no text search.)
   Each card ends with a "Details" button whose box holds the row's virtues (strength, token, speed, compute, availability, coherence: short values the
   file gives; a missing object shows blanks), then, only when the row carries them, when it last fired, its misfire count, its owner, the harnesses that
   enforce it and the evidence for each. The meanings of each chip row sit in a button too. All of them open their box on a click or a tap and shut it on a second
   click, a press elsewhere or Escape; hover and focus alone never open one (the (?) of the other pages also opens under the keyboard's focus, so these are not .exp-help).
   `el`, `apiFetch`, `tl`, `tx` and `explainPlace` come from app.js and shared.js (used at call time). Everything else stays in this closure. */
const harness = (() => {
const hx = { data: null, error: null, filter: "all", strength: "", seq: 0, bound: false };
const $in = (sel) => document.querySelector("#harness-pane " + sel);
const STRENGTH_WORD = { block: "ui.hx.str.block", notify: "ui.hx.str.notify", report: "ui.hx.str.report", "text-only": "ui.hx.str.textOnly" };
const VIRTUES = ["strength", "token", "speed", "compute", "availability", "coherence"];
const VIRTUE_WORD = { strength: "ui.hx.v.strength", token: "ui.hx.v.token", speed: "ui.hx.v.speed", compute: "ui.hx.v.compute", availability: "ui.hx.v.availability",
  coherence: "ui.hx.v.coherence" };
const word = (table, v) => (table[v] ? tl(table[v]) : v || "—");   // a value the page knows is worded; any other is shown as given

// <harness-words>
const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const ISO_AT = /^\d{4}-\d\d-\d\dT\d\d:\d\d(?::\d\d(?:\.\d+)?)?(Z|[+-]\d\d:?\d\d)$/;
// an ISO-8601 instant (Z or an offset) in KST as "Mon Nov 30th 19:59"; any other text comes back as it was
function kstWords(s) {
  if (typeof s !== "string") return s;
  const t = s.trim(), m = ISO_AT.exec(t);
  const ms = m ? Date.parse(m[1] === "Z" ? t : t.replace(/([+-]\d\d)(\d\d)$/, "$1:$2")) : NaN;
  if (Number.isNaN(ms)) return s;
  const d = new Date(ms + 9 * 3600 * 1000), n = d.getUTCDate();
  const suffix = n % 100 >= 11 && n % 100 <= 13 ? "th" : ({ 1: "st", 2: "nd", 3: "rd" }[n % 10] || "th");
  const two = (v) => String(v).padStart(2, "0");
  return DAYS[d.getUTCDay()] + " " + MONTHS[d.getUTCMonth()] + " " + n + suffix + " " + two(d.getUTCHours()) + ":" + two(d.getUTCMinutes());
}
// a path cut after each "/" (the slash stays with the piece before it): the places a long path may break
const slashParts = (s) => String(s).split(/(?<=\/)/);
// the rows both chip rows let through: the top chip (all, text = is_code false, code = is_code true, text-only = strength text-only) and the strength chip
// (a strength value, or empty for every strength); both must match
function visibleRows(rows, filter, strength) {
  const top = (r) => (filter === "text" ? r.is_code === false : filter === "code" ? r.is_code === true : filter === "text-only" ? r.strength === "text-only" : true);
  return rows.filter((r) => top(r) && (!strength || r.strength === strength));
}
// </harness-words>
// a path as text nodes with a <wbr> after each "/": a long one breaks at a slash only, never mid-word
const pathNodes = (s) => slashParts(s).flatMap((p, i, a) => (i < a.length - 1 ? [p, el("wbr")] : [p]));

function field(label, value, cls) {
  return el("span", { class: "hx-f" }, el("span", { class: "hx-l", ...tx(label) }), el("span", { class: cls || "hx-v", text: value }));
}
// a row's detail: its virtues, one line each, a missing value blank
function detail(r, id) {
  const v = r.virtues || {};
  return el("span", { class: "hx-exp" },
    el("button", { type: "button", class: "hx-tip hx-more", "aria-expanded": "false", "aria-controls": id, ...tx("ui.hx.details") }),
    el("span", { class: "exp-pop hx-pop", id, role: "note", hidden: true },
      ...VIRTUES.map((k) => el("span", { class: "hx-vl" }, el("span", { class: "hx-l", ...tx(VIRTUE_WORD[k]) }), el("span", { class: "hx-vv", text: v[k] || "" }))),
      ...extras(r)));
}
// the optional fields a row may carry, each only when it has a value: last fired, misfires (0 is a value), owner, what enforces it and the evidence
function extras(r) {
  const x = (label, ...kids) => el("span", { class: "hx-vl hx-x" }, el("span", { class: "hx-l", ...tx(label) }), ...kids);
  const ids = r.enforced_by || [], ev = Object.entries(r.link_evidence || {});
  return [r.last_fired && x("ui.hx.lastFired", el("span", { class: "hx-vv", text: r.last_fired })),
    Number.isInteger(r.misfire_count) && x("ui.hx.misfires", el("span", { class: "hx-vv", text: String(r.misfire_count) })),
    r.owner && x("ui.hx.owner", el("span", { class: "hx-vv", text: r.owner })),
    ids.length && x("ui.hx.enforcedBy", ...ids.map((id) => el("span", { class: "hx-vv hx-xe", text: id }))),
    ev.length && x("ui.hx.evidence", ...ev.map(([id, t]) => el("span", { class: "hx-vv hx-xe" }, el("span", { class: "hx-xid", text: id }), ": " + t)))].filter(Boolean);
}
// a rule's text: with a Korean line, that line is the main one and the English rule sits under it, smaller; without one, the rule alone
function ruleField(r) {
  if (!r.rule_ko) return field("ui.hx.rule", r.rule);
  return el("span", { class: "hx-f hx-has-ko" }, el("span", { class: "hx-l", ...tx("ui.hx.rule") }),
    el("span", { class: "hx-v" }, el("span", { class: "hx-ko", text: r.rule_ko }), el("span", { class: "hx-en", text: r.rule })));
}
function rowNode(r, i) {
  return el("li", { class: "hx-row", "data-strength": r.strength, "data-kind": r.kind, "data-code": String(r.is_code) },
    el("b", { class: "hx-name" }, ...pathNodes(r.harness)),
    el("span", { class: "hx-fs" },
      ruleField(r),
      field("ui.hx.kind", r.kind || "—", "hx-k"),
      field("ui.hx.lead", r.lead || "—"),
      ...(r.where === r.harness ? [] : [field("ui.hx.where", r.where || "—")]),   // the same path as the title is shown once, as the title
      field("ui.hx.strengthL", word(STRENGTH_WORD, r.strength), "hx-k")),
    detail(r, "hx-d-" + i));
}
function render() {
  const empty = $in("#hx-empty"), rows = $in("#hx-rows"), line = $in("#hx-line");
  rows.replaceChildren();
  empty.hidden = true;
  line.textContent = "";
  for (const c of document.querySelectorAll("#hx-chips .hx-chip")) c.setAttribute("aria-pressed", String(c.dataset.f === hx.filter));
  for (const c of document.querySelectorAll("#hx-schips .hx-chip")) c.setAttribute("aria-pressed", String(c.dataset.s === hx.strength));
  if (!hx.data && !hx.error) { line.textContent = tl("ui.hx.loading"); return; }
  if (hx.error) { empty.hidden = false; empty.textContent = tl("ui.hx.failed", { error: hx.error }); return; }
  const d = hx.data;
  if (!d.ok) {
    empty.hidden = false;
    if (d.noSala) { empty.textContent = tl("ui.hx.noSala"); return; }
    empty.replaceChildren(el("span", { text: tl(d.reason === "no catalog file yet" ? "ui.hx.noFile" : "ui.hx.badFile", { reason: d.reason || "" }) }), " ", el("code", { text: d.path || "" }));
    return;
  }
  const shown = visibleRows(d.rows, hx.filter, hx.strength);
  line.textContent = [tl("ui.hx.generated"), kstWords(d.generated_at) || "—", tl("ui.hx.rowsShown", { n: shown.length })]
    .concat(d.skipped ? [tl("ui.hx.skipped", { n: d.skipped })] : []).join(" · ");
  shown.forEach((r, i) => rows.append(rowNode(r, i)));
  if (!shown.length) { empty.hidden = false; empty.textContent = tl("ui.hx.noRows"); }
}
async function load() {
  const seq = ++hx.seq;
  try {
    const r = await apiFetch("api/harness", { cache: "no-store" }, { tries: 1 });
    const d = await r.json().catch(() => null);
    if (seq !== hx.seq) return;
    if (!r.ok || !d || typeof d !== "object") throw new Error(tl("common.serverAnswered", { status: r.status }));
    hx.data = d; hx.error = null;
  } catch (e) {
    if (seq !== hx.seq) return;
    hx.data = null; hx.error = e && e.message ? e.message : String(e);
  }
  render();
}
/* the click-only boxes (the meanings of the two chip rows and each row's Details): a click toggles its own and shuts the others, a press elsewhere and Escape shut all */
const TIPS = "#harness-pane .hx-tip";
const openTips = () => [...document.querySelectorAll(TIPS + '[aria-expanded="true"]')];
function tip(btn, on) {
  const pop = document.getElementById(btn.getAttribute("aria-controls"));
  if (!pop) return;
  pop.hidden = !on;
  btn.setAttribute("aria-expanded", String(on));
  if (on && typeof explainPlace === "function") explainPlace(pop);
}
function bind() {
  if (hx.bound) return;
  hx.bound = true;
  document.addEventListener("click", (e) => {
    if (!document.body.classList.contains("harness-open")) return;
    const btn = e.target.closest ? e.target.closest(TIPS) : null;
    const inBox = e.target.closest ? e.target.closest("#harness-pane .hx-pop") : null;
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
  for (const c of document.querySelectorAll("#hx-chips .hx-chip")) c.addEventListener("click", () => { hx.filter = c.dataset.f; render(); });
  for (const c of document.querySelectorAll("#hx-schips .hx-chip")) c.addEventListener("click", () => { hx.strength = hx.strength === c.dataset.s ? "" : c.dataset.s; render(); });
}
function show() { bind(); load(); render(); }   // the file is small and read again each time the page opens
function hide() { hx.seq++; for (const b of openTips()) tip(b, false); }
SalaI18n.onChange(() => { if (hx.bound) render(); });
return { show, hide, reload: load };
})();
