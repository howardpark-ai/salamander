"""The Bedrock key card's and the bedrock lane card's AWS counts, server side (bedrockcard.py, GET /api/bedrock-key and the bedrock entry of
GET /api/spend), against a fake CloudWatch.

Nothing here touches a network or a real credential: `bedrockcard._run` (the one place a process starts) is replaced by a fake aws command that
records what it was asked and answers like `aws cloudwatch get-metric-data`. The checks: the token math, the KST day and month boundaries, the
dollars at spend.py's own prices, the four states (off, not connected, connected, can't read), that an error never carries an ARN or a key, the
one call for the twelve series, the clean environment the command gets, and the 5 minute (a failure 60 second) cache window.
"""

from __future__ import annotations

import asyncio
import json
import subprocess
import threading
from datetime import datetime, timedelta, timezone

import pytest
from starlette.testclient import TestClient

from sala_web import bedrockcard as BK
from sala_web import spend as SPD
from sala_web import swr as SWR
from sala_web.app import create_app
from helpers_lane_dormant import world  # noqa: F401  (fixture: the app's settings)

KST = SPD.KST
ACCOUNT = "111122223333"
IDS = {"opus": "abc111", "sonnet": "def222", "haiku": "ghi333"}
ARNS = {f: f"arn:aws:bedrock:ap-northeast-2:{ACCOUNT}:application-inference-profile/{i}" for f, i in IDS.items()}
KEY_ID = "AKIAEXAMPLEKEYID0000"
SECRET_NOTE = "example-secret-value"


def kst(*a):
    return datetime(*a, tzinfo=KST)


def hour(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class Clock:
    """swr.py's clock (monotonic and wall), moved by hand."""

    def __init__(self):
        self.t = 1000.0

    def monotonic(self):
        return self.t

    def time(self):
        return self.t


class Fake:
    """A fake aws command: `series` = {query id: [(hour datetime, value)]}; `fail` = (exit code, stderr) or an exception to raise."""

    def __init__(self):
        self.calls, self.series, self.fail = [], {}, None
        self.by_model = {}   # {ModelId: {tag (i, o, r or w): [(hour datetime, value)]}}: answers a query by the id it asks for

    def __call__(self, argv, env, timeout):
        self.calls.append({"argv": argv, "env": env, "timeout": timeout})
        if isinstance(self.fail, BaseException):
            raise self.fail
        if self.fail:
            return self.fail[0], "", self.fail[1]
        out = []
        for q in json.loads(argv[argv.index("--metric-data-queries") + 1]):
            m = q["MetricStat"]["Metric"]
            pts = self.by_model.get(m["Dimensions"][0]["Value"], {}).get(q["Id"][0]) or self.series.get(q["Id"], [])
            out.append({"Id": q["Id"], "Label": q["Id"], "Timestamps": [hour(t) for t, _ in pts], "Values": [v for _, v in pts], "StatusCode": "Complete"})
        return 0, json.dumps({"MetricDataResults": out}), ""


@pytest.fixture
def fake(monkeypatch, tmp_path):
    f = Fake()
    monkeypatch.setattr(BK, "_run", f)
    monkeypatch.setattr(BK, "aws_cmd", lambda cfg: "/fake/aws")
    creds = tmp_path / "bedrock-credentials"
    creds.write_text(f"[example]\naws_access_key_id = {KEY_ID}\naws_secret_access_key = {SECRET_NOTE}\n")
    monkeypatch.setenv("SALA_BEDROCK_SM_CARD", "on")
    monkeypatch.setenv("SALA_BEDROCK_SM_CREDENTIALS_FILE", str(creds))
    monkeypatch.setenv("SALA_BEDROCK_SM_PROFILE", "example")
    monkeypatch.setenv("SALA_BEDROCK_SM_ACCOUNT", ACCOUNT)
    monkeypatch.setenv("SALA_BEDROCK_SM_PROFILES", ",".join(f"{fam}={i}" for fam, i in IDS.items()))
    f.creds = creds
    return f


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(SWR, "time", c)
    return c


def ask(card: BK.BedrockCard) -> dict:
    """One ask of the card, then the background read it started (if any) is waited for and the card asked again, as the page's next poll would."""
    async def go():
        first = card.get()
        while card._swr.running:
            await asyncio.sleep(0)
        return first, card.get()
    return asyncio.run(go())[1]


def card_at(tmp_path, when: datetime) -> tuple[BK.BedrockCard, list]:
    at = [when]
    return BK.BedrockCard(tmp_path, now=lambda: at[0].astimezone(timezone.utc)), at


# ── the numbers ──────────────────────────────────────────────────────────────
def test_connected_numbers_per_model_and_total_with_the_prices_of_spend(fake, clock, tmp_path):
    now = kst(2026, 12, 15, 10, 0)
    fake.series = {
        # opus: one hour yesterday (month only), two hours today
        "i0": [(kst(2026, 12, 14, 23), 1_000_000), (kst(2026, 12, 15, 0), 200_000), (kst(2026, 12, 15, 9), 300_000)],
        "o0": [(kst(2026, 12, 14, 23), 100_000), (kst(2026, 12, 15, 0), 20_000), (kst(2026, 12, 15, 9), 30_000)],
        # sonnet: today only
        "i1": [(kst(2026, 12, 15, 5), 4_000_000)], "o1": [(kst(2026, 12, 15, 5), 500_000)],
        # haiku: in the month, not today
        "i2": [(kst(2026, 12, 3, 12), 8_000_000)], "o2": [(kst(2026, 12, 3, 12), 1_000_000)],
    }
    card, _ = card_at(tmp_path, now)
    got = ask(card)
    assert got["state"] == "ok" and got["on"] is True
    assert got["today"] == "2026-12-15" and got["since"] == "2026-12-01"
    m = {x["name"]: x for x in got["models"]}
    assert (m["opus"]["today"]["in"], m["opus"]["today"]["out"]) == (500_000, 50_000)
    assert (m["opus"]["month"]["in"], m["opus"]["month"]["out"]) == (1_500_000, 150_000)
    assert (m["sonnet"]["today"]["in"], m["sonnet"]["today"]["out"]) == (4_000_000, 500_000)
    assert (m["haiku"]["today"]["in"], m["haiku"]["today"]["out"]) == (0, 0) and (m["haiku"]["month"]["in"], m["haiku"]["month"]["out"]) == (8_000_000, 1_000_000)
    # the dollars are spend.py's price of the tokens (these series have no cache counts), never a price of this module's
    want = lambda model, i, o: round(SPD.price(model, [i, 0, 0, 0, o]), 4)
    assert m["opus"]["today"]["usd"] == want("claude-opus-5-5", 500_000, 50_000)
    assert m["sonnet"]["month"]["usd"] == want("claude-sonnet-5-5", 4_000_000, 500_000)
    assert m["haiku"]["month"]["usd"] == want("claude-haiku-5-5", 8_000_000, 1_000_000)
    assert got["total"]["today"]["in"] == 4_500_000 and got["total"]["today"]["out"] == 550_000
    assert got["total"]["month"]["in"] == 13_500_000 and got["total"]["month"]["out"] == 1_650_000
    assert got["total"]["month"]["usd"] == round(sum(x["month"]["usd"] for x in got["models"]), 4)
    assert got["total"]["month"]["partial"] is False
    assert got["pricesAsOf"] == SPD.PRICES_AS_OF


def test_the_price_rows_are_the_ones_of_spend_not_a_copy():
    src = open(BK.__file__, encoding="utf-8").read()
    assert "PRICES = " not in src and "PRICES: " not in src and "(4, 5, 8" not in src   # spend's table is read through spend.price, never a table of rates here
    assert set(BK.FAMILY_MODEL.values()) <= set(SPD.PRICES)


def test_the_kst_day_starts_at_kst_midnight_and_the_month_at_the_first(fake):
    profiles = BK.parse_profiles("opus=abc111", ACCOUNT, "ap-northeast-2")
    series = {"i0": [(int(kst(2026, 12, 14, 23).timestamp()), 7.0), (int(kst(2026, 12, 15, 0).timestamp()), 11.0)], "o0": []}
    before = BK.figures({"i0": series["i0"][:1], "o0": []}, profiles, kst(2026, 12, 14, 23, 59))   # CloudWatch has no hour past "now" yet
    after = BK.figures(series, profiles, kst(2026, 12, 15, 0, 0))
    assert before["models"][0]["today"]["in"] == 7   # at 23:59 the day is the 14th and its 23:00 hour is in it
    assert after["models"][0]["today"]["in"] == 11   # at KST midnight the 14th is yesterday
    assert after["models"][0]["month"]["in"] == 18


def test_the_month_boundary_at_kst_midnight_of_the_first(fake):
    profiles = BK.parse_profiles("opus=abc111", ACCOUNT, "ap-northeast-2")
    last_of_nov = int(kst(2026, 11, 30, 23).timestamp())
    first_of_dec = int(kst(2026, 12, 1, 0).timestamp())
    series = {"i0": [(last_of_nov, 5.0), (first_of_dec, 3.0)], "o0": []}
    assert BK.figures(series, profiles, kst(2026, 12, 1, 0, 30))["models"][0]["month"]["in"] == 3   # November's last hour is not December's
    assert BK.figures({"i0": series["i0"][:1], "o0": []}, profiles, kst(2026, 11, 30, 23, 30))["models"][0]["month"]["in"] == 5
    # a read asks for the whole of last month and this one
    card, _ = card_at(fake.creds.parent, kst(2026, 12, 1, 0, 30))
    ask(card)
    argv = fake.calls[0]["argv"]
    assert argv[argv.index("--start-time") + 1] == "2026-10-31T15:00:00Z"   # a read reaches back to the first of LAST month (KST midnight): last month's total needs it


def test_a_profile_with_no_price_row_is_counted_and_marked_partial(fake, clock, monkeypatch, tmp_path):
    monkeypatch.setenv("SALA_BEDROCK_SM_PROFILES", "opus=abc111,def222")
    fake.series = {"i0": [(kst(2026, 12, 15, 1), 100)], "o0": [(kst(2026, 12, 15, 1), 10)], "i1": [(kst(2026, 12, 15, 1), 1000)], "o1": [(kst(2026, 12, 15, 1), 0)]}
    card, _ = card_at(tmp_path, kst(2026, 12, 15, 10))
    got = ask(card)
    assert got["models"][1]["today"]["usd"] is None and got["models"][1]["today"]["in"] == 1000
    assert got["total"]["today"]["partial"] is True and got["total"]["today"]["in"] == 1100
    assert got["total"]["today"]["usd"] == got["models"][0]["today"]["usd"]


# ── the states ───────────────────────────────────────────────────────────────
def test_off_means_no_card_and_no_call(fake, clock, monkeypatch, tmp_path):
    card, _ = card_at(tmp_path, kst(2026, 12, 15, 10))
    for value in ("", "off", "0", "no"):
        monkeypatch.setenv("SALA_BEDROCK_SM_CARD", value)
        assert ask(card) == {"on": False}
    monkeypatch.delenv("SALA_BEDROCK_SM_CARD")   # the default
    assert ask(card) == {"on": False}
    assert fake.calls == []


@pytest.mark.parametrize("name", ["SALA_BEDROCK_SM_CREDENTIALS_FILE", "SALA_BEDROCK_SM_PROFILE", "SALA_BEDROCK_SM_PROFILES"])
def test_an_empty_setting_means_not_connected_and_no_call(fake, clock, monkeypatch, tmp_path, name):
    monkeypatch.setenv(name, "")
    card, _ = card_at(tmp_path, kst(2026, 12, 15, 10))
    got = ask(card)
    assert got["state"] == "not_connected" and got["on"] is True
    assert got["settings"][{"SALA_BEDROCK_SM_CREDENTIALS_FILE": "credentials", "SALA_BEDROCK_SM_PROFILE": "profile", "SALA_BEDROCK_SM_PROFILES": "profiles"}[name]] is False
    assert "models" not in got and fake.calls == []


def test_a_bare_profile_id_without_the_account_is_not_read(fake, clock, monkeypatch, tmp_path):
    monkeypatch.setenv("SALA_BEDROCK_SM_ACCOUNT", "")
    card, _ = card_at(tmp_path, kst(2026, 12, 15, 10))
    assert ask(card)["state"] == "not_connected" and fake.calls == []
    monkeypatch.setenv("SALA_BEDROCK_SM_PROFILES", f"opus={ARNS['opus']}")   # a whole ARN needs no account
    assert ask(card)["state"] == "ok" and len(fake.calls) == 1


@pytest.mark.parametrize("code,err,reason", [
    (254, f"An error occurred (AccessDenied) when calling the GetMetricData operation: User: arn:aws:iam::{ACCOUNT}:user/x is not authorized to perform cloudwatch:GetMetricData on {ARNS['opus']}", "denied"),
    (254, f"An error occurred (InvalidClientTokenId): The security token included in the request is invalid. {KEY_ID}", "refused"),
    (255, f"The config profile (example) could not be found {ARNS['sonnet']}", "refused"),
    (1, f"boom {ARNS['haiku']} {KEY_ID} {SECRET_NOTE}", "failed"),
])
def test_cant_read_gives_a_reason_and_never_the_raw_error(fake, clock, tmp_path, code, err, reason):
    fake.fail = (code, err)
    card, _ = card_at(tmp_path, kst(2026, 12, 15, 10))
    got = ask(card)
    assert got["state"] == "cant_read" and got["reason"] == reason
    text = json.dumps(got)
    for secret in (ACCOUNT, KEY_ID, SECRET_NOTE, "arn:", *IDS.values(), str(fake.creds)):
        assert secret not in text


def test_a_timeout_and_a_missing_command_are_told_apart(fake, clock, tmp_path):
    card, _ = card_at(tmp_path, kst(2026, 12, 15, 10))
    fake.fail = subprocess.TimeoutExpired(["aws", ARNS["opus"]], 30)
    assert ask(card)["reason"] == "timeout"
    assert ARNS["opus"] not in json.dumps(ask(card))
    clock.t += 61
    fake.fail = FileNotFoundError("/fake/aws")
    assert ask(card)["reason"] == "nocli"


def test_a_missing_aws_command_is_nocli(fake, clock, monkeypatch, tmp_path):
    monkeypatch.setattr(BK, "aws_cmd", lambda cfg: None)
    card, _ = card_at(tmp_path, kst(2026, 12, 15, 10))
    assert ask(card)["reason"] == "nocli" and fake.calls == []


def test_an_unreadable_answer_is_a_failed_read_not_a_crash(fake, clock, monkeypatch, tmp_path):
    monkeypatch.setattr(BK, "_run", lambda argv, env, timeout: (0, "not json " + ARNS["opus"], ""))
    card, _ = card_at(tmp_path, kst(2026, 12, 15, 10))
    got = ask(card)
    assert got["state"] == "cant_read" and got["reason"] == "failed" and ARNS["opus"] not in json.dumps(got)


def test_the_first_ask_is_pending_until_the_read_lands(fake, clock, tmp_path):
    card, _ = card_at(tmp_path, kst(2026, 12, 15, 10))

    async def go():
        first = card.get()
        while card._swr.running:
            await asyncio.sleep(0)
        return first, card.get()
    first, second = asyncio.run(go())
    assert first["state"] == "pending" and second["state"] == "ok"


# ── the marker ───────────────────────────────────────────────────────────────
def test_the_threshold_is_a_setting_with_a_default_of_ten_million(fake, clock, monkeypatch, tmp_path):
    card, _ = card_at(tmp_path, kst(2026, 12, 15, 10))
    assert ask(card)["line"] == 10_000_000
    monkeypatch.setenv("SALA_BEDROCK_SM_DAILY_TOKENS", "2500000")
    assert ask(card)["line"] == 2_500_000
    for bad in ("many", "0", "-5"):
        monkeypatch.setenv("SALA_BEDROCK_SM_DAILY_TOKENS", bad)
        assert ask(card)["line"] == 10_000_000
    monkeypatch.setenv("SALA_BEDROCK_SM_LABEL", "Key B")
    assert ask(card)["label"] == "Key B"
    monkeypatch.delenv("SALA_BEDROCK_SM_LABEL")
    assert ask(card)["label"] == "Bedrock key"


# ── the one call, and what it is given ───────────────────────────────────────
def test_one_get_metric_data_call_asks_for_the_twelve_series(fake, clock, tmp_path):
    card, _ = card_at(tmp_path, kst(2026, 12, 15, 10))
    ask(card)
    assert len(fake.calls) == 1
    argv = fake.calls[0]["argv"]
    assert argv[:3] == ["/fake/aws", "cloudwatch", "get-metric-data"]
    assert argv[argv.index("--region") + 1] == "ap-northeast-2" and argv[argv.index("--profile") + 1] == "example"
    qs = json.loads(argv[argv.index("--metric-data-queries") + 1])
    assert [q["Id"] for q in qs] == [f"{t}{n}" for n in range(3) for t in "iorw"]
    assert {q["MetricStat"]["Metric"]["Namespace"] for q in qs} == {"AWS/Bedrock"}
    assert [q["MetricStat"]["Metric"]["MetricName"] for q in qs] == ["InputTokenCount", "OutputTokenCount", "CacheReadInputTokenCount", "CacheWriteInputTokenCount"] * 3
    assert [q["MetricStat"]["Metric"]["Dimensions"] for q in qs[::4]] == [[{"Name": "ModelId", "Value": IDS[f]}] for f in ("opus", "sonnet", "haiku")]
    assert {q["MetricStat"]["Period"] for q in qs} == {3600} and {q["MetricStat"]["Stat"] for q in qs} == {"Sum"}
    assert argv[argv.index("--end-time") + 1] == "2026-12-15T01:00:00Z"
    assert fake.calls[0]["timeout"] == BK.TIMEOUT


def test_the_command_gets_a_clean_environment_with_only_the_file_and_the_profile(fake, clock, monkeypatch, tmp_path):
    monkeypatch.setenv("AWS_PROFILE", "some-lane-profile")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "ambient-key")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "ambient-secret")
    card, _ = card_at(tmp_path, kst(2026, 12, 15, 10))
    ask(card)
    env = fake.calls[0]["env"]
    assert env["AWS_SHARED_CREDENTIALS_FILE"] == str(fake.creds)
    assert env["AWS_CONFIG_FILE"] == "/dev/null" and env["HOME"] == str(tmp_path)   # never ~/.aws
    assert not any(k.startswith("AWS_") and k in ("AWS_PROFILE", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN") for k in env)
    assert set(env) == {"PATH", "HOME", "AWS_SHARED_CREDENTIALS_FILE", "AWS_CONFIG_FILE", "AWS_EC2_METADATA_DISABLED", "AWS_PAGER", "AWS_DEFAULT_REGION"}
    assert "ambient" not in json.dumps(fake.calls)


def test_nothing_is_logged_and_the_credentials_file_is_never_opened(fake, clock, tmp_path, caplog, monkeypatch):
    opened = []
    real_open = open

    def watching(file, *a, **k):
        opened.append(str(file))
        return real_open(file, *a, **k)
    monkeypatch.setattr("builtins.open", watching)
    fake.fail = (254, f"AccessDenied {ARNS['opus']} {KEY_ID}")
    card, _ = card_at(tmp_path, kst(2026, 12, 15, 10))
    with caplog.at_level("DEBUG"):
        ask(card)
    assert str(fake.creds) not in opened
    assert KEY_ID not in caplog.text and ACCOUNT not in caplog.text and SECRET_NOTE not in caplog.text


# ── the cache window ─────────────────────────────────────────────────────────
def test_a_read_is_kept_for_five_minutes(fake, clock, tmp_path):
    card, _ = card_at(tmp_path, kst(2026, 12, 15, 10))
    ask(card)
    for _ in range(5):
        clock.t += 59   # 295 s in all: still the same read
        assert ask(card)["state"] == "ok"
    assert len(fake.calls) == 1
    clock.t += 10   # 305 s: due
    ask(card)
    assert len(fake.calls) == 2


def test_a_failure_is_kept_for_a_minute_and_the_overview_still_answers(fake, clock, tmp_path):
    fake.fail = (254, "AccessDenied")
    card, _ = card_at(tmp_path, kst(2026, 12, 15, 10))
    assert ask(card)["state"] == "cant_read"
    clock.t += 59
    assert ask(card)["state"] == "cant_read" and len(fake.calls) == 1
    clock.t += 2   # 61 s
    fake.fail = None
    got = ask(card)
    assert len(fake.calls) == 2 and got["state"] == "ok"   # the next read lands and the card is back


def test_a_failure_after_a_good_read_says_so_and_keeps_going(fake, clock, tmp_path):
    card, _ = card_at(tmp_path, kst(2026, 12, 15, 10))
    assert ask(card)["state"] == "ok"
    clock.t += 301
    fake.fail = (1, "oops")
    assert ask(card)["state"] == "cant_read"


def test_a_new_kst_day_reads_again_at_once_and_moves_today(fake, clock, tmp_path):
    fake.series = {"i0": [(kst(2026, 12, 15, 23), 50)], "o0": []}
    card, at = card_at(tmp_path, kst(2026, 12, 15, 23, 59))
    first = ask(card)
    assert first["models"][0]["today"]["in"] == 50
    at[0] = kst(2026, 12, 16, 0, 1)   # KST midnight, one minute into the new day, well inside the 5 minutes
    got = ask(card)
    assert len(fake.calls) == 2   # the new day made the series due
    assert got["today"] == "2026-12-16" and got["models"][0]["today"]["in"] == 0 and got["models"][0]["month"]["in"] == 50


def test_other_profiles_are_never_drawn_with_the_old_read(fake, clock, monkeypatch, tmp_path):
    card, _ = card_at(tmp_path, kst(2026, 12, 15, 10))
    ask(card)
    monkeypatch.setenv("SALA_BEDROCK_SM_PROFILES", "opus=zzz999")

    async def go():
        first = card.get()
        while card._swr.running:
            await asyncio.sleep(0)
        return first, card.get()
    first, second = asyncio.run(go())
    assert first["state"] == "pending" and second["state"] == "ok" and len(fake.calls) == 2


def full_arns(monkeypatch, region="ap-northeast-2"):
    """The profiles as full ARNs, so a change of the region setting alone leaves the ARNs as they were."""
    monkeypatch.setenv("SALA_BEDROCK_SM_PROFILES", ",".join(f"{f}={a}" for f, a in ARNS.items()))


def change_profile(monkeypatch, fake, tmp_path):
    monkeypatch.setenv("SALA_BEDROCK_SM_PROFILE", "other")


def change_credentials(monkeypatch, fake, tmp_path):
    other = tmp_path / "other-credentials"
    other.write_text("[example]\n")
    monkeypatch.setenv("SALA_BEDROCK_SM_CREDENTIALS_FILE", str(other))


def change_region(monkeypatch, fake, tmp_path):
    monkeypatch.setenv("SALA_BEDROCK_SM_REGION", "us-east-1")


CHANGES = [change_profile, change_credentials, change_region]


@pytest.mark.parametrize("change", CHANGES, ids=lambda f: f.__name__)
def test_other_settings_with_the_same_arns_are_never_drawn_with_the_old_read(fake, clock, monkeypatch, tmp_path, change):
    full_arns(monkeypatch)
    card, _ = card_at(tmp_path, kst(2026, 12, 15, 10))
    assert ask(card)["state"] == "ok"
    change(monkeypatch, fake, tmp_path)

    async def go():
        first = card.get()
        started = card._swr.running
        while card._swr.running:
            await asyncio.sleep(0)
        return first, started, card.get()
    first, started, second = asyncio.run(go())
    assert first["state"] == "pending" and started and second["state"] == "ok" and len(fake.calls) == 2


class Gated(Fake):
    """The first read waits until `release` is set (it runs in a worker thread), so a setting can change while it is in flight."""

    def __init__(self):
        super().__init__()
        self.release = threading.Event()

    def __call__(self, argv, env, timeout):
        if not self.calls:
            assert self.release.wait(10)
        return super().__call__(argv, env, timeout)


@pytest.mark.parametrize("change", CHANGES, ids=lambda f: f.__name__)
def test_a_setting_changed_during_a_read_reads_again_at_once_not_a_ttl_later(fake, clock, monkeypatch, tmp_path, change):
    gated = Gated()
    monkeypatch.setattr(BK, "_run", gated)
    full_arns(monkeypatch)
    card, _ = card_at(tmp_path, kst(2026, 12, 15, 10))

    async def go():
        card.get()   # starts the read under the old settings
        await asyncio.sleep(0)
        assert card._swr.running
        change(monkeypatch, fake, tmp_path)
        assert card.get()["state"] == "pending"   # asked under the new settings while the old read is in flight
        gated.release.set()
        while card._swr.running:
            await asyncio.sleep(0)
        mid = card.get()   # the old read has ended: it must not be drawn, and a new read starts now
        started = card._swr.running
        while card._swr.running:
            await asyncio.sleep(0)
        return mid, started, card.get()
    mid, started, last = asyncio.run(go())
    assert mid["state"] == "pending" and started and last["state"] == "ok" and len(gated.calls) == 2   # no clock move: no TTL passed


def test_card_off_reads_one_setting_only(fake, monkeypatch, tmp_path):
    seen, real = [], BK.sala_setting

    def counting(name, default=""):
        seen.append(name)
        return real(name, default)
    monkeypatch.setattr(BK, "sala_setting", counting)
    monkeypatch.setenv("SALA_BEDROCK_SM_CARD", "")
    card, _ = card_at(tmp_path, kst(2026, 12, 15, 10))
    assert card.get() == {"on": False}
    assert seen == ["SALA_BEDROCK_SM_CARD"] and fake.calls == []


def test_card_dormant_answers_its_head_alone_and_asks_nobody(fake, monkeypatch, tmp_path):
    monkeypatch.setenv("SALA_BEDROCK_SM_CARD", "dormant")
    card, _ = card_at(tmp_path, kst(2026, 12, 15, 10))
    assert card.get() == {"on": True, "label": "Bedrock key", "state": "dormant"}
    assert fake.calls == []


# ── the endpoint ─────────────────────────────────────────────────────────────
def test_the_endpoint_answers_off_without_a_call_and_on_with_the_card(world, fake, monkeypatch):   # noqa: F811
    monkeypatch.setenv("SALA_BEDROCK_SM_CARD", "")
    with TestClient(create_app(world["settings"])) as c:
        r = c.get("/api/bedrock-key")
        assert r.status_code == 200 and r.json() == {"on": False} and "no-store" in r.headers["cache-control"]
        assert fake.calls == []
        monkeypatch.setenv("SALA_BEDROCK_SM_CARD", "on")
        got = None
        for _ in range(200):
            got = c.get("/api/bedrock-key").json()
            if got.get("state") == "ok":
                break
            import time
            time.sleep(0.02)
        assert got["state"] == "ok" and len(fake.calls) == 1
        assert c.get("/api/bedrock-key").json()["state"] == "ok" and len(fake.calls) == 1   # the next poll is answered from memory


def test_the_modelid_dimension_is_the_bare_profile_id_for_an_arn_and_for_a_bare_id(fake, clock, tmp_path):
    """CloudWatch records an application inference profile under its bare id; an ARN as the dimension value reads 0."""
    cfg = BK.settings()
    for raw in (f"opus={ARNS['opus']}", f"opus={IDS['opus']}"):
        qs = BK.queries(BK.parse_profiles(raw, cfg["account"], cfg["region"]))
        assert [q["Id"] for q in qs] == ["i0", "o0", "r0", "w0"]
        for q in qs:
            assert q["MetricStat"]["Metric"]["Dimensions"] == [{"Name": "ModelId", "Value": IDS["opus"]}]


# ── AWS's own counts: cache included, the week and the months ────────────────
def at(t: datetime) -> int:
    return int(t.timestamp())


def test_cache_counts_are_priced_with_the_cache_rates_of_spend():
    profiles = BK.parse_profiles("opus=abc111,sonnet=def222", ACCOUNT, "ap-northeast-2")
    t = at(kst(2026, 12, 15, 5))
    series = {"i0": [(t, 1_000_000)], "o0": [(t, 100_000)], "r0": [(t, 30_000_000)], "w0": [(t, 2_000_000)],
              "i1": [(t, 10)], "o1": [(t, 10)], "r1": [], "w1": []}
    got = BK.figures(series, profiles, kst(2026, 12, 15, 10))
    opus = got["models"][0]["month"]
    assert (opus["in"], opus["out"], opus["cacheRead"], opus["cacheWrite"]) == (1_000_000, 100_000, 30_000_000, 2_000_000)
    # input, cache write (at the 5-minute rate: the one write counter does not say 1 hour), cache read, output: spend.py's own table
    assert opus["usd"] == round(SPD.price("claude-opus-5-5", [1_000_000, 2_000_000, 0, 30_000_000, 100_000]), 4)
    assert opus["usd"] == round((1_000_000 * 4 + 2_000_000 * 5 + 30_000_000 * 0.20 + 100_000 * 20) / 1e6, 4)
    assert got["total"]["month"]["cacheRead"] == 30_000_000 and got["total"]["month"]["partial"] is False


def test_a_model_with_no_price_is_unpriced_not_zero_and_the_total_is_partial():
    profiles = BK.parse_profiles("opus=abc111,zzz=def222", ACCOUNT, "ap-northeast-2")
    t = at(kst(2026, 12, 15, 5))
    got = BK.figures({"i0": [(t, 1000)], "i1": [(t, 5000)], "r1": [(t, 7)]}, profiles, kst(2026, 12, 15, 10))
    assert got["models"][1]["week"]["usd"] is None and got["models"][1]["week"]["in"] == 5000 and got["models"][1]["week"]["cacheRead"] == 7
    assert got["total"]["week"]["partial"] is True and got["total"]["week"]["usd"] == got["models"][0]["week"]["usd"]


def test_the_five_periods_on_hourly_sums_with_no_weekly_reset():
    """now is Wed Dec 16th 10:00 KST: this week from Mon Dec 14th 00:00 KST, last week Dec 7th to 13th, this month Dec 1st on, last month November."""
    profiles = BK.parse_profiles("opus=abc111", ACCOUNT, "ap-northeast-2")
    hours = [(kst(2026, 10, 31, 23), 1), (kst(2026, 11, 1, 0), 2), (kst(2026, 11, 30, 23), 4), (kst(2026, 12, 1, 0), 8),
             (kst(2026, 12, 6, 23), 16), (kst(2026, 12, 7, 0), 32), (kst(2026, 12, 13, 23), 64), (kst(2026, 12, 14, 0), 128),
             (kst(2026, 12, 16, 9), 256)]
    got = BK.figures({"i0": [(at(t), v) for t, v in hours]}, profiles, kst(2026, 12, 16, 10))
    row = lambda k: got["total"][k]["in"]
    assert row("lastMonth") == 2 + 4                     # Nov 1st 00:00 KST in, Oct 31st 23:00 out
    assert row("month") == 8 + 16 + 32 + 64 + 128 + 256
    assert row("lastWeek") == 32 + 64                    # Dec 7th 00:00 in, Dec 6th 23:00 out, Dec 14th 00:00 out
    assert row("week") == 128 + 256
    assert got["weekStartKnown"] is False
    assert [got[k] for k in ("lastMonthStart", "monthStart", "lastWeekStart", "weekStart")] == \
        [at(kst(2026, 11, 1)), at(kst(2026, 12, 1)), at(kst(2026, 12, 7)), at(kst(2026, 12, 14))]


def test_the_weeks_follow_the_weekly_reset_when_there_is_one():
    profiles = BK.parse_profiles("opus=abc111", ACCOUNT, "ap-northeast-2")
    reset = at(kst(2026, 12, 17, 14))   # the next reset: weeks run Thursday 14:00 KST to Thursday 14:00 KST
    hours = [(kst(2026, 12, 3, 13), 1), (kst(2026, 12, 3, 14), 2), (kst(2026, 12, 10, 13), 4), (kst(2026, 12, 10, 14), 8), (kst(2026, 12, 16, 9), 16)]
    got = BK.figures({"i0": [(at(t), v) for t, v in hours]}, profiles, kst(2026, 12, 16, 10), reset)
    assert got["total"]["week"]["in"] == 8 + 16 and got["total"]["lastWeek"]["in"] == 2 + 4
    assert got["weekStartKnown"] is True and got["weekStart"] == at(kst(2026, 12, 10, 14)) and got["lastWeekStart"] == at(kst(2026, 12, 3, 14))


def test_the_key_card_answers_the_periods_through_the_endpoint_reset(fake, clock, tmp_path):
    fake.series = {"r0": [(kst(2026, 12, 15, 5), 1_000_000)], "w1": [(kst(2026, 12, 8, 5), 2_000_000)]}
    card, _ = card_at(tmp_path, kst(2026, 12, 16, 10))
    async def go():
        card.get(None)
        while card._swr.running:
            await asyncio.sleep(0)
        return card.get(None)
    got = asyncio.run(go())
    assert got["models"][0]["week"]["cacheRead"] == 1_000_000 and got["models"][1]["lastWeek"]["cacheWrite"] == 2_000_000
    assert got["total"]["month"]["cacheRead"] == 1_000_000 and got["total"]["month"]["cacheWrite"] == 2_000_000


# ── the bedrock lane card's read: its own id set, the same credential ────────
LANE_IDS = ["global.anthropic.claude-opus-5-5", "global.anthropic.claude-sonnet-5-5", "global.anthropic.claude-haiku-5-5"]


@pytest.fixture
def lane(fake, clock, monkeypatch, tmp_path):
    monkeypatch.delenv("SALA_BEDROCK_SM_CARD")   # the lane card does not need the key card
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-such-config"))
    for name in ("OPUS", "SONNET", "HAIKU"):
        monkeypatch.delenv(f"SALA_LANE_BEDROCK_{name}_MODEL", raising=False)
    return BK.LaneCounts(tmp_path, now=lambda: kst(2026, 12, 16, 10).astimezone(timezone.utc))


def ask_lane(card: BK.LaneCounts, reset=None) -> dict:
    async def go():
        card.get(reset)
        while card.reader.running:
            await asyncio.sleep(0)
        return card.get(reset)
    return asyncio.run(go())


def dimensions(call) -> list[str]:
    qs = json.loads(call["argv"][call["argv"].index("--metric-data-queries") + 1])
    return [q["MetricStat"]["Metric"]["Dimensions"][0]["Value"] for q in qs[::4]]


def test_the_lane_reads_its_three_pinned_base_ids_and_the_key_card_its_profile_ids(fake, lane, monkeypatch, tmp_path):
    got = ask_lane(lane)
    assert got["state"] == "ok" and dimensions(fake.calls[0])[:3] == LANE_IDS
    assert [m["name"] for m in got["models"]] == ["opus", "sonnet", "haiku"] and [m["model"] for m in got["models"]] == \
        ["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"]
    monkeypatch.setenv("SALA_BEDROCK_SM_CARD", "on")
    card, _ = card_at(tmp_path, kst(2026, 12, 16, 10))
    assert ask(card)["state"] == "ok"
    assert dimensions(fake.calls[1]) == [IDS["opus"], IDS["sonnet"], IDS["haiku"]]   # two cards, two id sets: nothing is shared but the credential
    assert fake.calls[0]["env"]["AWS_SHARED_CREDENTIALS_FILE"] == fake.calls[1]["env"]["AWS_SHARED_CREDENTIALS_FILE"] == str(fake.creds)


def test_the_lane_ids_come_from_the_lane_settings(fake, lane, monkeypatch):
    monkeypatch.setenv("SALA_LANE_BEDROCK_SONNET_MODEL", "global.anthropic.claude-sonnet-9-9")
    got = ask_lane(lane)
    assert dimensions(fake.calls[0])[:3] == [LANE_IDS[0], "global.anthropic.claude-sonnet-9-9", LANE_IDS[2]]
    assert got["models"][1]["model"] == ""   # a model the price table does not know is counted and shown unpriced


def test_the_lane_figures_are_hourly_sums_priced_with_cache(fake, lane):
    fake.series = {"i1": [(kst(2026, 12, 15, 5), 1_000_000), (kst(2026, 12, 15, 6), 500_000)], "o1": [(kst(2026, 12, 15, 5), 100_000)],
                   "r1": [(kst(2026, 12, 15, 5), 10_000_000)], "w1": [(kst(2026, 12, 15, 6), 1_000_000)],
                   "i0": [(kst(2026, 12, 8, 5), 3_000_000)]}
    got = ask_lane(lane)
    sonnet = got["models"][1]["week"]
    assert (sonnet["in"], sonnet["out"], sonnet["cacheRead"], sonnet["cacheWrite"]) == (1_500_000, 100_000, 10_000_000, 1_000_000)
    assert sonnet["usd"] == round((1_500_000 * 2 + 1_000_000 * 2.5 + 10_000_000 * 0.10 + 100_000 * 10) / 1e6, 4)
    assert got["models"][0]["week"]["in"] == 0 and got["total"]["lastWeek"]["in"] == 3_000_000 and got["total"]["month"]["in"] == 4_500_000


@pytest.mark.parametrize("name", ["SALA_BEDROCK_SM_CREDENTIALS_FILE", "SALA_BEDROCK_SM_PROFILE"])
def test_the_lane_without_a_credential_is_not_connected_and_asks_nobody(fake, lane, monkeypatch, name):
    monkeypatch.setenv(name, "")
    got = lane.get()
    assert got["state"] == "not_connected" and "models" not in got and fake.calls == []


@pytest.mark.parametrize("code, err, reason", [(254, "An error occurred (AccessDenied) when calling GetMetricData", "denied"),
                                               (255, "Unable to locate credentials", "refused"), (1, "boom", "failed")])
def test_a_failed_lane_read_gives_a_reason_and_no_figures_at_all(fake, lane, code, err, reason):
    fake.fail = (code, err + f" {ACCOUNT} {KEY_ID}")
    got = ask_lane(lane)
    assert got["state"] == "cant_read" and got["reason"] == reason
    assert "models" not in got and "total" not in got   # never a zero in place of a figure
    assert ACCOUNT not in json.dumps(got) and KEY_ID not in json.dumps(got)


def test_a_lane_read_that_times_out_says_so(fake, lane):
    fake.fail = subprocess.TimeoutExpired("aws", 30)
    assert ask_lane(lane)["reason"] == "timeout"


def test_the_lane_is_read_once_per_window_however_often_it_is_asked(fake, lane, clock):
    ask_lane(lane)
    for _ in range(5):
        lane.get()
    assert len(fake.calls) == 1
    clock.t += BK.TTL + 1
    ask_lane(lane)
    assert len(fake.calls) == 2


def test_the_spend_answer_carries_the_counts_on_the_bedrock_lane_only(world, fake, monkeypatch, tmp_path):   # noqa: F811
    monkeypatch.delenv("SALA_BEDROCK_SM_CARD")
    monkeypatch.setenv("SALA_CONFIG", str(tmp_path / "no-such-config"))
    with TestClient(create_app(world["settings"])) as c:
        got = {}
        for _ in range(300):
            lanes = {x["lane"]: x for x in c.get("/api/spend").json().get("lanes", [])}
            got = lanes.get("bedrock", {}).get("aws", {})
            if got.get("state") == "ok":
                break
            import time
            time.sleep(0.02)
        assert got.get("state") == "ok" and [m["name"] for m in got["models"]] == ["opus", "sonnet", "haiku"]
        assert "aws" not in lanes.get("aws-platform", {})   # the aws-platform card is not on Bedrock and is untouched
        assert len(fake.calls) == 1 and dimensions({"argv": fake.calls[0]["argv"]})[:3] == LANE_IDS


# ── the models a lane used before its settings changed ───────────────────────

def _id(model: str) -> str:
    return f"global.anthropic.{model}"


def test_the_newest_models_have_their_list_prices():
    for model, row in {"claude-opus-5-6": (4, 5, 8, 0.20, 20), "claude-sonnet-5-6": (2, 2.5, 4, 0.10, 10), "claude-opus-4-8": (5, 6.25, 10, 0.50, 25)}.items():
        assert SPD.PRICES.get(model) == row, model
        assert SPD.price(_id(model), [1_000_000, 0, 0, 0, 0]) == row[0]


def test_an_earlier_pin_still_counts_in_every_period_at_its_own_price(fake, lane, monkeypatch):
    monkeypatch.setenv("SALA_LANE_BEDROCK_OPUS_MODEL", _id("claude-opus-5-6"))
    monkeypatch.setenv("SALA_LANE_BEDROCK_SONNET_MODEL", _id("claude-sonnet-5-6"))
    fake.by_model = {_id("claude-opus-5-5"): {"i": [(kst(2026, 12, 15, 5), 1_000_000), (kst(2026, 11, 20, 5), 2_000_000)], "o": [(kst(2026, 12, 15, 5), 100_000)]},
                     _id("claude-opus-5-6"): {"i": [(kst(2026, 12, 15, 6), 1_000_000)]},
                     _id("claude-opus-4-8"): {"i": [(kst(2026, 11, 3, 5), 1_000_000)]}}
    got = ask_lane(lane)
    assert len(fake.calls) == 1
    total = got["total"]
    assert total["month"]["in"] == 2_000_000 and total["month"]["usd"] == round((1_000_000 * 4 + 100_000 * 20 + 1_000_000 * 4) / 1e6, 4)
    assert total["lastMonth"]["in"] == 3_000_000 and total["lastMonth"]["usd"] == round((2_000_000 * 4 + 1_000_000 * 5) / 1e6, 4) and not total["lastMonth"]["partial"]
    rows = {m["model"]: m for m in got["models"]}
    assert rows["claude-opus-5-5"]["week"]["usd"] == round((1_000_000 * 4 + 100_000 * 20) / 1e6, 4)   # a model with tokens this week has its row
    assert rows["claude-opus-5-6"]["week"]["usd"] == 4.0
    assert "claude-opus-4-8" not in rows   # none this week and not pinned: counted in last month's total, with no row of its own


def test_a_model_with_no_tokens_this_week_and_no_pin_has_no_row_but_the_pins_always_do(fake, lane):
    got = ask_lane(lane)
    assert [m["name"] for m in got["models"]] == ["opus", "sonnet", "haiku"]
    assert got["total"]["week"]["usd"] == 0.0 and got["total"]["week"]["partial"] is False


def test_the_lane_asks_each_priced_model_once_in_one_call(fake, lane, monkeypatch):
    monkeypatch.setenv("SALA_LANE_BEDROCK_OPUS_MODEL", _id("claude-opus-5-6"))
    ask_lane(lane)
    ids = dimensions(fake.calls[0])
    assert len(fake.calls) == 1 and len(ids) == len(set(ids))
    assert {SPD.normalize_model(i) for i in ids} >= set(SPD.PRICES) and ids[:3] == [_id("claude-opus-5-6"), LANE_IDS[1], LANE_IDS[2]]
    assert len(ids) * 4 <= 500   # GetMetricData takes at most 500 queries


def test_the_key_card_still_reads_only_its_own_profiles(fake, monkeypatch, tmp_path):
    card, _ = card_at(tmp_path, kst(2026, 12, 16, 10))
    assert ask(card)["state"] == "ok"
    assert dimensions(fake.calls[0]) == [IDS["opus"], IDS["sonnet"], IDS["haiku"]]
