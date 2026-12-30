/* The first paint of the chat session's address.

   The served markup is the page with no session: the header says "Select a session" and #chat is empty, until app.js has opened the session of the address. On the chat
   session's address that header is another view shown first. So on a load of that one address this script hides the header's name until the page has drawn the chat:
   visibility only, so nothing is drawn in its place and no box moves, and app.js's own loading line shows as soon as app.js writes it.
   The header's name is the display name the page is served with (data-chat-name, app.js), never the session's own, ahead of api/chat's answer.

   It also asks for the chat's thread here, at the top of the page (window.SalaFirstRead), so that the messages wait for nothing the app reads later: app.js's init
   hands the answer to chatlayer.js, which draws it while no session is selected yet. api/chat is asked beside it, for the bars under the thread.

   For the hiding it reads the page (a MutationObserver) and writes one attribute on <html> and one <style> of its own. index.html names it only when a
   chat session is configured (app.py _page), and on every other address it does nothing. The address is read through address.js, loaded before it. It never holds the page back: it lets go as soon as the page draws anything
   else (not running, asleep, another view), on an uncaught error, and after a time limit. */
(function () {
  // <chat-boot-words> (the tests run what is between these two markers in node)
  // the session an address names, as app.js's hashName reads "#s=<name>"; null for any other address
  const bootSession = (hash) => {
    const m = /^#s=([^&]*)/.exec(hash);
    if (!m) return null;
    try { return decodeURIComponent(m[1]); } catch { return m[1]; }
  };
  // is this load on its way to the chat session's chat view? By its own address; or with no address at all, where app.js opens the last view again (`reopens`: a phone's width, the
  // installed app) and that view was the chat
  // On the page the chat view is its own address, "#chat"; "#s=<the session>" there is the plain session view, which has no chat to draw ahead of
  // `fallback`: the view a launch with none opens (address.js fallback(true): "#chat" with a chat session set, else "#overview")
  const chatBootWanted = (session, hash, reopens, last, v3, fallback) => {
    const view = hash || (reopens ? last : "") || fallback || "";
    return v3 ? view === "#chat" : bootSession(view) === session;
  };
  // keep hiding, given what the page shows now: yes while app.js has drawn nothing; after that only while the chat session is open under its bare name, ahead of
  // api/chat's answer (the sidebar's entry comes with the answer, and the header's label with it)
  const chatBootHolds = (session, page) => !page.drawn || (!page.elsewhere && !page.asleep && !page.answered && page.name === session);
  // </chat-boot-words>

  // after the document has been read, and from the start of the load: the longest the page is held when nothing above lets it go (a read that hangs or failed)
  const AFTER_READ_MS = 10000, AT_MOST_MS = 30000;
  const self = document.currentScript;
  const session = self && self.getAttribute("data-chat-session");
  // only ahead of the first paint (in the head, no body yet). A copy asked for again after a failed load (the script at the top of index.html) carries no session
  if (!session || document.body) return;
  // the two queries are app.js's phoneOrApp and the key its LAST_VIEW (a test holds the files together)
  const media = (q) => window.matchMedia(q).matches;
  let last = "";
  try { last = localStorage.getItem("salaweb.lastView3") || ""; } catch { /* storage unavailable */ }
  const v3 = ((document.documentElement || {}).dataset || {}).ui === "v3";
  if (v3) last = SalaAddress.reopened(last, session);   // as app.js reopens it
  if (!chatBootWanted(session, SalaAddress.here(), media("(max-width: 760px)") || media("(display-mode: standalone)"), last, v3, SalaAddress.fallback(true))) return;

  // the thread, asked for now (chatlayer.js's own read, and its time limit), and beside it the rows app.js reads in place of the session list: the chat session's,
  // and those of the sessions a message held by the page waits for (the key is app.js's HELD_KEY; a test holds the files together). Each answer is null when the
  // request itself failed, and its reader then asks again
  let held = [];
  try { held = Object.keys(JSON.parse(localStorage.getItem("salaweb.held") || "{}") || {}).slice(0, 20); } catch { /* nothing held that can be read */ }
  const ask = (url, ms = 30000) => fetch(url, { cache: "no-store", signal: AbortSignal.timeout(ms) }).catch(() => null);
  // `chat`: api/chat, for the bars under the thread. The thread's first drawing waits for it, so its time limit is short
  window.SalaFirstRead = { session, answer: ask("api/chat/thread?replies=1"), chat: ask("api/chat", 5000), rows: ask("api/chat/session?" + new URLSearchParams(held.map((n) => ["also", n]))) };

  const root = document.documentElement, style = document.createElement("style");
  style.textContent = 'html[data-chat-boot] #title .name { visibility: hidden; }';
  const find = (selector) => document.querySelector(selector);
  const watch = new MutationObserver(() => {
    const first = find("#chat > :first-child"), name = find("#title .name"), entry = find("#side-chat");
    if (!chatBootHolds(session, {
      // the page has put something in #chat (served empty), and not only a thread drawn ahead of any selection (body.chat-early): the header still says "Select a session" then
      drawn: !!first && !find("body.chat-early"),
      elsewhere: !!find("body.overview-open, body.new-open, body.search-open, body.harness-open, body.jobs-open, body.board-open"),
      asleep: !!find("#title .dot.sleeping"),
      answered: !!entry && !entry.hidden,
      name: name ? name.textContent : "",
    })) done();
  });
  function done() {
    watch.disconnect();
    root.removeAttribute("data-chat-boot");
    style.remove();
    removeEventListener("error", failed);
    removeEventListener("unhandledrejection", failed);
  }
  // an uncaught error or a refused promise may have stopped the page half-way: it is shown as it is. A file that failed to load is no such error (it carries no `error`)
  function failed(e) { if (e.type === "unhandledrejection" || e.error) done(); }
  addEventListener("error", failed);
  addEventListener("unhandledrejection", failed);
  setTimeout(done, AT_MOST_MS);
  addEventListener("DOMContentLoaded", () => setTimeout(done, AFTER_READ_MS), { once: true });
  root.setAttribute("data-chat-boot", "");
  self.after(style);
  watch.observe(root, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ["class", "hidden"] });
})();
