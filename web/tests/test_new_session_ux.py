"""What is left of the New session form's refinements after the old page's form went: the project API passes a page's scope and agents
on (server side, no browser), and the composer's bullet takes the text colour in both themes (the composer is the same on v3)."""

from __future__ import annotations

from helpers_board_items_ui import wait_for
from helpers_new_session import env, sala  # noqa: F401  (fixtures)
from fake_stackshot import agent, row

QUARRY_AGENTS = {"lamp-main": agent(), "lamp-builder": agent(False, "engineer", "builds"), "lamp-hosting": agent(False, "hosting", "runs the hosting")}


def add_quarry(sala) -> None:
    """The page as stackshot lists it: projects/quarry, in the example scope, three agents, the keeper an agent of ANOTHER project."""
    sala.ss.rows.append(row("projects/quarry", "quarry", "example", agents=QUARRY_AGENTS, keeper="alex-builder"))
    sala.sync_agents()


# ── the name ─────────────────────────────────────────────────────────────────
def test_a_page_with_agents_under_infra_reaches_the_form_with_its_scope_and_agents(env):
    """The shape of projects/quarry (the lead was that its agents did not reach the form; they do): the project
    API passes scope, main and every agent on, the keeper beside them."""
    add_quarry(env["sala"])
    d = env["client"].get("/api/spawn/projects", params={"scope": "example"}).json()
    g = next(p for p in d["projects"] if p["key"] == "projects/quarry")
    assert g["scope"] == "example" and g["main"] == "lamp-main" and g["keeper"] == "alex-builder", g
    assert sorted(g["agents"]) == ["lamp-builder", "lamp-hosting", "lamp-main"], g
    assert not [p for p in env["client"].get("/api/spawn/projects", params={"scope": "gamma"}).json()["projects"] if p["key"] == "projects/quarry"]


# ── the composer ─────────────────────────────────────────────────────────────
def test_the_composer_bullet_is_the_colour_of_the_text_in_both_themes(served, browser):
    from test_composer_editable import open_composer, typed
    open_composer(browser, served)
    typed(browser, "- item")
    assert wait_for(browser, "input.querySelectorAll('.cm-li-mark').length === 1", 5.0)
    probe = """(() => { const m = input.querySelector('.cm-li-mark'), l = input.querySelector('.cm-line');
      return { text: getComputedStyle(l).color, mark: getComputedStyle(m).color, disc: getComputedStyle(m, '::before').backgroundColor }; })()"""
    seen = {}
    for theme in ("dark", "light"):
        browser.send("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": theme}]})
        got = seen[theme] = browser.evaluate(probe)
        assert got["disc"] == got["text"] and got["mark"] == got["text"], (theme, got)               # the disc is drawn by the ::before's background: the text colour
    assert seen["dark"]["text"] != seen["light"]["text"]                                             # the theme did change the colour

