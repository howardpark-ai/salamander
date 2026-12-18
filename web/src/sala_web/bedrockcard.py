"""A TEMPORARY card on the Overview: the token use of a Bedrock key, read from CloudWatch (namespace AWS/Bedrock, metrics InputTokenCount
and OutputTokenCount, dimension ModelId = the BARE id of an application inference profile), for today and this month in KST, per model and in total, with
the dollars as an ESTIMATE at the list prices of spend.py (the one price table: nothing here copies a price) and a marker at a daily token line.

It is meant to be removed: SALA_BEDROCK_SM_CARD off (the default) means no card, and not one call to CloudWatch. The settings are read at each
ask (sala_setting: the environment, else sala's config file), so a change needs no restart:

  SALA_BEDROCK_SM_CARD          on (1, true, yes or on) draws the card; anything else, nothing
  SALA_BEDROCK_SM_CREDENTIALS_FILE  a SEPARATE shared-credentials file (the AWS format) that holds the key; SALA_BEDROCK_SM_PROFILE names the profile in it
  SALA_BEDROCK_SM_PROFILES      the inference profiles, comma separated, each "<family>=<arn or id>": the family (opus, sonnet or haiku, or a
                                price-table model such as claude-opus-5-5) picks the price row; an entry with no family is counted and not priced
  SALA_BEDROCK_SM_ACCOUNT       the account id that completes a bare profile id into its ARN, which is what an entry is kept as; the metric query
                                sends only the id after the last "/" (CloudWatch records a profile under its bare id, and an ARN reads 0), so the
                                account no longer reaches CloudWatch (an entry that is already an ARN needs none)
  SALA_BEDROCK_SM_REGION        the region of the metrics, default ap-northeast-2
  SALA_BEDROCK_SM_DAILY_TOKENS  the marker, tokens a day (input plus output, every profile), default 10000000
  SALA_BEDROCK_SM_LABEL         the name on the card, default "Bedrock key"
  SALA_BEDROCK_SM_AWS_CMD       the aws command, default the one on PATH, else ~/.local/bin/aws

The client is the aws CLI (sala-web has no boto3 and takes no new dependency), run as a subprocess with a timeout and a CLEAN environment: only
PATH, HOME (the state dir), AWS_SHARED_CREDENTIALS_FILE (the credentials file), AWS_CONFIG_FILE (/dev/null), AWS_EC2_METADATA_DISABLED,
AWS_PAGER (empty) and AWS_DEFAULT_REGION (the region) reach it, and the profile name goes as --profile (never ~/.aws, never the lane's
AWS_PROFILE or any ambient key), and one `cloudwatch get-metric-data` asks
for the six series (three profiles, in and out) over the KST month at hourly periods. The credential is only a path here: this module never
opens the file, never prints a key, and the card's words are fixed sentences chosen by a reason code, never the CLI's own message (which can
carry an ARN or a key id). The answer is held in memory for 5 minutes (a failure for 60 seconds) by swr.py, so the page's polling is
answered from the last read and CloudWatch is asked at most once per window.
"""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import spend as SPD
from . import swr as SWR
from .config import sala_setting

NAMESPACE = "AWS/Bedrock"
METRICS = ("InputTokenCount", "OutputTokenCount")   # the two series of each profile, in this order
PERIOD = 3600            # hourly: the KST day and month both start on a whole hour, so no bucket straddles a boundary
TTL = 300.0              # one read per 5 minutes however many pages ask
ERROR_RETRY = 60.0       # a read that failed is tried again a minute later
TIMEOUT = 30             # seconds the aws command may take
DEFAULT_REGION = "ap-northeast-2"
DEFAULT_LINE = 10_000_000
DEFAULT_LABEL = "Bedrock key"
FAMILY_MODEL = {"opus": "claude-opus-5-5", "sonnet": "claude-sonnet-5-5", "haiku": "claude-haiku-5-5"}   # a family word -> its row of spend.PRICES
TRUE = {"1", "true", "yes", "on"}

# the reason codes the card turns into its sentences (sessions.js); the order of the checks below is the order they are tried
REASONS = ("denied", "refused", "timeout", "nocli", "failed")
DENIED = ("accessdenied", "not authorized", "unauthorizedoperation", "is not authorized")
REFUSED = ("invalidclienttokenid", "signaturedoesnotmatch", "expiredtoken", "unrecognizedclient", "could not be found", "unable to locate credentials",
           "security token", "config profile", "the specified credential")


class Unreadable(Exception):
    """A read that did not give figures; `reason` is one of REASONS."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.reason = reason


def settings() -> dict:
    """The card's settings as they stand now (see the module docstring). Off reads no other setting."""
    if sala_setting("SALA_BEDROCK_SM_CARD").strip().lower() not in TRUE:
        return {"on": False}
    try:
        line = int(sala_setting("SALA_BEDROCK_SM_DAILY_TOKENS") or DEFAULT_LINE)
    except ValueError:
        line = DEFAULT_LINE
    return {
        "on": True,
        "label": sala_setting("SALA_BEDROCK_SM_LABEL").strip() or DEFAULT_LABEL,
        "credentials": sala_setting("SALA_BEDROCK_SM_CREDENTIALS_FILE").strip(),
        "profile": sala_setting("SALA_BEDROCK_SM_PROFILE").strip(),
        "profiles": sala_setting("SALA_BEDROCK_SM_PROFILES"),
        "account": sala_setting("SALA_BEDROCK_SM_ACCOUNT").strip(),
        "region": sala_setting("SALA_BEDROCK_SM_REGION").strip() or DEFAULT_REGION,
        "line": line if line > 0 else DEFAULT_LINE,
        "aws": sala_setting("SALA_BEDROCK_SM_AWS_CMD").strip(),
    }


def parse_profiles(raw: str, account: str, region: str) -> list[dict]:
    """[{"model": a price-table key or "", "name": the short name shown, "arn": the ModelId}] from the setting; an entry that cannot be turned
    into an ARN (a bare id with no account) is left out, so nothing is read for it."""
    out = []
    for item in raw.split(","):
        item = item.strip()
        if not item:
            continue
        fam, _, ref = item.partition("=") if "=" in item and not item.startswith("arn:") else ("", "", item)
        fam, ref = fam.strip().lower(), ref.strip()
        if ref.startswith("arn:"):
            arn = ref
        elif ref and account:
            arn = f"arn:aws:bedrock:{region}:{account}:application-inference-profile/{ref}"
        else:
            continue
        model = FAMILY_MODEL.get(fam) or (SPD.normalize_model(fam) if SPD.normalize_model(fam) in SPD.PRICES else "")
        out.append({"model": model, "name": fam or arn.rsplit("/", 1)[-1], "arn": arn})
    return out


def queries(profiles: list[dict]) -> list[dict]:
    """The GetMetricData queries: ids i0, o0, i1, o1, … (input and output of each profile, in order). The ModelId value is the bare profile id
    (the part after the last "/" of the ARN), the name CloudWatch records an application inference profile under."""
    qs = []
    for n, p in enumerate(profiles):
        for tag, metric in zip("io", METRICS):
            qs.append({"Id": f"{tag}{n}", "MetricStat": {"Metric": {"Namespace": NAMESPACE, "MetricName": metric,
                                                                  "Dimensions": [{"Name": "ModelId", "Value": p["arn"].rsplit("/", 1)[-1]}]},
                                                        "Period": PERIOD, "Stat": "Sum"}, "ReturnData": True})
    return qs


def aws_cmd(cfg: dict) -> str | None:
    if cfg["aws"]:
        return cfg["aws"]
    return shutil.which("aws") or next((str(p) for p in [Path.home() / ".local" / "bin" / "aws"] if p.is_file()), None)


def _run(argv: list[str], env: dict, timeout: float) -> tuple[int, str, str]:
    """The one place a process starts (a test replaces it with a fake CloudWatch). Returns (exit code, stdout, stderr)."""
    p = subprocess.run(argv, env=env, capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL, check=False)
    return p.returncode, p.stdout, p.stderr


def reason_of(stderr: str) -> str:
    low = stderr.lower()
    if any(w in low for w in DENIED):
        return "denied"
    if any(w in low for w in REFUSED):
        return "refused"
    return "failed"


def read_metrics(cfg: dict, profiles: list[dict], start: datetime, end: datetime, state_dir: Path) -> dict[str, list[tuple[int, float]]]:
    """{query id: [(epoch second of the hour, sum)]} from one `aws cloudwatch get-metric-data`. Raises Unreadable."""
    aws = aws_cmd(cfg)
    if not aws:
        raise Unreadable("nocli")
    fmt = "%Y-%m-%dT%H:%M:%SZ"
    argv = [aws, "cloudwatch", "get-metric-data", "--region", cfg["region"], "--profile", cfg["profile"], "--output", "json",
            "--start-time", start.astimezone(timezone.utc).strftime(fmt), "--end-time", end.astimezone(timezone.utc).strftime(fmt),
            "--metric-data-queries", json.dumps(queries(profiles), separators=(",", ":"))]
    # a clean environment: the credentials file and the profile are all the CLI is given
    env = {"PATH": os.environ.get("PATH") or "/usr/local/bin:/usr/bin:/bin", "HOME": str(state_dir), "AWS_SHARED_CREDENTIALS_FILE": cfg["credentials"],
           "AWS_CONFIG_FILE": os.devnull, "AWS_EC2_METADATA_DISABLED": "true", "AWS_PAGER": "", "AWS_DEFAULT_REGION": cfg["region"]}
    try:
        code, out, err = _run(argv, env, TIMEOUT)
    except subprocess.TimeoutExpired:
        raise Unreadable("timeout") from None
    except FileNotFoundError:
        raise Unreadable("nocli") from None
    except OSError:
        raise Unreadable("failed") from None
    if code != 0:
        raise Unreadable(reason_of(err))
    try:
        results = json.loads(out)["MetricDataResults"]
        got = {}
        for r in results:
            got[r["Id"]] = [(int(datetime.fromisoformat(t.replace("Z", "+00:00")).timestamp()), float(v))
                            for t, v in zip(r.get("Timestamps") or [], r.get("Values") or [])]
    except (ValueError, KeyError, TypeError, AttributeError):
        raise Unreadable("failed") from None
    return got


def figures(series: dict[str, list[tuple[int, float]]], profiles: list[dict], now: datetime) -> dict:
    """The card's numbers at `now` from the hourly series: today (the KST day) and this KST month, per profile and in total. The dollars are
    spend.price (the list prices of spend.py) of the in and out tokens, None for a profile with no price row (its tokens are still counted)."""
    kst = now.astimezone(SPD.KST)
    day0 = datetime(kst.year, kst.month, kst.day, tzinfo=SPD.KST).timestamp()
    month0 = SPD.month_start(now).timestamp()
    models = []
    for n, p in enumerate(profiles):
        row = {"model": p["model"], "name": p["name"]}
        for key, since in (("today", day0), ("month", month0)):
            i = sum(v for t, v in series.get(f"i{n}", []) if t >= since)
            o = sum(v for t, v in series.get(f"o{n}", []) if t >= since)
            usd = SPD.price(p["model"], [i, 0, 0, 0, o]) if p["model"] else None
            row[key] = {"in": round(i), "out": round(o), "usd": None if usd is None else round(usd, 4)}
        models.append(row)
    total = {}
    for key in ("today", "month"):
        priced = [m[key]["usd"] for m in models if m[key]["usd"] is not None]
        total[key] = {"in": sum(m[key]["in"] for m in models), "out": sum(m[key]["out"] for m in models),
                      "usd": round(sum(priced), 4) if priced else None, "partial": len(priced) < len(models)}
    return {"models": models, "total": total}


def kst_day(now: datetime) -> str:
    return now.astimezone(SPD.KST).strftime("%Y-%m-%d")


class BedrockCard:
    """The card's answer for GET /api/bedrock-key. The hourly series read from CloudWatch are kept in memory (swr.py: served at once,
    refreshed in the background once TTL old, a failure retried ERROR_RETRY later with its reason on the kept answer); the day and month
    sums are made at each ask from the series, so a KST midnight moves "today" at once, and a new day or month also makes the series due.
    An answer read for another profile list is never drawn (the card is pending until the new read lands)."""

    def __init__(self, state_dir: Path, now=lambda: datetime.now(timezone.utc)):
        self.state_dir = state_dir
        self.now = now
        self._swr = SWR.Revalidating(None, TTL, ERROR_RETRY, {"series": None})
        self._want: tuple | None = None
        self._read_key: tuple | None = None   # the key the latest read began with

    def get(self) -> dict:
        cfg = settings()
        if not cfg["on"]:
            return {"on": False}   # no card, and nothing is asked of anyone
        now = self.now()
        head = {"on": True, "label": cfg["label"], "line": cfg["line"], "region": cfg["region"], "pricesAsOf": SPD.PRICES_AS_OF,
                "today": kst_day(now), "since": SPD.month_start(now).strftime("%Y-%m-%d")}
        profiles = parse_profiles(cfg["profiles"], cfg["account"], cfg["region"])
        if not (cfg["credentials"] and cfg["profile"] and profiles):
            return {**head, "state": "not_connected", "settings": {"credentials": bool(cfg["credentials"]), "profile": bool(cfg["profile"]),
                                                                    "profiles": bool(profiles)}}
        arns = [p["arn"] for p in profiles]
        key = (cfg["credentials"], cfg["profile"], cfg["region"], arns)   # what a read depends on besides the time
        want = (kst_day(now), head["since"], key)
        if want != self._want:   # a new KST day or month, or other settings: the series is read again now (once, not at each ask)
            self._want = want
            self._swr.expire()
        if self._read_key != key and not self._swr.running:
            self._swr.expire()   # the last read began under other settings and ended after expire(), which it overwrote: read again now
        got = self._swr.serve(lambda: self._refresh(cfg, profiles, key))
        out = {**head, "fetchedAt": got.get("fetchedAt"), "refreshing": bool(got.get("refreshing"))}
        if got.get("errorKind"):   # the last read failed (whatever the answer before it was): the card says so
            return {**out, "state": "cant_read", "reason": got.get("reason") or "failed"}
        if got.get("series") is None or got.get("key") != key:
            return {**out, "state": "pending"}
        return {**out, "state": "ok", **figures(got["series"], profiles, now)}

    async def _refresh(self, cfg: dict, profiles: list[dict], key: tuple) -> dict:
        self._read_key = key
        now = self.now()
        try:
            series = await asyncio.to_thread(read_metrics, cfg, profiles, SPD.month_start(now), now, self.state_dir)
        except Unreadable as e:
            self._swr.state["reason"] = e.reason   # kept with the failure, beside the answer's own error fields
            raise SWR.Failed("CloudWatch could not be read") from None
        return {"series": series, "day": kst_day(now), "month": SPD.month_start(now).strftime("%Y-%m-%d"),
                "key": key, "reason": None}


__all__ = ["BedrockCard", "settings", "parse_profiles", "figures", "read_metrics", "Unreadable"]
