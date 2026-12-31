"""The Overview's cards where the figures have no source here, in a headless Chromium (skipped when none is installed):
the limits a peer gave (SALA_USAGE_LIMITS_PEERS), and the API, AWS and Bedrock key cards while `spend` is moving. A
phone's width in Korean, a desktop's in English. All names and figures are invented."""

from __future__ import annotations

import json
import re
import time
from datetime import UTC, datetime

import pytest

from helpers_board_items_ui import wait_for
from helpers_v3_shell import visits  # noqa: F401  (the autouse fixture that keeps visits off this box)
from sala_web import credit as CR
from sala_web import peers as PR
from sala_web import quota as Q
from sala_web import spend as SPD
from sala_web import usagelimits as UL
from test_views_moving import EN, KO, READ_AT, SIZES, faults, put, shot, shown, text_of, watch

CARDS = "#q-cards .q-card"


def card(lane: str) -> str:
    return f"#q-cards .q-card.lane-{lane}"


def peer_says(monkeypatch, tmp_path, answer: dict) -> None:
    """This server asks one made-up peer for the limits, and reads no sign-in."""
    peers = tmp_path / "peers.json"
    put(peers, {"peers": [{"name": "vm-a", "url": "https://127.0.0.1:1", "key_file": "/none", "cert_file": "/none"}]})
    monkeypatch.setenv("SALA_PEERS_FILE", str(peers))
    monkeypatch.setenv(UL.PEERS_ENV, "vm-a")
    monkeypatch.setattr(PR, "ask", lambda *a, **k: (200, answer))

    def no(*a, **k):
        raise AssertionError("a sign-in was read")

    monkeypatch.setattr(Q, "read_sign_in", no)
    monkeypatch.setattr(Q, "read_plan", no)


def open_cards(browser, served, size: str, words: tuple) -> dict:
    watch(browser, served, size, words, "/#overview")
    width, _, lang = SIZES[size]
    browser.send(
        "Emulation.setDeviceMetricsOverride",
        {"width": width, "height": 1500, "deviceScaleFactor": 1, "mobile": width < 700},
    )
    if size == "phone":  # the cards are folded into the strip, unless a moving view has opened them
        assert wait_for(browser, shown("#q-strip"), 30)
        browser.evaluate(
            "document.getElementById('quota').classList.contains('q-open') "
            "|| document.getElementById('q-strip').click(); ''"
        )
    return KO if lang == "ko" else EN


@pytest.mark.usefixtures("advanced")
@pytest.mark.parametrize("size", SIZES)
def test_the_cards_show_what_a_peer_read(served, browser, monkeypatch, tmp_path, size):
    now = int(time.time())
    answer = {
        "lanes": [
            {
                "lane": "subscription-1",
                "readAt": now - 7200,
                "limits": [
                    {"kind": "five_hour", "percent": 73, "resetsAt": now - 60},
                    {"kind": "seven_day", "percent": 87, "resetsAt": now + 200_000},
                ],
            }
        ]
    }
    peer_says(monkeypatch, tmp_path, answer)
    served["settings"].sala_state_dir.mkdir(parents=True, exist_ok=True)
    (served["settings"].sala_state_dir / "lane-state.tsv").write_text(
        "subscription-2\tdormant\tno seat\t2026-01-05T00:00:00Z\t1\tsomeone\n"
    )
    words = open_cards(browser, served, size, ("spend",))  # as on such a server: `quota` out, `spend` still in
    assert wait_for(browser, f"({text_of(card('subscription-1'))}).includes('87')", 30), browser.evaluate(
        text_of(CARDS)
    )
    read = browser.evaluate(text_of(card("subscription-1")))
    assert (
        words["ov.q.limitSession"] not in read and "73" not in read and words["ov.q.stale"] not in read
    )  # its window passed
    # a figure older than an hour: the card's last line says when it was read, and its tooltip the exact time
    foot = card("subscription-1") + " .c-updated"
    hours = browser.evaluate("SalaI18n.t('time.hour', { n: 2 })")
    assert browser.evaluate(text_of(foot)) == words["age.asOf"].replace("{when}", hours)
    assert browser.evaluate(f"!!document.querySelector('{foot}').title")
    empty = browser.evaluate(text_of(card("subscription-3")))
    assert words["ov.noReading"] in empty and "%" not in empty
    assert (
        browser.evaluate(
            f"document.querySelectorAll('{card('subscription-3')} .q-row, {card('subscription-3')} .c-updated').length"
        )
        == 0
    )
    assert browser.evaluate(f"document.querySelectorAll('{card('subscription-2')}.q-dormant').length") == 1
    assert faults(browser, served["url"]) == []
    shot(browser, f"limits-peer-{size}")


@pytest.fixture
def brought(request, tmp_path):
    """What the old server left, written before the app (`served`) reads it: an API month, one AWS lane's month and
    another's count of no session; or nothing."""
    if not request.param:
        return False
    state = tmp_path / "state"
    put(state / "api-spend.json", {"todayUsd": 1.5, "monthUsd": 20.25, "fetchedAt": READ_AT})
    lane = {"configured": True, "models": [], "unpriced": [], "unmatched": [], "sessions": []}
    put(
        state / "spend-aws.json",
        {
            "month": "2026-01",
            "since": "2025-12-31T15:00:00Z",
            "fetchedAt": READ_AT,
            "lanes": [
                {**lane, "lane": "bedrock", "monthUsd": 3.5, "calls": 1},
                {**lane, "lane": "aws-platform", "monthUsd": 0, "calls": 0},
            ],
        },
    )
    return True


# `brought` first: written before the app is made, whose caches read the files once
@pytest.mark.usefixtures("brought", "advanced")
@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("brought", [True, False], indirect=True)
def test_each_spend_card_speaks_for_itself(brought, served, browser, monkeypatch, tmp_path, size):
    def no(*a, **k):
        raise AssertionError("something was counted")

    monkeypatch.setattr(CR, "compute", no)
    monkeypatch.setattr(SPD, "compute", no)
    monkeypatch.setenv("SALA_TZ", "Asia/Seoul")
    monkeypatch.setenv("SALA_BEDROCK_SM_CARD", "on")
    monkeypatch.setenv("SALA_BEDROCK_SM_LABEL", "demo key")
    peer_says(monkeypatch, tmp_path, {"lanes": []})
    words = open_cards(browser, served, size, ("spend",))
    assert wait_for(browser, f"({text_of(card('subscription-1'))}).includes({json.dumps(words['ov.noReading'])})", 30)
    assert wait_for(browser, shown(card("bedrock-key") + ".mv-card"), 30), browser.evaluate(text_of(CARDS))
    assert wait_for(browser, shown(card("api") + ".mv-card"), 30)
    text = {lane: browser.evaluate(text_of(card(lane))) for lane in ("api", "aws-platform", "bedrock", "bedrock-key")}
    assert "demo key" in text["bedrock-key"] and words["ov.noReading"] in text["bedrock-key"]
    assert words["ov.notMeasured"] in text["aws-platform"] and "$" not in text["aws-platform"]
    if brought:
        day = datetime.fromtimestamp(READ_AT / 1000, UTC)
        assert "$20.25" in text["api"] and "$3.50" in text["bedrock"], text
        assert str(day.day) in text["api"] and words["moving.asOf"].split("{when}")[0] in text["api"]
    else:
        assert words["ov.noReading"] in text["api"] and words["ov.notMeasured"] in text["bedrock"], text
    drawn = browser.evaluate(text_of(CARDS))
    assert not re.search(r"\$0(\.00)?(?!\d)|\b0%", drawn), drawn
    assert words["moving.note"] not in browser.evaluate(
        text_of("#q-cards .mv-card.lane-api, #q-cards .mv-card.lane-bedrock")
    )
    assert faults(browser, served["url"]) == []
    shot(browser, f"spend-{'saved' if brought else 'none'}-{size}")


@pytest.mark.usefixtures("advanced")
@pytest.mark.parametrize("lang", ["ko", "en"])
def test_the_phones_chip_says_how_old_an_hour_old_figure_is(served, browser, monkeypatch, tmp_path, lang):
    now = int(time.time())

    def entry(lane, age, *kinds):
        return {
            "lane": lane,
            "readAt": now - age,
            "limits": [{"kind": kind, "percent": 100, "resetsAt": now + 200_000} for kind in kinds],
        }

    peer_says(
        monkeypatch,
        tmp_path,
        {
            "lanes": [  # the longest a chip gets: both figures old, each with its own age
                entry("subscription-1", 4 * 3600, "five_hour"),
                entry("subscription-1", 6 * 86400, "seven_day"),
                entry("subscription-3", 60, "seven_day"),
            ]
        },
    )
    monkeypatch.setitem(SIZES, "phone", (390, 844, lang))
    open_cards(browser, served, "phone", ("spend",))
    assert wait_for(browser, f"({text_of('#q-chips .q-chip')}).includes('100%')", 30)
    chips = browser.evaluate("[...document.querySelectorAll('#q-chips .q-chip')].map((c) => c.textContent)")
    days = browser.evaluate("SalaI18n.t('time.day', { n: 6 })")
    assert f"subscription-1 100% ({days})" in chips, chips  # two ages do not fit: the week alone
    assert "subscription-3 100%" in chips, chips
    wide = browser.evaluate(
        "Math.max(...[...document.querySelectorAll('#q-chips .q-chip')].map((c) => c.getBoundingClientRect().width))"
    )
    assert wide <= browser.evaluate("document.getElementById('q-chips').clientWidth"), wide
    assert faults(browser, served["url"]) == []
    shot(browser, f"chips-old-{lang}")


@pytest.mark.usefixtures("advanced")
def test_the_phones_chip_keeps_a_fresh_figure_beside_an_old_one(served, browser, monkeypatch, tmp_path):
    now = int(time.time())
    peer_says(
        monkeypatch,
        tmp_path,
        {
            "lanes": [
                {
                    "lane": "subscription-1",
                    "readAt": now - age,
                    "limits": [{"kind": kind, "percent": pct, "resetsAt": now + 9000}],
                }
                for kind, pct, age in (("five_hour", 5, 4 * 3600), ("seven_day", 87, 60))
            ]
        },
    )
    open_cards(browser, served, "phone", ("spend",))
    assert wait_for(browser, f"({text_of('#q-chips .q-chip')}).includes('87%')", 30)
    hours = browser.evaluate("SalaI18n.t('time.hour', { n: 4 })")
    assert f"subscription-1 5% ({hours}) · 87%" in browser.evaluate(text_of("#q-chips .q-chip"))


@pytest.fixture
def model_week(tmp_path):
    """A saved answer of the sign-in days with a model's week, a day old, written before the app reads it."""
    state = tmp_path / "state"
    state.mkdir(parents=True, exist_ok=True)
    put(
        state / "quota-subscription-1.json",
        {
            "lane": "subscription-1",
            "fetchedAt": int((time.time() - 86400) * 1000),
            "limits": [
                {
                    "label": "Model A this week",
                    "percent": 4,
                    "severity": "normal",
                    "resetsAt": datetime.fromtimestamp(time.time() + 200_000, UTC).isoformat(),
                }
            ],
        },
    )


@pytest.mark.usefixtures("model_week", "advanced")
@pytest.mark.parametrize(
    ("given", "chip"),
    [
        ((("seven_day", 90, 86400, 200_000),), "subscription-1 90% ({day})"),
        ((("five_hour", 5, 60, 9000), ("seven_day", 90, 86400, 200_000)), "subscription-1 5% · 90% ({day})"),
        ((("seven_day", 90, 86400, -60),), "subscription-1"),
    ],
    ids=["aged-week", "fresh-five", "passed-week"],
)
def test_the_phones_chip_never_shows_a_models_week(served, browser, monkeypatch, tmp_path, given, chip):
    now = int(time.time())
    lanes = [
        {
            "lane": "subscription-1",
            "readAt": now - age,
            "limits": [{"kind": kind, "percent": pct, "resetsAt": now + resets}],
        }
        for kind, pct, age, resets in given
    ]
    peer_says(monkeypatch, tmp_path, {"lanes": lanes})
    words = open_cards(browser, served, "phone", ("spend",))
    model = words["ov.q.limitScoped"].replace("{model}", "Model A")
    week = words["ov.q.limitWeek"]
    drawn = text_of(card("subscription-1"))
    assert wait_for(browser, f"({drawn}).includes({json.dumps(model)}) && ({drawn}).includes({json.dumps(week)})", 30)
    day = browser.evaluate("SalaI18n.t('time.day', { n: 1 })")
    first = f"({text_of('#q-chips .q-chip')}).split('|')[0]"
    assert wait_for(browser, f"{first} === {json.dumps(chip.format(day=day))}", 10), (
        browser.evaluate(text_of("#q-chips .q-chip"))
    )
