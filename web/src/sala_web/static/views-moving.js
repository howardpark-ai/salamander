"use strict";
/* The views whose data this server does not hold yet (SALA_VIEWS_MOVING). The page loads this file only while one is set, and
   names them in <html data-moving>. Each such view shows one sentence where its content was (views-moving.css hides the
   content); a usage or spend card shows the last figure the server saved, with its date, when there is one. Nothing here asks
   for anything: the cards are built from the answers sessions.js already holds. `tl` and `laneLabel` come from scripts
   loaded later and are used at call time; the date, money and lane words of sessions.js come in as `kit`. */
window.SalaMoving = (() => {
  const words = new Set((document.documentElement.dataset.moving || "").split(" "));
  const has = (w) => words.has(w);
  function node(tag, cls, key, vars) {
    const n = document.createElement(tag);
    n.className = cls;
    if (key) { n.textContent = SalaI18n.t(key, vars); if (!vars) n.dataset.i18n = key; }
    return n;
  }
  const note = (cls = "", key = "moving.note") => node("p", "moving-note " + cls, key);

  const saved = (t) => typeof t === "number" && isFinite(t) && t > 0;
  function figures(kit, lane, rows, at) {
    const card = node("div", "q-card mv-card lane-" + lane), head = node("div", "q-head");
    const pill = node("span", "sp-pill lane-" + lane);
    pill.textContent = laneLabel(lane);
    head.append(pill);
    card.append(head);
    for (const [name, value] of rows) {
      const row = node("div", "mv-row"), n = node("span", ""), v = node("span", "mv-fig");
      n.textContent = name;
      v.textContent = value;
      row.append(n, v);
      card.append(row);
    }
    const d = new Date(at);
    card.append(node("div", "c-line c-foot mv-asof", "moving.asOf", { when: kit.when(d) }), note("", "moving.again"));
    return card;
  }
  function only() {
    const card = node("div", "mv-card mv-only");
    card.append(note());
    return card;
  }
  // a card of one lane with one line and no figure; `label`: the key card's own name, else the lane's
  function bare(lane, key, label) {
    const card = node("div", "q-card mv-card lane-" + lane), head = node("div", "q-head");
    const pill = node("span", "sp-pill lane-" + (label ? "bedrock" : lane));
    pill.textContent = label || laneLabel(lane);
    head.append(pill);
    card.append(head, note("", key));
    return card;
  }
  function usageCards(kit, quota) {
    return (quota || []).filter((q) => saved(q.fetchedAt) && (q.limits || []).some((l) => typeof l.percent === "number"))
      .map((q) => figures(kit, laneNorm(q.lane), q.limits.filter((l) => typeof l.percent === "number")
        .map((l) => [kit.limitLabel(l.label), tl("ov.q.used", { pct: Math.round(l.percent) })]), q.fetchedAt));
  }
  // each lane's card: its last saved month with that count's time, else one line. An AWS lane's month of 0 was counted from no
  // session, so it is no figure
  function spendCards(kit, credit, spend) {
    const month = (lane, usd, at) => figures(kit, lane, [[tl("moving.month"), kit.usd(usd)]], at);
    const api = credit && saved(credit.fetchedAt) && typeof credit.monthUsd === "number"
      ? month("api", credit.monthUsd, credit.fetchedAt) : bare("api", "ov.noReading");
    return [api, ...kit.spendLanes.map((lane) => {
      const got = ((spend && spend.lanes) || []).find((l) => laneNorm(l.lane) === lane);
      return got && got.monthUsd > 0 && saved(spend.fetchedAt) ? month(lane, got.monthUsd, spend.fetchedAt) : bare(lane, "ov.notMeasured");
    })];
  }
  // "no saved figure" is said only once the answer is in, or has failed: before that nothing is drawn
  const quotaIn = (sp) => !!(sp.quota || sp.qerr), spendIn = (sp) => !!(sp.credit && sp.spend);
  const orOnly = (cards, answered) => (cards.length || !answered ? cards : [only()]);

  // usage.js render: the Usage tab shows its last saved count under the sentence and that count's time; with none, the sentence alone
  function usage(d, when, answered) {
    const box = has("usage") && document.getElementById("ov-usage");
    // nothing before the first answer; a week still being read leaves the count's lines as they are
    if (!box || (!d && (!answered || box.hasAttribute("data-saved")))) return;
    const line = /** @type {HTMLElement} */ (box.querySelector(".mv-asof")), at = d && d.generated;
    box.toggleAttribute("data-saved", !!at);
    line.hidden = !at;
    const said = /** @type {HTMLElement} */ (box.querySelector(".mv-usage")), key = at ? "moving.again" : "moving.note";   // with a figure, or with none
    said.hidden = false;
    said.dataset.i18n = key;
    said.textContent = SalaI18n.t(key);
    if (!at) return;
    line.textContent = SalaI18n.t("moving.asOf", { when });
  }
  // sessions.js drawCards: the cards of a moving view are replaced before they are drawn
  function cards(sp, kit) {
    const answered = (!has("quota") || quotaIn(sp)) && (!has("spend") || spendIn(sp));
    if (has("quota")) sp.qcards = orOnly(usageCards(kit, sp.quota), answered);
    if (has("spend")) {
      sp.ccard = null;
      // the key card keeps its place: a dormant one as ever, else no reading (its figures are kept nowhere)
      if (sp.bcard && sp.bedrock.state !== "dormant") sp.bcard = bare(kit.keyLane, "ov.noReading", sp.bedrock.label);
      sp.scards = spendIn(sp) ? spendCards(kit, sp.credit, sp.spend) : [];
    }
  }
  // a lane's page draws the same cards; null: this lane's usage is not moving, sessions.js draws it
  function laneUsage(id, sp, kit) {
    const of = (list, answered) => orOnly(list.filter((c) => c.classList.contains("lane-" + id)), answered);
    if (has("spend") && (id === "api" || kit.spendLanes.includes(id))) return spendIn(sp) ? of(spendCards(kit, sp.credit, sp.spend), true) : [];
    if (has("quota") && kit.quotaLanes.includes(id)) return of(usageCards(kit, sp.quota), quotaIn(sp));
    return null;
  }

  // the page's fixed places: the sentence is added once, and views-moving.css shows it in place of what is there
  const place = (word, sel, cls, after) => {
    const box = has(word) && document.querySelector(sel);
    if (box) { if (after) box.querySelector(after).after(note(cls)); else box.append(note(cls)); }
  };
  place("harness", "#hx-page", "mv-harness");
  place("schedules", "#jobs-pane", "mv-schedules");
  place("jobs", "#jb-main", "mv-jobs", ".jb-head");
  place("lanes", "#ld", "mv-lanes");
  if (has("usage")) {   // at the head of the tab: the sentence, then the saved count's time when there is one
    document.getElementById("ov-usage")?.prepend(Object.assign(note("mv-usage"), { hidden: true }), Object.assign(node("p", "c-line mv-asof"), { hidden: true }));
  }
  place("graphs", "#ov-machines", "mv-graphs", "#mc-none");
  if (has("quota") || has("spend")) {   // a phone folds the cards into a strip of chips: the sentence must be seen without a press
    document.getElementById("quota")?.classList.add("q-open");
    document.getElementById("q-strip")?.setAttribute("aria-expanded", "true");
  }
  return { has, note, usage, cards, laneUsage };
})();
