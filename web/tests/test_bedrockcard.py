"""The temporary Bedrock key card's server side (bedrockcard.py, GET /api/bedrock-key), against a fake CloudWatch.

Nothing here touches a network or a real credential: `bedrockcard._run` (the one place a process starts) is replaced by a fake aws command that
records what it was asked and answers like `aws cloudwatch get-metric-data`. The checks: the token math, the KST day and month boundaries, the
dollars at spend.py's own prices, the four states (off, not connected, connected, can't read), that an error never carries an ARN or a key, the
one call for the six series, the clean environment the command gets, and the 5 minute (a failure 60 second) cache window.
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

    def __call__(self, argv, env, timeout):
        self.calls.append({"argv": argv, "env": env, "timeout": timeout})
        if isinstance(self.fail, BaseException):
            raise self.fail
        if self.fail:
            return self.fail[0], "", self.fail[1]
        out = []
        for q in json.loads(argv[argv.index("--metric-data-queries") + 1]):
            pts = self.series.get(q["Id"], [])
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
    # the dollars are spend.py's price of the in and out tokens (no cache columns), never a price of this module's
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
    # a read asks for the whole KST month: the start is the first of the month at KST midnight (15:00 UTC the day before)
    card, _ = card_at(fake.creds.parent, kst(2026, 12, 1, 0, 30))
    ask(card)
    argv = fake.calls[0]["argv"]
    assert argv[argv.index("--start-time") + 1] == "2026-11-30T15:00:00Z"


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
def test_one_get_metric_data_call_asks_for_the_six_series(fake, clock, tmp_path):
    card, _ = card_at(tmp_path, kst(2026, 12, 15, 10))
    ask(card)
    assert len(fake.calls) == 1
    argv = fake.calls[0]["argv"]
    assert argv[:3] == ["/fake/aws", "cloudwatch", "get-metric-data"]
    assert argv[argv.index("--region") + 1] == "ap-northeast-2" and argv[argv.index("--profile") + 1] == "example"
    qs = json.loads(argv[argv.index("--metric-data-queries") + 1])
    assert [q["Id"] for q in qs] == ["i0", "o0", "i1", "o1", "i2", "o2"]
    assert {q["MetricStat"]["Metric"]["Namespace"] for q in qs} == {"AWS/Bedrock"}
    assert [q["MetricStat"]["Metric"]["MetricName"] for q in qs] == ["InputTokenCount", "OutputTokenCount"] * 3
    assert [q["MetricStat"]["Metric"]["Dimensions"] for q in qs[::2]] == [[{"Name": "ModelId", "Value": IDS[f]}] for f in ("opus", "sonnet", "haiku")]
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
        assert [q["Id"] for q in qs] == ["i0", "o0"]
        for q in qs:
            assert q["MetricStat"]["Metric"]["Dimensions"] == [{"Name": "ModelId", "Value": IDS["opus"]}]
