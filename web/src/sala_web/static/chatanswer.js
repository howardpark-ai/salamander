"use strict";
/* Answering an item that waits on the owner from the chat session's page: the board's own frame, in the strip's row of the item (opened by a tap or a click on its arrow or title: the row's line never changes, its body opens under it) and
   under the reply that marks it (a line `[card: <id>]`, see markers()). The card is the strip's own row (app.js's maker, given to strip()) with its body always open: a step's words (read once from api/v3/item/<key>, see "a step's words"), or, for a decision, the frame, which draws the question, its choices and Send, and sends them
   to the board itself. Nothing here writes anything, except behind the flag SALA_CHAT_TAP_ANSWER (off unless the page says data-tap="1", see "a tap on a card"). The page always holds this file and chatanswer.css. app.js calls strip() in place of drawing the first list's rows itself; chatlayer.js asks thread() what stands under each reply, and
   hands it the redraw to call when the known items change. Neither part needs the other: with one of them absent the other works as it does.

   WHICH ITEMS. A row of the first list with an id and the address of a board item's page (.../items/<n>), unless the list says it is a step (`kind`). Its
   frame is <that page>/answer-frame, and its messages are taken from that address's origin alone. A decision, or a row of unknown kind, may still have
   nothing to pick: the frame says so (`closed`), and the row or card is then the plain title link.

   A FRAME IS NEVER MOVED OR MADE AGAIN BY A REDRAW (a browser reloads a frame whose element is moved in the page). A row that holds one stays where it is
   in the document: the others are put around it, and the style `order` gives what is seen. A card stands after its message as an element of its own. A strip
   row's frame is made at the row's first opening and then kept, hidden while the row is closed. The row is the one row of both tabs (app.js), drawn once.

   A CARD'S FRAME IN VIEW DOES NOT MOVE (keepPlace()): a finger may be on a button in it. A card's own link, button or field under a finger is held before
   any frame (pressed). While a frame is in view, a height change anywhere keeps the one that
   said it was pressed (tapped), or else under the finger, or last pressed, or else most in view (seenFrame()) where it is, at the thread's end too; a frame made again starts at the height the last one said,
   a changed question keeps its room until the new one says its own, and app.js takes its jump button away while it would lie over a frame (covers()). A new reply still takes a thread at its end to the end
   (chatScroll.heldAt). Room kept for a box that shrank is let go when the box next changes or is out of view (release()).
   For timing.press ms after a frame says it was pressed, what would grow or shrink anywhere else waits and is done then (keepPlace()): the app's WebView
   cancels the touch when something above the frame grows under a finger, even with the frame held where it is. The pressed frame's own changes go on.

   CARDS ARE ASKED FOR. A card stands only where an assistant reply has a marker line of its own, `[card: <id>]` or `[card: [<label>](<item url>)]`,
   outside code and quotes (markers()); the marker lines are then taken out of the reply's text (hideMarks()). Several markers give several cards in the
   order written.

   ONE CARD AN ITEM. An item has one card in the whole thread, under the newest reply that marks it. An earlier card goes, with its frame, as soon as the
   newer one is made. A frame in the middle of sending is never cut: its card is kept, not shown, until the frame says something else. A card is only for an
   item on the first list. An item that leaves the list takes its card away, with its frame, except a card whose own frame reported `sending` in this page
   session (the owner sent the answer from it): that one stays, as his receipt, and is the item's one card. No card is ever made for an item that is not on
   the list.

   MESSAGES are taken only from the window of a frame made here (held in `frames`, never looked up by a selector a reply's markup could answer) and from
   that frame's origin, and only in the board's own shape (read()). Every message to a frame names its origin.

   WITH THE KEYBOARD UP (the composer has the focus and the visible height is short, or a strip frame says a person types in it on a touch screen) and a row
   open, the list takes the pane but THREAD px, which the thread keeps (chatanswer.css, body.ans-kbd). A frame's "typing" is a soft keyboard only where the
   pointer is coarse: on a PC, a focused field in the frame leaves the list at its usual bound (40vh), so the thread stays readable beside it. */
window.SalaAnswerFrame = (() => {
  // ms: no message by then shows the plain link; the least time between two reloads for a changed question; how long after a frame's `pressed` the
  // others' changes wait (a frame says no release, so this is a time: longer than a slow tap)
  const timing = { silent: 8000, again: 10000, press: 1000 };
  const FIRST = 160, LOW = 40, HIGH = 2000;        // a frame's height before it says one, and the range a said one is held to
  const STEP_FRESH = 15000, STEP_PARALLEL = 2, STEP_KEEP = 80;   // the server keeps an item's read as long as STEP_FRESH, so a copy younger than that is shown as it is
  const THREAD = 72;                               // about three lines
  const STATES = new Set(["open", "sending", "answered", "changed", "closed", "signed_out"]);
  const WAITING = new Set(["", "open", "changed", "signed_out"]);   // the states of an item that can still be answered by the reader
  const ASKS = new Set(["open", "sending", "changed"]);   // the states of a frame that has shown a question
  const LINES = { answered: "chat.answer.answered", sending: "chat.answer.sending", changed: "chat.answer.changed" };   // under a card
  const SHORT = { ...LINES, changed: "chat.answer.changedShort" };                                                    // at the end of a row's line

  /* ---------- pure parts (held by web/tests/test_chat_answer.py in node) ---------- */
  // the id text a card shows for an item: the one place that says how it is written, today the id exactly as the board names it
  const itemIdLabel = (id) => id;
  // the frame of an item: from the address of its page on a web server (.../items/<n>); null for any other address
  function address(url) {
    let u;
    try { u = new URL(String((window.SalaAppLinks ? SalaAppLinks.page(url) : url) || "")); } catch { return null; }   // in the app, the page on the app's board (applinks.js)
    if (u.protocol !== "https:" && u.protocol !== "http:") return null;
    // the board's own link to an item is `<site root>/?item=<board name>/<id>` (the home page with the item open): the item's page, and so its frame, is under the board's name
    if (/^\/*$/.test(u.pathname)) {
      const q = /^([A-Za-z0-9][A-Za-z0-9_-]*)\/([^/]+)$/.exec(u.searchParams.get("item") || "");
      return q ? { origin: u.origin, item: q[2], page: u.origin + "/" + q[1] + "/items/" + encodeURIComponent(q[2]) } : null;
    }
    const m = /^(.*\/items\/([^/]+))\/*$/.exec(u.pathname);
    if (!m) return null;
    let item = m[2];
    try { item = decodeURIComponent(item); } catch { /* as written */ }
    return { origin: u.origin, item, page: u.origin + m[1] };
  }
  // the link that opens an item's page: the page address() reads from any of `?item=<board>/<id>`, `<board>/items/<id>`, the older `/items/<n>`; any other address as it came
  function itemPage(url) {
    const a = address(url);
    return a ? a.page : url;
  }
  // a marker written as the older board#N (an old reply's) names the one of `ids` that carries its number under a board's name (ops#N); null when none or several do
  function legacyId(id, ids) {
    const m = /^board#(\d+)$/.exec(String(id || ""));
    if (!m) return null;
    const same = ids.filter((x) => (/^[A-Za-z][A-Za-z0-9_-]*#(\d+)$/.exec(x) || [])[1] === m[1]);
    return same.length === 1 ? same[0] : null;
  }
  // the marker lines of a reply, in order: {i: the line's index, id} or {i, url}. A marker is a line of its own (up to three spaces in), outside a fenced
  // block; a line in a quote, a list or an inline code span, or a marker with a letter missing, is not one. A line that is still being written is not one either
  const FENCE = /^ {0,3}(`{3,}|~{3,})(.*)$/, MARK = /^ {0,3}\[card: (?:\[[^\]\n]*\]\((https?:\/\/[^\s)]+)\)|([^\s[\]()`]+))\]\s*$/;
  function markers(text) {
    const out = [];
    let fence = null;
    String(text || "").split("\n").forEach((line, i) => {
      const f = FENCE.exec(line);
      if (fence) { if (f && f[1][0] === fence[0] && f[1].length >= fence.length && !f[2].trim()) fence = null; return; }
      if (f) { fence = f[1]; return; }
      const m = MARK.exec(line);
      if (m) out.push({ i, url: m[1] || null, id: m[2] || null });
    });
    return out;
  }
  // the reply's text with its marker lines taken out (what the page shows; the stored text keeps them)
  function hideMarks(text) {
    const gone = new Set(markers(text).map((k) => k.i));
    return String(text || "").split("\n").filter((_, i) => !gone.has(i)).join("\n");
  }
  // the pieces of a step's words: [{ text }] and [{ text, url }] for each [text](url) with an http(s) address, in order; nothing else is read as markup
  function stepParts(text) {
    const out = [], re = /\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)/g, s = typeof text === "string" ? text : "";
    let at = 0, m;
    while ((m = re.exec(s))) {
      if (m.index > at) out.push({ text: s.slice(at, m.index) });
      out.push({ text: m[1], url: m[2] });
      at = m.index + m[0].length;
    }
    if (at < s.length) out.push({ text: s.slice(at) });
    return out;
  }
  // the fields of a decision's ask line `Decide: <question> · Recommend: <option> · Stakes: <text> · By: <date or "no date">`: [{ field, text, parts }] in order, `parts` being the
  // stepParts of the text. An ask whose first field is not one of these names, or that names one twice, is one part with field "" and the whole text, so nothing is lost
  const ASK_FIELD = /^(Decide|Recommend|Stakes|By):[ \t]*([\s\S]*)$/;
  function askParts(text) {
    const s = typeof text === "string" ? text : "", whole = [{ field: "", text: s, parts: stepParts(s) }];
    const got = s.split(/ · (?=(?:Recommend|Stakes|By):)/).map((x) => ASK_FIELD.exec(x.trim()));
    if (got.some((m) => !m) || new Set(got.map((m) => m[1])).size !== got.length) return whole;
    return got.map((m) => ({ field: m[1].toLowerCase(), text: m[2].trim(), parts: stepParts(m[2].trim()) }));
  }
  // how the page asks for an item's words (api/v3/item/<key>, which the item sheet reads too): the item's number as digits and, for an item of another board, its reference; null when the id holds no number
  function readOf(id, w) {
    const m = /(\d+)$/.exec(String(id || ""));
    if (!m) return null;
    const ref = w && typeof w.ref === "string" && /^(?:[A-Za-z][A-Za-z0-9_-]{0,39}#)?[a-z]?[1-9][0-9]{0,8}$/.test(w.ref) ? w.ref : "";
    return { key: m[1], ref, home: !!ref && w.home === true, ck: (ref && w.home === true ? "~" : "") + (ref || m[1]) };
  }
  // what a message from the frame of `item` says, or null when it is not one. `pressed` (a finger or button went down in the frame) says nothing else
  function read(d, item) {
    if (!d || typeof d !== "object" || d.source !== "stackshot" || d.kind !== "answer-frame" || d.v !== 1 || d.item !== item) return null;
    if (d.event === "pressed") return { pressed: true };
    if (!STATES.has(d.state)) return null;
    const height = Number.isFinite(d.height) && d.height > 0 ? Math.min(HIGH, Math.max(LOW, Math.ceil(d.height))) : null;
    return { state: d.state, height, typing: d.typing === true };
  }

  // The choices a card offers when it can be tapped: the labels the board sent (api/v3/item `options`) as {label, rec}, `rec` the one the ask recommends (its `Recommend:` words, compared
  // with case and spacing ignored). A board that sends no labels still offers the recommended one, if the ask names it; the free text is always there
  const norm = (x) => String(x || "").replace(/\s+/g, " ").trim().toLowerCase();
  function tapOptions(ask, options) {
    const rec = askParts(ask).filter((p) => p.field === "recommend").map((p) => p.parts.map((x) => x.text).join("").trim())[0] || "";
    const labels = (Array.isArray(options) ? options : []).filter((x) => typeof x === "string" && x.trim());
    if (!labels.length && rec) labels.push(rec);
    return labels.map((label) => ({ label, rec: !!rec && norm(label) === norm(rec) }));
  }
  // the body a tap posts: a label or free words (exactly one) and the ask's reference, which the card was drawn from
  function tapBody(kind, value, ref) {
    const v = typeof value === "string" ? value.trim() : "";
    return v && ref && (kind === "choice" || kind === "text") ? JSON.stringify({ [kind]: v, ref }) : null;
  }

  /* ---------- state ---------- */
  const items = new Map();    // id -> {id, subject, url, at, listed, state, row}
  const cards = new Map();    // "<message uuid>\n<id>" -> a card under a reply: {it, node, title, line, slot, newest, box, seq, sent}; sent: its frame once said "sending"
  const frames = new Map();   // iframe element -> its box: the only frames that are listened to
  const steps = new Map();    // read key -> {text, at, busy}: the step words of an item whose card shows them, each read at most once in STEP_FRESH ms
  const waits = [];           // reads waiting for a turn (STEP_PARALLEL at a time)
  let reading = 0;
  const heights = new Map();  // surface and item page -> the height its frame last said, which a frame made again for it starts at
  const kept = new Set();     // boxes holding the room they had before they shrank (holdStill), until release() or their next change
  let pressed = null;         // a card's own link, button or field a pointer is down on; the page hears no press inside a frame
  let tapped = null;          // the frame that last said it was pressed, until the page hears a press of its own or a mouse elsewhere
  let press = null;           // {frame, timer}: the frame pressed less than timing.press ms ago
  const later = [];           // {node, change}: what keepPlace() holds back during a press, in the order it came
  let openId = null, made = 0, redraw = null, ui = null, makeRow = null;   // makeRow: app.js's row maker, given to strip(): a card is drawn with it

  const theme = () => {
    const t = document.documentElement.getAttribute("data-theme");
    return (t ? t === "light" : matchMedia("(prefers-color-scheme: light)").matches) ? "light" : "dark";
  };
  // `surface`: the screen that holds the frame, under which the board logs a send from it ([a-z][a-z0-9-]{0,31})
  const source = (it, surface) => it.at.page + "/answer-frame?lang=" + SalaI18n.lang + "&theme=" + theme() + "&surface=" + surface;

  /* ---------- frames ---------- */
  function make(it, surface) {
    // no scrollbar inside the frame: the frame is as tall as its page says. A scrollbar there would take room from the page, whose words then wrap into a
    // taller page; given that height the bar goes, the page is short again, and where the bar comes back the two heights take turns with no end
    const frame = el("iframe", { class: "ans-frame", scrolling: "no", ...tx("chat.answer.frame", { id: it.id }, "title") });
    frame.style.height = (heights.get(surface + " " + it.at.page) || FIRST) + "px";
    frame.setAttribute("src", source(it, surface));
    frame.style.visibility = "hidden";   // until its first report: the board's own content (an old answer, say) is not seen; the frame still loads and runs
    const box = { it, frame, surface, origin: it.at.origin, item: it.at.item, theme: theme(), reported: false, silent: false, typing: false,
      timer: 0, reloaded: false, reloadedAt: 0, state: "", asked: false, quiet: false };   // state: its last word; asked: it has shown a question; quiet: that word is an answer it never asked
    frames.set(frame, box);
    arm(box);
    return box;
  }
  function arm(box) {
    clearTimeout(box.timer);
    box.timer = setTimeout(() => {
      if (frames.get(box.frame) !== box || box.reported) return;
      box.silent = true;
      repaint(box.it);
    }, timing.silent);
  }
  function drop(box) {
    if (!box) return;
    clearTimeout(box.timer);
    frames.delete(box.frame);
    box.frame.remove();
  }
  // only to a frame that has spoken: before that its window may hold no page of the board's yet, and a page that loads reads the address's own words
  function post(box, words) {
    if (box.reported && box.frame.contentWindow) box.frame.contentWindow.postMessage({ source: "sala", kind: "answer-frame", v: 1, ...words }, box.origin);
  }
  const boxesOf = (it) => [...frames.values()].filter((b) => b.it === it);
  const refresh = (it) => { for (const b of boxesOf(it)) post(b, { do: "refresh" }); };
  function retheme() {
    const t = theme();
    for (const b of frames.values()) if (b.reported && b.theme !== t) { b.theme = t; post(b, { do: "theme", theme: t }); }
  }
  // the same frame element loads the new question; replace() adds nothing to the page's history
  function reload(box) {
    Object.assign(box, { reloaded: true, reloadedAt: Date.now(), reported: false, typing: false, theme: theme() });
    arm(box);
    box.frame.contentWindow.location.replace(source(box.it, box.surface));
  }
  function onMessage(e) {
    if (!e.source) return;
    const box = [...frames.values()].find((b) => b.frame.contentWindow === e.source);
    if (!box || e.origin !== box.origin) return;
    const m = read(e.data, box.item);
    if (!m) return;
    if (m.pressed) { tapped = box.frame; holdPress(box.frame); return; }
    clearTimeout(box.timer);
    Object.assign(box, { reported: true, silent: false, typing: m.typing, state: m.state });
    // a frame is seen from its first report; with a height to take, only once it has it, so that keepPlace() does not count it as seen before
    if (!m.height) box.frame.style.visibility = "";
    // a frame that never showed a question does not make its answer the item's: an answer to an old question is not one to show. Its card and row are plain
    if (ASKS.has(m.state)) box.asked = true;
    box.quiet = m.state === "answered" && !box.asked;
    // the owner sent the answer from a card: that card stays when its item leaves the list
    if (m.state === "sending") { const card = [...cards.values()].find((c) => c.box === box); if (card) card.sent = true; }
    if (!box.quiet) box.it.state = m.state;
    // a quiet answer shows the item plain where nothing has been asked: the rows too. An item that has an answer or a question keeps it
    else if (["", "closed", "signed_out"].includes(box.it.state)) box.it.state = "closed";
    repaint(box.it);
    if (!frames.has(box.frame)) return;   // an earlier card whose send is over: it went in the repaint, with this frame
    if (m.height) keepPlace(box.frame, () => {
      // a changed question is read again in the same frame: the room it has is kept until the new page says its own
      box.frame.style.height = (m.state === "changed" ? Math.max(m.height, parseFloat(box.frame.style.height)) : m.height) + "px";
      box.frame.style.visibility = "";
      heights.set(box.surface + " " + box.it.at.page, m.height);
      box.frame.setAttribute("scrolling", e.data.height > HIGH ? "auto" : "no");   // a page taller than a frame is held to scrolls inside it
    });
    retheme();
    // a changed question is read again once: not again until the frame has said something else, and never twice in a short time
    if (m.state !== "changed") box.reloaded = false;
    else if (!box.reloaded && Date.now() - box.reloadedAt >= timing.again) reload(box);
  }

  /* ---------- drawing ---------- */
  // the card frames a person sees or could: in the thread, not hidden
  const cardFrames = () => [...frames.keys()].filter((f) => $("#chat").contains(f) && f.getClientRects().length && getComputedStyle(f).visibility !== "hidden");
  // The card frame in view a finger may be on: the one that said it was pressed (tapped), else the one under the pointer, else the one last pressed (a frame's
  // own events never reach this page, but it keeps :hover and the focus after a press). With a board that says no press, a first one shows neither until the
  // finger lifts: then the one with the largest share of itself in view, the topmost of equals.
  function seenFrame() {
    const view = pane().getBoundingClientRect();
    const share = (f) => { const r = f.getBoundingClientRect(); return Math.max(0, Math.min(r.bottom, view.bottom) - Math.max(r.top, view.top)) / r.height; };
    const seen = cardFrames().filter((f) => share(f) > 0).sort((a, b) => a.getBoundingClientRect().top - b.getBoundingClientRect().top);
    return seen.find((f) => f === tapped) || seen.find((f) => f.matches(":hover")) || seen.find((f) => f === document.activeElement)
      || seen.reduce((best, f) => (!best || share(f) > share(best) + 0.01 ? f : best), null);
  }
  // true when `node` lies over a card's frame (app.js takes its jump button away there: nothing of the page's own covers a frame's buttons)
  function covers(node) {
    const a = node.getBoundingClientRect();
    return cardFrames().some((f) => {
      const r = f.getBoundingClientRect();
      return a.bottom > r.top && a.top < r.bottom && a.right > r.left && a.left < r.right;
    });
  }
  // `held` stays where it is on the screen while `node` grows or shrinks, at the thread's end too
  function holdStill(held, node, change) {
    const p = pane(), top = () => held.getBoundingClientRect().top, was = top(), size = p.scrollHeight;
    const room = node.tagName === "IFRAME" ? node.parentElement : node, tall = room.offsetHeight;
    const atEnd = chatScroll.pinned || chatScroll.heldAt === p.scrollTop;
    // a frame or control the change took away (a closed question) has nothing to keep still
    const there = () => held.getClientRects().length > 0 && getComputedStyle(held).visibility !== "hidden";
    const back = () => { if (there() && top() !== was) p.scrollTop += top() - was; };
    change();
    back();
    // the thread got too short to be scrolled that far: the box that shrank keeps the room it had
    if (there() && Math.abs(top() - was) >= 1) { room.style.minHeight = tall + "px"; kept.add(room); back(); }
    if (p.scrollHeight !== size) {
      chatScroll.toggledAt = performance.now();   // app.js: the view is left where it is, not taken to the end, as after a fold
      chatScroll.pinned = chatScroll.pinned && distFromBottom() < NEAR_BOTTOM;
    }
    chatScroll.lastTop = p.scrollTop;
    chatScroll.heldAt = atEnd && !chatScroll.pinned ? p.scrollTop : null;   // app.js: a new message takes the end while the view stays here
    updateJump();
  }
  // the pane was scrolled: a box out of view lets go of the room it kept, and what is in view stays where it is
  function release() {
    const view = pane().getBoundingClientRect();
    for (const room of kept) {
      const r = room.getBoundingClientRect();
      if (room.isConnected && r.bottom > view.top && r.top < view.bottom) continue;
      const at = scrollAnchor();
      room.style.minHeight = "";
      kept.delete(room);
      restoreAnchor(at);
      updateJump();
    }
  }
  // a second press starts the time again, and what waits goes on waiting
  function holdPress(frame) {
    if (press) clearTimeout(press.timer);
    press = { frame, timer: setTimeout(endPress, timing.press) };
  }
  function endPress() {
    if (!press) return;
    clearTimeout(press.timer);
    press = null;
    for (const w of later.splice(0)) place(w.node, w.change);
    layoutSoon();
  }
  // every change that may grow or shrink something goes through here: during a press, one that is not of the pressed frame's own place waits
  function keepPlace(node, change) {
    if (press && !node.contains(press.frame)) { later.push({ node, change }); return; }
    // a box pressed now may have changes waiting from the press before: they go first
    for (const w of later.filter((x) => x.node === node)) { later.splice(later.indexOf(w), 1); place(node, w.change); }
    place(node, change);
  }
  // the pane keeps its place while something in it grows or shrinks: a card frame in view does not move; with none in view, at the thread's end it stays
  // there, and what is above the reader moves nothing
  function place(node, change) {
    const own = change;
    change = () => {   // the next change of a box lets go of the room it kept
      for (const room of kept) if (node.contains(room) || room.contains(node)) { room.style.minHeight = ""; kept.delete(room); }
      own();
    };
    if (state.tab !== "chat" || !pane().contains(node)) { change(); return; }
    const held = pressed && pressed.isConnected && pressed.getClientRects().length ? pressed : seenFrame();
    if (held) { holdStill(held, node, change); return; }
    const pinned = chatScroll.pinned;
    const at = !pinned && $("#chat").contains(node) && node.getBoundingClientRect().bottom <= pane().getBoundingClientRect().top ? scrollAnchor() : null;
    change();
    if (pinned) scrollToBottom(); else if (at) restoreAnchor(at);
    updateJump();
  }
  // every place of an item shows the last state any of its frames said (a shut row's frame need not say it again); silence is each frame's own
  // nothing to pick, or no frame to show (`box`, this place's own, is silent, quiet or signed out): the title link, as with no frame at all
  // (a viewer who is signed out of the board signs in on the item's page, which the title opens)
  const plain = (it, box) => it.state === "closed" || !!(box && (box.silent || box.quiet || box.state === "signed_out"));
  function say(node, key) {
    node.hidden = !key;
    if (key) node.setAttribute("data-i18n", key); else node.removeAttribute("data-i18n");
    node.textContent = key ? tl(key) : "";
  }
  const link = (cls, url, extra) => el("a", { class: cls, href: url, target: "_blank", rel: "noopener noreferrer", ...extra });

  function paintRow(it) {
    const r = it.row;
    if (!r) return;
    const s = it.state, off = plain(it, r.box), open = openId === it.id && !off;
    r.li.classList.toggle("ans-plain", off);
    r.li.classList.toggle("ans-open", open);
    r.li.classList.toggle("ans-framed", open && !!r.box && !!r.box.reported && !r.box.silent);   // the board's frame draws the question and its choices itself: the row's own words (v3-strip.js) stay out
    r.li.classList.toggle("ans-done", s === "answered" && !(r.box && r.box.quiet));
    r.toggler.hidden = off;
    r.toggler.setAttribute("aria-expanded", String(open));
    r.body.hidden = openId !== it.id;
    // the line has a word at most (the long sentence of a changed question is in the body); an open row's frame says the rest itself
    say(r.line, off ? null : s === "changed" || !open ? SHORT[s] : null);
    r.note.hidden = !(open && s === "changed");
    // a frame that has not reported is hidden: say it is loading rather than leave an empty box (a loaded-again frame keeps showing its last page)
    r.loading.hidden = !(open && r.box && !r.box.reported && !r.box.silent && !r.box.reloadedAt);
    r.line.classList.toggle("ans-ok", s === "answered");
  }
  const cardsOf = (it) => [...cards.values()].filter((c) => c.it === it);
  const newestOf = (it) => cardsOf(it).find((c) => c.newest);
  const sending = (c) => !!(c.box && c.box.state === "sending");
  function removeCard(key, c) {
    drop(c.box);
    c.node.remove();
    cards.delete(key);
  }
  function paintCard(c) {
    const it = c.it, s = it.state;
    // a card that can be tapped (flag on, the newest card of a decision still waiting, its ask's reference read) shows the choices as buttons in the frame's place; the frame keeps running, hidden
    const tapWant = tapOn() && c.newest && it.kind !== "step" && it.listed && !c.tapDone && WAITING.has(s) && !(c.box && c.box.quiet);
    if (tapWant) wantStep(it, true);
    const read = it.stepKey ? steps.get(it.stepKey) : null, tap = tapWant && read && read.ref ? read : null;
    const off = plain(it, c.box) || !!tap || !!c.tapDone;   // a boolean always: classList.toggle(name, undefined) flips the class instead of setting it
    c.node.classList.toggle("ans-newest", c.newest);   // a card without it is an earlier one still sending: not shown (chatanswer.css)
    c.node.classList.toggle("ans-plain", off);
    c.node.classList.toggle("ans-done", c.tapDone || (s === "answered" && !(c.box && c.box.quiet)));
    const words = it.id + "\n" + it.subject + "\n" + it.url + "\n" + (typeof chatView !== "undefined" && chatView.fresh && chatView.fresh.has(it.id));
    if (c.words !== words) {
      const had = c.words !== undefined;
      c.words = words;
      const fresh = makeRow(it.w);
      if (had) c.li.querySelector(":scope > .wait-line").replaceWith(fresh.querySelector(":scope > .wait-line"));
    }
    paintStep(c.step, it);
    // a decision whose frame shows nothing (plain) but can still be answered (waiting on the reader: no word yet, open, changed or signed out): its question
    // and the link to answer it on the board stand in the frame's place. A closed or answered item (or one whose answer is on its way, or a quiet answer) has none
    const ask = off && c.newest && it.kind !== "step" && WAITING.has(it.state) && WAITING.has(c.box ? c.box.state : "") && !(c.box && c.box.quiet);
    if (ask) wantStep(it, true);
    paintAsk(c.ask, it, ask || !!tap || c.tapDone, c, tap);
    say(c.line, c.tapDone ? LINES.answered : c.tapBusy ? LINES.sending : !off && s === "changed" ? LINES.changed : null);
  }
  // an earlier card is here only while its frame is sending (thread()): once that is over it goes
  function settle(it) {
    if (!newestOf(it)) return;   // the thread is about to be drawn again, which says which card is the item's
    for (const [key, c] of cards) if (c.it === it && !c.newest && !sending(c)) removeCard(key, c);
  }
  // something about the item changed: every place of it is painted
  function repaint(it) {
    settle(it);
    if (it.row) keepPlace(it.row.li, () => paintRow(it));
    if (it.stepBox) keepPlace(it.stepBox, () => paintStep(it.stepBox, it));
    for (const c of cardsOf(it)) keepPlace(c.node, () => paintCard(c));
    for (const b of boxesOf(it)) if (b.said) b.said(plain(it, b));
    layoutSoon();
  }

  /* ---------- a step's words ---------- */
  // A step has nothing to pick, so it has no frame: its words are what the owner is to do. They come from the item's own read (api/v3/item/<key>, the one the item
  // sheet makes, kept by the server for STEP_FRESH ms and answered stale when the board cannot be reached). One read per item per STEP_FRESH, STEP_PARALLEL at
  // a time, made only for a card under a reply or an open strip row, never on a timer; a read that fails leaves the words as they were (none: the line alone).
  const stepText = (it) => {
    const e = it.kind === "step" && it.listed ? steps.get(it.stepKey) : null;
    return e ? e.text : "";
  };
  function paintStep(node, it) {
    const text = stepText(it);
    if (node.dataset.text !== text) {
      node.dataset.text = text;
      node.replaceChildren(...stepParts(text).map((p) => (p.url ? link("ans-step-link", p.url, { text: p.text }) : document.createTextNode(p.text))));
    }
    node.hidden = !text;
  }
  // the question of a decision (api/v3/item `ask`, from the same read and copy as a step's words) and the link to the item's brief page, where the board's
  // own buttons answer it. The page writes nothing: it holds the question and the way to the board
  const ASK_LINK = "chat.answer.board";
  // the lines of an ask: the question (its links drawn as links), then the recommended option, the stakes and, unless it says "no date", the due date, each in the page's language
  function askLines(text) {
    const out = [], by = {}, words = (p) => p.parts.map((x) => x.text).join("");
    for (const p of askParts(text)) if (p.text) by[p.field] = p;
    const q = by[""] || by.decide;
    if (q) out.push(el("p", { class: "ans-ask-text" }, ...q.parts.map((x) => (x.url ? link("ans-step-link", x.url, { text: x.text }) : document.createTextNode(x.text)))));
    const more = (key, name, p, cls) => out.push(el("p", { class: "ans-ask-more " + cls, ...tx(key, { [name]: words(p) }) }));
    if (by.recommend) more("chat.answer.recommend", "label", by.recommend, "ans-ask-rec");
    if (by.stakes) more("chat.answer.stakes", "text", by.stakes, "ans-ask-stakes");
    if (by.by && !/^no date$/i.test(by.by.text)) more("chat.answer.by", "date", by.by, "ans-ask-by");
    return out;
  }
  // `tap` (the item's read, with the ask's reference) puts the choices where the link to the board stands; the link stays, last. A card whose answer was taken (`c.tapDone`) shows the question alone
  function paintAsk(node, it, on, c, tap) {
    const e = it.stepKey ? steps.get(it.stepKey) : null, text = on && e ? e.ask : "", page = on ? itemPage(it.url) : "";
    const t = c && tap ? c.tapView || (c.tapView = { note: "" }) : null;
    const key = on ? [text, page, tap ? tap.ref + "\n" + (tap.options || []).join("\n") + "\n" + t.note + "\n" + !!c.tapBusy : "", c && c.tapDone].join("\n") : "";
    if (node.dataset.key !== key) {
      node.dataset.key = key;
      node.replaceChildren(...(on ? [...askLines(text), ...(t ? tapControls(c, it, tap) : []), ...(c && c.tapDone ? [] : [link("ans-ask-link", page, { "data-i18n": ASK_LINK, text: tl(ASK_LINK) })])] : []));
    }
    node.hidden = !on;
  }
  /* ---------- a tap on a card ---------- */
  // Behind the flag SALA_CHAT_TAP_ANSWER: the server marks the page data-tap="1" only then, for the owner. A tap posts to api/v3/item/<id>/answer with the ask's reference
  // (the question the card was drawn from). The server answers 200 (taken), 409 (the question changed or the item closed: nothing was written) or 502 (the board did not take it; code "refused": this server may not answer it)
  const tapOn = () => document.documentElement.dataset.tap === "1";
  const TAP_NOTES = { stale: "chat.answer.tapStale", refused: "chat.answer.tapRefused", failed: "chat.answer.tapFailed" };
  async function tapSend(c, it, e, kind, value) {
    const body = tapBody(kind, value, e.ref);
    if (!body || c.tapBusy || c.tapDone) return;
    c.tapBusy = true;
    c.tapView.note = "";
    repaint(it);
    let code = "failed";
    try {
      const res = await fetch("api/v3/item/" + encodeURIComponent(it.id) + "/answer", { method: "POST", headers: { "Content-Type": "application/json" }, body });
      let d = null;
      try { d = await res.json(); } catch { /* no words */ }
      if (res.ok && d && d.ok) code = "";
      else if (res.status === 409) code = "stale";
      else if (d && d.code === "refused") code = "refused";   // no pass for that board, or the board does not take sala's key: trying again changes nothing
    } catch { /* the network: failed */ }
    c.tapBusy = false;
    if (!code) { c.tapDone = true; refresh(it); }
    else {
      c.tapView.note = code;
      // a changed question is read again at once (not from the copy the server keeps), and the card is drawn from it
      if (code === "stale") { e.fresh = true; e.at = 0; }
    }
    if (items.get(it.id) === it) repaint(it);
  }
  function tapControls(c, it, e) {
    const busy = !!c.tapBusy, note = c.tapView.note;
    const out = [];
    if (note) out.push(el("p", { class: "ans-tap-note", role: "status", ...tx(TAP_NOTES[note] || TAP_NOTES.failed) }));
    const opts = tapOptions(e.ask, e.options);
    if (opts.length) {
      out.push(el("div", { class: "ans-tap-opts", role: "group" }, ...opts.map((o) => el("button", { type: "button", class: "ans-tap-opt" + (o.rec ? " ans-tap-rec" : ""), disabled: busy, onclick: () => tapSend(c, it, e, "choice", o.label) },
      el("span", { class: "ans-tap-label", text: o.label }), o.rec ? el("span", { class: "ans-tap-mark", ...tx("chat.answer.tapRec") }) : null))));
    }
    const input = el("input", { type: "text", class: "ans-tap-input", maxlength: "4000", autocomplete: "off", disabled: busy, ...tx("chat.answer.tapOther", null, "placeholder"), ...tx("chat.answer.tapOther", null, "aria-label") });
    const send = el("button", { type: "submit", class: "ans-tap-send", disabled: busy, ...tx("chat.answer.tapSend") });
    out.push(el("form", { class: "ans-tap-form", onsubmit: (ev) => { ev.preventDefault(); tapSend(c, it, e, "text", input.value); } }, input, send));
    return out;
  }
  const stepBoxOf = (it) => it.stepBox || (it.stepBox = el("div", { class: "ans-step", hidden: true }));
  async function readStep(it, e) {
    const r = e.r;
    // a change the stream said before this read: the server's kept copy may be from before it, so the board is asked. A first read has no mark of its
    // own, and another reader's copy stays on the server for STEP_FRESH, so a change said that lately counts for it
    const changed = e.changed || (!e.at && Date.now() - saidAt < STEP_FRESH);
    e.changed = false;           // set again by one said while this read is under way
    if (changed) e.fresh = true;
    let ok = false;              // a read that answers with the item as it is now
    e.ok = false;
    try {
      if (typeof apiFetch !== "function") throw new Error("no api");
      const q = (r.ref ? "ref=" + encodeURIComponent(r.ref) + (r.home ? "&home=1" : "") : "") + (e.fresh ? (r.ref ? "&" : "") + "fresh=1" : "");   // fresh: the ask changed under a tap, so the server's copy is not the ask
      e.fresh = false;
      const res = await apiFetch("api/v3/item/" + r.key + (q ? "?" + q : ""), { cache: "no-store" }, { tries: 1 });
      if (res.ok) {
        const d = await res.json();
        ok = !(d && d.stale);   // stale: the server's own read failed and this is its last good copy, so the item is read again
        if (d && typeof d.step === "string") e.text = d.step.trim();
        if (d && typeof d.ask === "string") e.ask = d.ask.trim();
        // only a page with the flag on gets these (the server leaves them out otherwise)
        if (d && typeof d.ask_ref === "string") { e.ref = d.ask_ref; e.options = Array.isArray(d.options) ? d.options.filter((x) => typeof x === "string") : []; }
      }
    } catch { /* the words stay as they were */ }
    if (changed && !ok) e.changed = true;   // still owed: the next read asks the board too
    e.ok = ok && !e.changed;
    e.at = Date.now();
    e.busy = false;
    if (items.get(it.id) === it) {
      repaint(it);
      if (it.stepKey === e.r.ck && revOf(it.id) !== e.rev) wantStep(it, true);   // the revision moved while this read was under way
    }
    for (const f of [...e.on]) f(e);
  }
  function pump() {
    while (reading < STEP_PARALLEL && waits.length) {
      const [it, e] = waits.shift();
      reading++;
      readStep(it, e).finally(() => { reading--; pump(); });
    }
  }
  // `ask`: the card of a decision that shows no frame wants the question, which the item's read holds beside the step
  function wantStep(it, ask) {
    const r = (it.kind === "step" || ask) && it.listed ? readOf(it.id, it.w) : null;
    if (!r) return;
    const e = entryOf(r);
    it.stepKey = r.ck;
    const rev = revOf(it.id);
    if (due(e, rev)) askFor(it, e, rev);
  }
  // The revision of an item on the first list, as the chat data's row carries it (yourmove.py); undefined for any other item, or where the board sends none
  const revOf = (id) => { const it = items.get(id); return it && it.listed && it.w ? it.w.rev : undefined; };
  // A copy is read again when its item's revision is another than the one it was read at, and once it is STEP_FRESH old. While the chat screen's stream
  // is up (live.js) a good copy waits for a change instead, so a repaint on a timer asks for nothing. A hidden page reads nothing
  const due = (e, rev) => !e.busy && !document.hidden && ((rev !== undefined && rev !== e.rev) || (Date.now() - e.at >= STEP_FRESH && !(e.ok && window.SalaLive && SalaLive.serving())));
  // a copy with no revision has only the stream's word that something changed: the first draw once it is STEP_FRESH old reads it again. The mark is kept
  // apart from `ok`, which a read under way sets when it lands
  let saidAt = 0;   // when the stream last said so
  const said = () => { saidAt = Date.now(); for (const e of steps.values()) if (e.rev === undefined) { e.changed = true; e.ok = false; } };
  let waitSaid = null;   // the waiting items of the last chat answer: the rest of it says nothing about an item
  window.SalaLive?.on("chat", (doc) => {
    const now = doc ? JSON.stringify((doc.waiting || []).map((w) => [w.id, w.rev])) : null;
    if (now !== null && now === waitSaid) return;
    waitSaid = now;
    said();
  });
  window.SalaLive?.on("board", said);
  // a read is asked for: `rev` is the revision it is made at, and past the first read of a copy a new one asks the board, not the server's copy
  function askFor(it, e, rev) {
    if (rev !== undefined && rev !== e.rev && e.at) e.fresh = true;
    e.rev = rev;
    e.busy = true;
    waits.push([it, e]);
    pump();
  }
  // the owner opens an item's row: its words are read again, however new the copy is
  function reopen(w) {
    const r = w && w.id ? readOf(w.id, w) : null, e = r && steps.get(r.ck);
    if (e) { e.at = 0; e.ok = false; }
  }
  // the item's one copy of its words, made when first asked for
  function entryOf(r) {
    let e = steps.get(r.ck);
    if (!e) {
      e = { text: "", ask: "", options: [], at: 0, busy: false, r, on: new Set() };
      steps.set(r.ck, e);
      while (steps.size > STEP_KEEP) steps.delete(steps.keys().next().value);
    }
    return e;
  }
  // The words of the item of ANY row of the strip or the band, a row the page knows as a chat reply's card or not: `w` is {id, ref, home} as the row's title holds them.
  // Read like a step's (one read per STEP_FRESH, shared with every other place of the item); `done(e)` is called each time a read lands, and the copy so far is returned
  // ({ text, ask, options, at }; null when the id holds no number). `off()` takes the listener away.
  function words(w, done) {
    const r = w && w.id ? readOf(w.id, w) : null;
    if (!r) return null;
    const e = entryOf(r);
    if (done) e.on.add(done);
    const rev = revOf(w.id);
    if (due(e, rev)) askFor({ id: r.ck, listed: false }, e, rev);
    return e;
  }

  /* ---------- a sheet's frame ---------- */
  // The item sheet (v3-item.js) shows the answer of one item in a frame of its own: the same box a card makes, put in the slot the sheet gives (the
  // strip's row keeps its frame where it is; no frame is ever moved). `key` is the item's number as digits, or a reference that names a board (`pier#7`, the row of exactly that id); null when the page knows no item of that
  // number (it was not on the first list). `said(plain)` is told each time the item's frame state changes, `plain` true when there is nothing to pick.
  // The answer is the board's frame's own; nothing is written here. `detach()` takes the frame away.
  function attach(key, slot, said) {
    // a reference that names a board (`pier#7`) matches the row of that exact id: the same number on another board is another item
    const found = [...items.values()].filter((it) => (key.includes("#") ? it.id === key : (/(\d+)$/.exec(it.id) || [])[1] === key));
    const it = found.find((x) => x.listed) || found[0];
    if (!it) return null;
    wire();
    const box = make(it, "sala-item");
    box.said = said;
    slot.append(box.frame);
    return { frame: box.frame, detach() { drop(box); } };
  }

  /* ---------- the strip's rows ---------- */
  // A row of the strip is the row app.js draws (its one line: label, title, what it says), with what makes it answerable added to that same row: a word of its
  // state and a small arrow at the end of the line, and under the line its body. The row is never drawn twice and never changes its line: when the frame has
  // nothing to pick, or says nothing, the arrow and the body go and the line stays (a tap on the title then follows its link, as in any row).
  function buildRow(it, li) {
    const line = el("span", { class: "ans-line", hidden: true });
    const toggler = el("button", { type: "button", class: "ans-toggle", "aria-expanded": "false", ...tx("chat.answer.frame", { id: it.id }, "aria-label") }, el("span", { class: "chev", "aria-hidden": "true" }));
    const note = el("p", { class: "ans-note", hidden: true, ...tx("chat.answer.changed") }), loading = el("p", { class: "ans-loading", hidden: true, ...tx("chat.answer.loading") });
    const slot = el("div", { class: "ans-slot" }, loading);   // the line sits over the top of the frame's hidden box until the frame reports
    const board = link("ans-board", it.url, tx("chat.answer.open"));
    const body = el("div", { class: "ans-body", hidden: true }, note, slot, el("p", { class: "ans-more" }, board));
    li.classList.add("ans");
    li.wline.append(line, toggler);
    li.append(body);
    toggler.addEventListener("click", () => toggle(it));
    // the title opens the row too, while the row can open; a modified click or a middle click goes to the item's page as a link does
    li.addEventListener("click", (e) => {
      const a = e.target.closest(".wait-subj a.wait-link");
      if (!a || !li.contains(a) || e.defaultPrevented || e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || li.classList.contains("ans-plain")) return;
      e.preventDefault();
      toggle(it);
    });
    return { li, toggler, line, note, loading, slot, board, body, box: null, words: null };
  }
  // the row's words, from a row app.js just drew
  function fillRow(it, fresh, words) {
    const r = it.row;
    if (fresh !== r.li) r.li.querySelector(":scope > .wait-line > .wait-subj").replaceWith(fresh.querySelector(":scope > .wait-line > .wait-subj"));
    r.board.setAttribute("href", it.url);
    r.words = words;
  }
  function reveal(li) {
    const box = li.closest(".wait");
    if (!box) return;
    const over = li.getBoundingClientRect().top - box.getBoundingClientRect().top;
    if (over < 0 || li.getBoundingClientRect().bottom > box.getBoundingClientRect().bottom) box.scrollTop += over;
  }
  // one row is open at a time; closing one hides its frame and keeps it
  function toggle(it) {
    endPress();   // a click of the page's own: no finger is left on a frame
    openId = openId === it.id ? null : it.id;
    const r = it.row;
    if (openId === it.id && !r.box) { r.box = make(it, "sala-progress"); r.slot.append(r.box.frame); }
    for (const o of items.values()) {
      if (!o.row) continue;
      if (o.id !== openId && o.row.box) o.row.box.typing = false;
      keepPlace(o.row.li, () => paintRow(o));
    }
    if (openId === it.id) reveal(r.li);
    layoutSoon();
  }
  function dropRow(it) {
    if (!it.row) return;
    drop(it.row.box);
    it.row.li.remove();
    it.row = null;
    if (openId === it.id) openId = null;
  }
  function forget(it) {
    dropRow(it);
    for (const [key, c] of cards) if (c.it === it) removeCard(key, c);
    items.delete(it.id);
  }
  // the items of a list read; true when a reply may stand differently (an item new here, back, or worded anew)
  function learn(waiting) {
    let news = false;
    const listed = new Set();
    for (const w of waiting) {
      const at = w.id ? address(w.url) : null;
      if (!at) continue;
      listed.add(w.id);
      let it = items.get(w.id);
      if (it && it.kind !== (w.kind || "")) news = true;
      if (it && it.at.page !== at.page) { forget(it); it = null; }   // another page of the board: nothing of the old frame holds for it
      if (!it) {
        it = { id: w.id, subject: w.subject || "", url: w.url, at, listed: true, state: "", row: null, w, kind: "", stepKey: "", stepBox: null };
        items.set(w.id, it);
        news = true;
      } else if (!it.listed || it.subject !== (w.subject || "") || it.url !== w.url) {
        Object.assign(it, { subject: w.subject || "", url: w.url, listed: true });
        news = true;
        refresh(it);
      } else if (it.w && it.w.rev !== w.rev) news = true;   // the cards under the replies are drawn again, and read their words
      it.w = w;
      it.kind = w.kind || "";
    }
    // an item that left the list: its row goes, as every row does, and its cards go with their frames, except one the owner sent from in this page session (his
    // receipt), whose frame is told to read the item again
    for (const it of items.values()) if (it.listed && !listed.has(it.id)) {
      it.listed = false;
      dropRow(it);
      for (const [key, c] of cards) if (c.it === it && !c.sent) removeCard(key, c);
      refresh(it);
      news = true;
    }
    return news;
  }
  /* app.js hands over the first list (`list`) with what the last read holds (`waiting`) and its own row maker. A row that cannot be answered is that row. */
  function strip(list, waiting, rowMaker) {
    wire();
    makeRow = rowMaker;
    const news = learn(waiting), want = [];
    for (const w of waiting) {
      const fresh = rowMaker(w), it = w.id && address(w.url) ? items.get(w.id) : null;
      // a step has nothing to pick: its frame would only say `closed`, so its row is never given one (a row of unknown kind is, and the frame says). Its words
      // stand in the row under the line, drawn when the row is open (v3-strip.js; chatanswer.css), and are read then (show())
      if (!it || w.kind === "step") {
        if (it) { dropRow(it); paintStep(stepBoxOf(it), it); fresh.append(it.stepBox); }
        want.push(fresh);
        continue;
      }
      const words = fresh.innerHTML;
      if (!it.row) it.row = buildRow(it, fresh);
      if (it.row.words !== words) fillRow(it, fresh, words);
      if (!want.includes(it.row.li)) want.push(it.row.li);
    }
    const keep = new Set(want), held = new Set([...items.values()].filter((it) => it.row && it.row.box).map((it) => it.row.li));
    for (const n of [...list.children]) if (!keep.has(n)) n.remove();
    // from the end: every row but one that holds a frame is put before the row that follows it. A list with no row to answer is left as app.js would draw it
    const answers = want.some((n) => n.classList.contains("ans"));
    for (let i = want.length - 1, next = null; i >= 0; next = want[i], i--) {
      const n = want[i];
      if (n.parentNode !== list || (!held.has(n) && n.nextElementSibling !== next)) list.insertBefore(n, next);
      if (answers) n.style.order = String(i);
    }
    list.classList.toggle("ans-list", answers);
    for (const it of items.values()) repaint(it);
    if (news && redraw) redraw();
  }

  /* ---------- under the replies ---------- */
  /* chatlayer.js draws these messages: for each reply that has a card, the elements that stand after it (uuid -> [element]). An item's card is under the
     newest reply that marks it; no other reply has anything of it, but for a card still sending, kept unseen where it was. */
  // a marker names its item by the id, or by the address of the item's page (an id need not be the last part of that address)
  const markedItem = (k) => {
    if (!k.url) return items.get(k.id) || items.get(legacyId(k.id, [...items.values()].filter((it) => it.listed).map((it) => it.id))) || null;
    const at = address(k.url), same = at ? [...items.values()].filter((it) => it.at.page === at.page) : [];
    return same.find((it) => it.listed) || same[0] || null;
  };
  function thread(messages, again) {
    redraw = again;
    for (const [key, c] of cards) if (!c.node.isConnected) removeCard(key, c);   // the thread was taken down (another session, another conversation)
    const found = [], newest = new Map();
    for (const m of items.size ? messages : []) {
      if (m.role !== "assistant") continue;
      const text = m.blocks.filter((b) => b.kind === "text").map((b) => b.text).join("\n"), done = new Set();
      for (const k of markers(text)) {
        const it = markedItem(k), c = it && cards.get(m.uuid + "\n" + it.id);
        if (!it || done.has(it) || (!it.listed && !(c && c.sent))) continue;   // only an item on the first list; one that left it keeps only the card the owner sent from
        done.add(it);
        found.push([m.uuid, it]);
        newest.set(it, m.uuid);
      }
    }
    const here = new Map(), used = new Set();
    for (const [uuid, it] of found) {
      const key = uuid + "\n" + it.id, top = newest.get(it) === uuid;
      let c = cards.get(key);
      if (!top && !(c && sending(c))) continue;   // one card an item; an earlier one is kept only while its frame is sending
      used.add(key);
      if (!c) {
        // the card is the strip's own row (app.js's maker), its body always open: the step's words or the board's frame, and the one line of the item's state
        const line = el("p", { class: "ans-line", hidden: true }), slot = el("div", { class: "ans-slot" }), step = el("div", { class: "ans-step", hidden: true }), ask = el("div", { class: "ans-ask", hidden: true });
        const li = makeRow(it.w);
        li.append(el("div", { class: "ans-cbody" }, step, ask, line, slot));
        c = { it, node: el("div", { class: "ans-under" }, el("ul", { class: "ans-card" }, li)), li, line, slot, step, ask, newest: false, box: null, seq: ++made, sent: false };
        cards.set(key, c);
      }
      c.newest = top;
      if (top && it.kind === "step") wantStep(it);
      if (top && !c.box && it.listed && it.kind !== "step") { c.box = make(it, "sala-chat-card"); c.slot.append(c.box.frame); }   // no frame is made for an item off the list
      if (!here.has(uuid)) here.set(uuid, []);
      here.get(uuid).push(c);
    }
    for (const [key, c] of cards) if (!used.has(key)) removeCard(key, c);
    for (const c of cards.values()) paintCard(c);
    // cards under one reply keep the order they came in: a card that is already there never changes places
    return new Map([...here].map(([uuid, list]) => [uuid, list.sort((a, b) => a.seq - b.seq).map((c) => c.node)]));
  }

  /* ---------- the keyboard ---------- */
  const composing = () => {
    const a = document.activeElement;
    return !!(a && a.closest("#composer") && (a.isContentEditable || a.matches("textarea, input")));
  };
  // the visible height is short: sala's own mark (a layout viewport the keyboard leaves at full height), or, on a touch screen, a viewport well under the
  // tallest seen at this width (a keyboard that resizes both viewports)
  function short() {
    const vv = window.visualViewport;
    if (!vv || vv.scale > 1.01) return false;
    return document.documentElement.classList.contains("kbd-up") || (ui.coarse.matches && (ui.tall.get(Math.round(vv.width)) || 0) - vv.height > KBD_MIN);
  }
  function measure() {
    const vv = window.visualViewport;
    if (vv && vv.scale <= 1.01) { const w = Math.round(vv.width); ui.tall.set(w, Math.max(ui.tall.get(w) || 0, vv.height)); }
    layoutSoon();
  }
  function layoutSoon() {
    if (ui && !ui.raf) ui.raf = requestAnimationFrame(layout);
  }
  function layout() {
    ui.raf = 0;
    const it = openId === null ? null : items.get(openId), row = it && it.row, seen = !!(row && row.li.getClientRects().length);
    if (!seen && row && row.box) row.box.typing = false;   // nothing hidden is typed in, whatever the frame said last
    const typing = !!(row && row.box && row.box.reported && row.box.typing);
    const on = !!(seen && !row.li.classList.contains("ans-plain") && ((typing && ui.coarse.matches) || (composing() && short())));
    const box = $("#chat-strip-wait"), was = document.body.classList.contains("ans-kbd"), had = box.style.getPropertyValue("--ans-max");
    const h = pane().clientHeight || window.innerHeight, max = on ? Math.max(Math.min(h, 120), h - THREAD) + "px" : "";
    if (on === was && max === had) return;
    const pinned = chatScroll.pinned && state.tab === "chat";
    if (on) box.style.setProperty("--ans-max", max); else box.style.removeProperty("--ans-max");
    document.body.classList.toggle("ans-kbd", on);
    if (pinned) scrollToBottom();
    if (on && !was) reveal(row.li);
  }
  function wire() {
    if (ui) return;
    ui = { coarse: matchMedia("(pointer: coarse)"), tall: new Map(), raf: 0 };
    window.addEventListener("message", onMessage);
    new MutationObserver(retheme).observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    matchMedia("(prefers-color-scheme: light)").addEventListener("change", retheme);
    // what moves the keyboard layout: the focus, the viewport, sala's keyboard mark, the pane's height, and the strip's list opening or closing
    document.addEventListener("focusin", layoutSoon);
    document.addEventListener("focusout", layoutSoon);
    window.addEventListener("resize", measure);
    if (window.visualViewport) window.visualViewport.addEventListener("resize", measure);
    new MutationObserver(layoutSoon).observe(document.documentElement, { attributes: true, attributeFilter: ["class"] });
    new MutationObserver(layoutSoon).observe($("#chat-strip-wait"), { attributes: true, attributeFilter: ["hidden"], subtree: true });
    new ResizeObserver(layoutSoon).observe(pane());
    pane().addEventListener("scroll", release, { passive: true });
    pane().addEventListener("pointerdown", (e) => { pressed = e.target.closest(".ans-under a, .ans-under button, .ans-under input"); }, { passive: true });
    // the page hears a press or a mouse only outside the frame that was tapped: the finger or pointer has gone elsewhere
    window.addEventListener("pointerdown", () => { tapped = null; }, { capture: true, passive: true });
    window.addEventListener("pointerover", (e) => { if (e.pointerType === "mouse" && e.target !== tapped) tapped = null; }, { passive: true });
    for (const end of ["pointerup", "pointercancel"]) window.addEventListener(end, () => { pressed = null; }, { passive: true });
    measure();
  }

  // the strip's open step row asks for its words (v3-strip.js)
  const show = (id) => { const it = items.get(id); if (it) wantStep(it); };
  return { strip, thread, covers, show, reopen, words, askLines, stepParts, askParts, tapOptions, tapBody, readOf, attach, timing, address, itemPage, markers, hideMarks, read, itemIdLabel, legacyId };
})();
