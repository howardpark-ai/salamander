"use strict";
/* The page's names. The server puts this script in the page (app.py _page; index.html, <!--v3-->).

   The first reply of each run of replies has a line above it with a small avatar and the sender's name; the
   owner's own messages have none. The message renderers (renderMessage in app.js, nodeOf in chatlayer.js) are not touched: the thread is drawn as
   ever and this script adds the line afterwards, to the messages of #chat, and again each time #chat gets or loses a message.

   A run: the replies (`.msg.assistant`) between two messages of anyone else. A message made only of tool calls and thinking (`.tools-only`) and
   one the page hides neither starts nor ends a run; an owner's bubble, one still on its way included, does end it. Each pass settles every
   message, adding the line where a run starts and taking it away where one does not (older messages loaded above the first one move the start of a
   run; the page drawing a message again brings it with no line), so the count is right whatever order things came in.

   The name: in daily mode the chat session's display name (api/config `chatName`, which the page already reads: fetch is wrapped as v3.js wraps
   it, so the line costs no request), and only in the chat session's own thread (body.chat-layer); in advanced mode the open session's name. The
   advanced mode is the attribute `data-advanced` on <html> (a later stage writes it; until then a test sets it).

   The avatar of a session, here and in v3-rail.js's pill (`SalaAvatar`): the picture api/config `avatars` names for it, else the first letter of
   the name; a picture that does not load leaves the letter. The chat session's is carried in the served page, and is there before api/config answers. */
(function () {
  const WHO = "v3-who";
  let chatName = "";
  let scheduled = 0;

  // the chat session's picture as the served page carries it (app.py _chat_face), so no face of it is drawn as a letter first
  const served = document.querySelector('meta[name="chat-face"]');
  let avatars = served ? { [served.dataset.session]: served.content } : {};
  const broken = new Set();   // addresses that did not load: not asked again
  function draw(box) {
    const row = typeof state !== "undefined" ? state.byName.get(box.dataset.session) : null;
    const named = pictureName(avatars, box.dataset.session, row);   // shared.js: a moved one's is under its old name
    const url = Object.hasOwn(avatars, named) ? avatars[named] : "";
    const img = box.firstElementChild;
    if (url && !broken.has(url)) {
      if (img && img.getAttribute("src") === url) return;   // the header is drawn again at every list read
      const next = document.createElement("img");
      next.alt = "";
      next.decoding = "sync";   // the served page's picture is in the same frame as its box, never an empty circle first
      next.addEventListener("error", () => { broken.add(url); draw(box); });
      next.src = url;
      box.replaceChildren(next);
    } else if (img || box.textContent !== box.dataset.letter) box.textContent = box.dataset.letter;
  }
  window.SalaAvatar = (box, session, letter) => {
    box.dataset.session = session;
    box.dataset.letter = letter;
    draw(box);
  };

  const advanced = () => document.documentElement.hasAttribute("data-advanced");
  // whose thread #chat shows: the open session, else the one whose thread is drawn ahead of any selection (chatlayer.js early). Selecting that
  // session changes nothing in #chat, so the lines must name it from the start
  const threadSession = () => String((typeof state !== "undefined" && state.selected)
    || (document.body.classList.contains("chat-layer") && (document.getElementById("chat") || {}).dataset?.thread) || "");
  function nameNow() {
    if (advanced()) return threadSession();
    return document.body.classList.contains("chat-layer") ? chatName : "";
  }

  function who(name, session) {
    const initial = Array.from(name)[0];
    const avatar = document.createElement("span");
    avatar.className = "v3-avatar";
    avatar.setAttribute("role", "img");
    SalaAvatar(avatar, session, initial);
    // the words in place, and the attributes that word them again on a language change
    for (const [k, v] of Object.entries(SalaI18n.attrs("v3.names.avatar", { name }, "aria-label"))) avatar.setAttribute(k, v);
    const label = document.createElement("span");
    label.className = "v3-name";
    label.textContent = name;
    const line = document.createElement("div");
    line.className = WHO;
    line.dataset.name = name;
    line.dataset.session = session;
    line.append(avatar, label);
    return line;
  }

  function settle(msg, name, session) {
    const have = msg.querySelector(":scope > ." + WHO);
    if (have && have.dataset.name === name && have.dataset.session === session) return;
    if (have) have.remove();
    if (name) msg.prepend(who(name, session));
  }

  // the cost of the passes, kept as one mark whose detail holds their number and their milliseconds together (tests/test_v3_names_ui.py reads it)
  const cost = { passes: 0, ms: 0 };
  function pass() {
    scheduled = 0;
    const chat = document.getElementById("chat");
    if (!chat) return;
    const began = performance.now();
    settleAll(chat);
    cost.passes++;
    cost.ms += performance.now() - began;
    performance.clearMarks("v3-names:pass");
    performance.mark("v3-names:pass", { detail: { passes: cost.passes, ms: cost.ms } });
  }
  function settleAll(chat) {
    const name = nameNow();
    const session = threadSession();
    let inRun = false;
    for (const m of chat.children) {
      if (!m.classList.contains("msg")) continue;
      if (m.hidden || m.classList.contains("tools-only") || m.classList.contains("kept")) continue;   // kept lines are never shown on this page
      const reply = m.classList.contains("assistant");
      settle(m, reply && !inRun ? name : "", session);
      inRun = reply;
    }
  }
  // one pass however many messages came in at once; a microtask, so the thread is never shown a frame without its lines (and a hidden tab, which draws no
  // frames, has them when it is shown)
  function soon() {
    if (scheduled) return;
    scheduled = 1;
    queueMicrotask(pass);
  }

  // what api/config said: the display name, or none, and the sessions' pictures
  function note(config) {
    // the address of the picture the page carries is drawn from the page: the same pixels, and no new image to wait for
    const next = Object.fromEntries(Object.entries((config && config.avatars) || {}).map(([n, at]) => [n, served && at === served.dataset.at ? served.content : at]));
    if (JSON.stringify(next) !== JSON.stringify(avatars)) {
      avatars = next;
      document.querySelectorAll("[data-letter]").forEach(draw);   // the lines and the pill already drawn
    }
    const v = config && typeof config.chatName === "string" ? config.chatName.replace(/\s+/g, " ").trim().slice(0, 40) : "";
    if (v === chatName) return;
    chatName = v;
    soon();
  }
  const configUrl = (input) => {
    try { return /(?:^|\/)api\/config$/.test(new URL(typeof input === "string" ? input : input.url, document.baseURI).pathname); } catch { return false; }
  };
  const real = window.fetch.bind(window);
  window.fetch = function (input, init) {
    const asked = real(input, init);
    if (configUrl(input)) {
      asked.then((r) => (r.ok ? r.clone().json() : null)).then((c) => { if (c) note(c); }).catch(() => { /* the caller sees its own answer */ });
    }
    return asked;
  };

  const chat = document.getElementById("chat");
  if (chat) {
    new MutationObserver(soon).observe(chat, { childList: true });
    // the page hides a message (an open question its card carries) with the attribute
    new MutationObserver(soon).observe(chat, { attributes: true, attributeFilter: ["hidden"], subtree: true });
  }
  new MutationObserver(soon).observe(document.documentElement, { attributes: true, attributeFilter: ["data-advanced"] });
  // the chat layer on or off for the open session (body.chat-layer) comes before its thread is drawn, which is a change of #chat: no observer of the body
  chatName = document.querySelector("script[data-chat-name]")?.getAttribute("data-chat-name") || "";   // until api/config answers, the name the page was served with
  soon();
})();
