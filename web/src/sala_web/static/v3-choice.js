"use strict";
/* The /v3 page's choice card. The server puts this script in the page at /v3 only (index.html, <!--v3-->); the old page never loads it.

   A session that waits on a choice of the CLI (a permission dialog, a question with options) is drawn by dialogcard.js as a card with a button for
   each option, at the end of the thread. On /v3 the same card is drawn at the top of the pane instead, under the bar and above the thread, so it is in
   view whatever the thread's scroll: this script makes the box (#v3-choice) and hands it to dialogcard.js (SalaQuestionCard.mount). The card is not
   copied or drawn again here: its polling (api/s/<pid>/dialog every 2 s while the session waits, slower while it does not, and none while the page is
   hidden), its buttons and its answer (one key with the words of the question, so a card gone stale answers nothing) are dialogcard.js's, unchanged.

     #v3-choice            the box, the first child of #chat-pane; not drawn while it holds no card
       .v3-choice-name     whose choice it is: the open session's name (the chat session's display name for the front agent)
       .q-card             the card of dialogcard.js

   Only the open session's choice is shown: dialogcard.js reads the pane of the open session and no other. A card for a session that is not open waits
   for the shared card work for every CLI, which is not in the page yet.

   Loaded after dialogcard.js and before app.js, which asks for the card (updateInflight). */
(function () {
  const pane = document.getElementById("chat-pane");
  if (!pane || !window.SalaQuestionCard || typeof SalaQuestionCard.mount !== "function") return;

  const box = document.createElement("div");
  box.id = "v3-choice";
  box.className = "v3-choice";
  box.hidden = true;
  const who = document.createElement("div");
  who.className = "v3-choice-name";
  box.append(who);
  pane.prepend(box);
  SalaQuestionCard.mount(() => box);

  // the open session's name: the front agent shows the chat session's display name, any other session its own
  function nameNow() {
    const cur = typeof state !== "undefined" && state.current ? state.current : null;
    if (!cur) return "";
    const d = typeof chatView !== "undefined" ? chatView.data : null;
    return cur.chat === true && d && typeof d.name === "string" && d.name ? d.name : (cur.name || "");
  }

  function paint() {
    const card = box.querySelector(":scope > .q-card");
    if (box.hidden === !!card) {
      // the box is in the pane's flow: when it goes, the thread would move up by its height. A reader who scrolled up keeps the place (the browser's own
      // anchoring may already have moved the scroll: only what it left is taken up).
      const keep = !card && pane.scrollTop > 0 && !(typeof chatScroll !== "undefined" && chatScroll.pinned);
      const h = box.offsetHeight, was = pane.scrollTop;
      box.hidden = !card;
      if (keep && h) pane.scrollTop = Math.max(0, pane.scrollTop - Math.max(0, h - (was - pane.scrollTop)));
    }
    if (!card) return;
    const name = nameNow();
    const vars = JSON.stringify({ name });
    if (who.getAttribute("data-i18n-vars") === vars && who.getAttribute("data-i18n") === "v3.choice.from") return;
    for (const [k, v] of Object.entries(SalaI18n.attrs("v3.choice.from", { name }))) who.setAttribute(k, v);
    who.textContent = SalaI18n.t("v3.choice.from", { name });
  }

  new MutationObserver(paint).observe(box, { childList: true });
  document.addEventListener("sala:question-card", paint);
  paint();
})();
