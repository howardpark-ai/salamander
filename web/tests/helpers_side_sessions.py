"""Helpers that other web test files import, moved here from the test file that first defined them."""

import json

from helpers_board_items_ui import wait_for
from helpers_new_session import open_page

# ── the page ─────────────────────────────────────────────────────────────────
FORM = """(() => {
  const q = (s) => document.querySelector(s), v = (s) => q(s).value, vis = (s) => getComputedStyle(q(s)).display !== "none";
  const sw = q("#np-switch").getBoundingClientRect(), pane = q("#new-pane").getBoundingClientRect();
  return { sideMode: document.body.classList.contains("side-mode"), newOpen: document.body.classList.contains("new-open"),
    sdVisible: vis("#sd-form"), nsVisible: vis("#ns-form"), title: q("#title .name").textContent, hash: SalaAddress.here(),
    item: v("#sd-item"), project: v("#sd-project"), agents: v("#sd-agents"),
    fork: v("#sd-fork"), name: v("#sd-name"), nameErr: q("#sd-name-err").textContent, note: q("#sd-note").textContent,
    need: q("#sd-need").textContent, extraVisible: !q("#sd-item-extra").hidden, submitDisabled: q("#sd-submit").disabled,
    submitText: q("#sd-submit").textContent,
    itemSummary: q("#sd-item-pick .ns-sum").textContent, forkSummary: q("#sd-fork-pick .ns-sum").textContent,
    state: (q("#sd-status .ns-state") || {}).textContent || "", status: q("#sd-status").innerText,
    link: q("#sd-status a.ns-link") ? q("#sd-status a.ns-link").getAttribute("href") : null,
    projects: [...document.querySelectorAll("#sd-projects option")].map((o) => o.value),
    switchTop: sw.top - pane.top, switchBox: sw.toJSON(), switchFirst: q("#new-pane").firstElementChild.id,
    chips: [...document.querySelectorAll("#np-switch .ns-chip")].map((a) => ({ id: a.id, text: a.textContent, current: a.getAttribute("aria-current"), w: a.getBoundingClientRect().width })),
    docScroll: document.documentElement.scrollWidth, vw: document.documentElement.clientWidth };
})()"""


def form(browser) -> dict:
    return browser.evaluate(FORM)


def open_hash(browser, served, hash_: str, width=1280, height=800) -> None:
    open_page(browser, served, width, height, drawer=False)   # v3 has no old sidebar to open first: the form is its own view
    browser.evaluate(f"location.hash = {json.dumps(hash_)}; ''")


def settle(browser, cond: str, timeout: float = 10.0) -> dict:
    assert wait_for(browser, cond, timeout), form(browser)
    return form(browser)
