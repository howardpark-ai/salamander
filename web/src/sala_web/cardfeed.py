"""The fleet cards filled from the machines that hold the numbers (docs/web-proxy.md, *The peer key*).

The holding machine answers GET /api/cards (`Feed.answer`): its own cards' answers, cut to the fixed list of
cardfields.py. The showing machine names in SALA_CARD_PEERS which peer of SALA_PEERS_FILE feeds which card:

    SALA_CARD_PEERS="quota=vm-a quota.subscription-3=vm-b:subscription-1 spend=vm-a jobs=vm-a,vm-b machines=vm-a"

`quota` feeds every subscription lane and `quota.<lane>` one of them; `:<code>` names that lane's code on the peer where
it differs (one account can have another code there), and the page shows its own code only. `spend` feeds the credit and
spend cards; `jobs` and `machines` take several peers. A card not named is this machine's own, as with the setting
unset. A named card reads the peer's last good answer at once; a new one is fetched behind it once that is a minute old
(swr.py), and it is kept in the state dir, so a restart has it.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

from starlette.concurrency import run_in_threadpool

from . import cardfields as CF
from . import credit as CR
from . import jobrecords as JR
from . import jobs as JB
from . import machines as MCH
from . import peer_guard as PG
from . import quota as QT
from . import swr as SWR
from . import tz as TZ
from . import vmhosts as VM
from .apphelpers import _read_prefs
from .config import sala_setting

SETTING = "SALA_CARD_PEERS"
SCHEMA = 1
TTL = 60.0
SECONDS = 10.0
MAX_BYTES = 4_000_000
SKEW = 120.0           # a reading this far ahead of this machine's clock is still "now"
JOBS_OLD = 300.0       # the age from which a peer's jobs, or a machine card, say how old they are
MACHINES_OLD = 900.0


def chosen() -> dict[str, list[tuple[str, str]]]:
    """SALA_CARD_PEERS as {card: [(peer name, the lane's code there, "" for the same as here)]}; {} when unset."""
    out = {}
    for word in sala_setting(SETTING).split():
        card, _, names = word.partition("=")
        pairs = [n.partition(":")[::2] for n in names.split(",")]
        if good := [(peer, there) for peer, there in pairs if VM._NAME.fullmatch(peer)]:
            out[card] = good
    return out


def read_time(t: object, per_second: float = 1.0) -> float | None:
    """A reading's own time as it came, or None for one that is missing or ahead of this machine's clock."""
    if isinstance(t, (int, float)) and 0 < t <= (time.time() + SKEW) * per_second:
        return t
    return None


def forwarded(name: str) -> VM.Peer | None:
    """The peer `name` where a press may go to it: a host is reached through a forwarded port on this machine only."""
    peer = VM.host(name)
    return peer if peer and peer.loopback else None


def _none_yet(machine: str) -> str:
    return f"No reading yet from {machine}."


def read_only_words(machine: str) -> str:
    return f"Jobs of {machine} are read-only here: change them on that machine."


def _words(entry: dict, machine: str, no_key: str) -> dict:
    """The entry with an error's words made here from its kind: the other machine's words never cross."""
    if entry.get("configured") is False:
        return {**entry, "error": no_key}
    if kind := entry.get("errorKind"):
        words = QT.EXPIRED if kind == "sign_in" else f"The last check on {machine} failed."
        return {**entry, "error": words}
    return entry


# ── what the holding machine sends ───────────────────────────────────────────
def _plain(entry: dict) -> dict:
    """A card's answer ready for the list: the dormant reason as one of sala's own words, an error as its kind."""
    out = dict(entry)
    if d := entry.get("dormant"):
        word = re.sub(r"\s*\([^()]*\)\s*$", "", str(d.get("reason") or "")).strip().lower()
        out["dormant"] = {"reason": word if word in CF.REASONS else "", "since": d.get("since")}
    if error := entry.get("error"):
        out.setdefault("errorKind", "failed")
        if error in (QT.NO_SIGN_IN, CR.NO_KEY):
            out["configured"] = False
    return out


def _job(row: dict, records: dict) -> dict:
    last, nxt, lane = row.get("last") or {}, row.get("next") or {}, row.get("lane")
    theirs = records.get(row.get("name"), [])
    result = last.get("result")
    return {**row, "lane": lane, "schedule": row.get("schedule"), "next": nxt.get("epoch"),
            "stale": bool(row.get("stale")),
            "result":(result if result in CF.RESULTS else "unknown") if last else None, "lastRun": last.get("epoch"),
            "view": JR.view_of(theirs), "tab": JR.tab_of(theirs)}


def _jobs(reading, settings, sources, records) -> dict | None:
    """This machine's jobs, and those it reads for the Jobs page without a second machine of its own (jobsources.py);
    None before the first reading."""
    if reading.get("pending"):
        return None
    by: dict[str, list[dict]] = {}
    for r in records.get()[1]:
        by.setdefault(r["name"], []).append(r)
    mine = JB.job_rows(reading, settings.sala_state_dir, JB.machine_name(), epochs=True)
    takes = PG.jobs_on() and bool(PG.owners_named())   # no address may press: then no button is offered
    rows = [_job(r, by) for r in mine]
    for row, r in zip(rows, mine, strict=True):
        if takes and switches(r):
            row["takes"] = True
    rows += [_job(r, by) for r in sources.get()[1]]
    at = reading.get("fetchedAt")
    left = CF.left_out(rows)
    return {"at": at / 1000 if at else None, "rows": rows, **({"left": left} if left else {})}


def switches(row: dict) -> bool:
    """A row of this machine's own list that another machine's page may switch and run (routes_jobs.py asks the
    same)."""
    return row.get("switchable") is True and row.get("kind") != "cron" and bool(JB.NAME_RE.fullmatch(row["name"]))


def _machines(settings, prefs_path: Path) -> dict | None:
    got = MCH.collect(settings, saved_order=_read_prefs(prefs_path)["machineOrder"])
    if not got["machines"]["ok"]:
        return None
    return {"at": got["updated"], "cards": got["machines"]["cards"]}


# ── the showing machine ──────────────────────────────────────────────────────
def _keep(old: dict, new: dict) -> dict:
    """`new`, but a card the peer has no reading of yet (just restarted) keeps the figures it gave before."""
    def better(a, b):
        return a if a and a.get("fetchedAt") and b.get("pending") and not b.get("fetchedAt") else b

    out = {**old, **new}
    for card in ("credit", "spend"):
        if card in new:
            out[card] = better(old.get(card), new[card])
    if "quota" in new:
        before = {x["lane"]: x for x in (old.get("quota") or {}).get("lanes", [])}
        out["quota"] = {"lanes": [better(before.get(x["lane"]), x) for x in new["quota"]["lanes"]]}
    return out


class Feed:
    def __init__(self, state_dir: Path):
        self.state_dir = state_dir
        self.local: dict = {}   # this machine's own quota, credit and spend answers (routes_reads.docs)
        self._held: dict[str, SWR.Revalidating] = {}
        # (peer, job) -> (the state a press there gave it, when): shown over the kept answer until one read after it
        self._acted: dict[tuple[str, str], tuple[str, float]] = {}

    async def answer(self, st, settings, sources, records) -> dict:
        """GET /api/cards. It asks what the cards' own addresses ask, through the same caches."""
        quota, credit, spend = [await self.local[k]() for k in ("quota", "credit", "spend")]
        reading = st.schedules.get()   # here, not in the thread: a due reading starts its refresh on the running loop
        jobs = await run_in_threadpool(_jobs, reading, settings, sources, records)
        cards = {"quota": {"lanes": [_plain(x) for x in quota["lanes"]]}, "credit": _plain(credit),
                 "spend": {**_plain(spend), "lanes": [_plain(x) for x in spend.get("lanes") or []]},
                 "jobs": jobs, "machines": await run_in_threadpool(_machines, settings, st.prefs_path)}
        return {"schema": SCHEMA, "written": int(time.time()),
                "cards": CF.clean(CF.CARDS, {k: v for k, v in cards.items() if v is not None})}

    def read(self, name: str) -> tuple[dict, bool]:
        """(the peer's last good cards, whether a fetch runs); at once, from the loop's thread."""
        held = self._held.get(name)
        if held is None:
            held = self._held[name] = SWR.Revalidating(self.state_dir / f"cards-{name}.json", TTL, TTL, {},
                                                       valid=lambda d: isinstance(d.get("cards"), dict))
        state = held.serve(lambda: self._fetch(name))
        return CF.clean(CF.CARDS, state.get("cards") or {}) or {}, held.running

    async def _fetch(self, name: str) -> dict:
        peer, began = VM.host(name), time.monotonic()
        if peer is None:
            raise SWR.Failed("no such peer")
        try:
            answer = await VM.request(peer, "GET", "/api/cards", seconds=SECONDS)
            try:
                if answer.status != 200:
                    raise SWR.Failed("the peer refused")
                doc = json.loads(await answer.read(MAX_BYTES))
            finally:
                answer.close()
        except (VM.Failed, ValueError, RecursionError):
            raise SWR.Failed("no usable answer") from None
        cards = CF.clean(CF.CARDS, doc.get("cards")) if isinstance(doc, dict) and doc.get("schema") == SCHEMA else None
        if not cards:
            raise SWR.Failed("no usable answer")
        self._acted = {k: v for k, v in self._acted.items() if k[0] != name or v[1] >= began}
        return {"cards": _keep(self._held[name].state.get("cards") or {}, cards)}

    def quota_peers(self, lanes) -> dict[str, tuple[str, str]]:
        """{this machine's lane: (the peer that feeds it, the lane's code there)}."""
        pick, out = chosen(), {}
        for lane in lanes:
            if got := pick.get(f"quota.{lane}") or pick.get("quota"):
                out[lane] = got[0][0], got[0][1] or lane
        return out

    def quota_lane(self, lane: str, name: str, there: str) -> dict:
        cards, busy = self.read(name)
        got = next((x for x in cards.get("quota", {}).get("lanes", []) if x["lane"] == there), None)
        more = {"refreshing": True} if busy else {}
        if got is None:   # "sign_in": the one kind whose words the card shows as they are
            return {"lane": lane, "limits": [], "error": _none_yet(name), "errorKind": "sign_in", **more}
        entry = {"limits": [], **got, "lane": lane, "fetchedAt": read_time(got.get("fetchedAt"), 1000)}
        return {**_words(entry, name, QT.NO_SIGN_IN), **more}

    def money(self, card: str) -> dict | None:
        """The fed credit or spend answer, or None when this machine counts its own."""
        if not (picked := chosen().get("spend")):
            return None
        name = picked[0][0]
        cards, busy = self.read(name)
        got = cards.get(card)
        more = {"refreshing": True} if busy else {}
        const: dict = {"consoleUrl": CR.CONSOLE_URL} if card == "credit" else {"lanes": []}
        if got is None:
            return {**const, "error": _none_yet(name), **more}
        out = {**const, **got, "fetchedAt": read_time(got.get("fetchedAt"), 1000)}
        if card == "spend":
            out["lanes"] = [self._aws(x) for x in out["lanes"]]
        elif out.get("dormant"):
            out["lane"] = "api"
        return {**_words(out, name, f"No Admin API key on {name}."), **more}

    @staticmethod
    def _aws(lane: dict) -> dict:
        """AWS's counts only when whole: the card draws them in place of the transcripts' figures."""
        aws = lane.get("aws")
        if not aws:
            return lane
        aws = {**aws, "fetchedAt": read_time(aws.get("fetchedAt"), 1000)}
        whole = all(k in aws for k in ("models", "total", "weekStart", "lastWeekStart", "monthStart", "lastMonthStart"))
        if aws["state"] == "ok" and not whole:
            aws = {"state": "cant_read", "reason": "failed"}
        return {**lane, "aws": aws}

    def acted(self, name: str, job: str, to: str) -> None:
        """A press on the peer `name` was answered well: a switch shows at once, and the peer is read again."""
        if to != "run":
            self._acted[name, job] = (to, time.monotonic())
        held = self._held[name]
        held.expire()
        held.serve(lambda: self._fetch(name))

    def taker(self, job: str, machine: str | None) -> tuple[str, str] | None:
        """(the peer, its own name for itself) of the fed row `job` on `machine` that takes a press, or None."""
        fed = self.jobs()
        return next(((r["peer"], r["there"]) for r in (fed[1] if fed else [])
                     if r.get("peer") and r["name"] == job and r["machine"] == machine), None)

    def jobs(self) -> tuple[list[dict], list[dict], bool] | None:
        """(machines, rows, whether a fetch runs) of the fed jobs, or None when this machine reads its own way. A peer
        that did not answer the last read, or whose reading is old, has its rows marked `stale`."""
        if not (picked := chosen().get("jobs")):
            return None
        machines: list[dict] = []
        here, rows, busy, got = JB.machine_name(), [], False, []
        for name, _ in picked:
            cards, running = self.read(name)
            busy |= running
            card = cards.get("jobs")
            if card is None:
                machines.append({"machine": name, "state": "ok", "fed": {"none": True}})
                continue
            got.append((name, card))
        # a peer's own rows go by its host name; by the peer's name where this machine or another peer has that one too
        hosts = [m for _, card in got for m in {r["machine"] for r in card["rows"]}]
        for name, card in got:
            at = read_time(card.get("at"))
            failed = "error" in self._held[name].state
            old = failed or at is None or time.time() - at > JOBS_OLD
            mine, reached = [], forwarded(name) is not None
            for r in card["rows"]:
                theirs = r["machine"]
                machine = name if theirs == here or r.get("takes") and hosts.count(theirs) > 1 else theirs
                mine.append(self._job(self._now(name, r), machine, at, old, name, reached))
            left = card.get("left") or 0
            for machine in dict.fromkeys([r["machine"] for r in mine] or [name]):
                about = {"at": at, "old": old}
                if left:
                    about["left"], left = int(left), 0
                machines.append({"machine": machine, "state": "unreachable" if failed else "ok", "fed": about,
                                 **({"kept": True} if failed else {})})
            rows += mine
        return machines, rows, busy

    def _now(self, name: str, r: dict) -> dict:
        to = self._acted.get((name, r["name"]))
        if to is None or not r.get("takes"):
            return r
        return {**r, "state": to[0], **({"next": None} if to[0] == "off" else {})}

    @staticmethod
    def _job(r: dict, machine: str, at: float | None, old: bool, name: str, reached: bool) -> dict:
        nxt, ran, takes = r.get("next"), read_time(r.get("lastRun")), r.get("takes") is True
        pressable = takes and reached   # `peer` and `there` stay without it: an older page's press is answered unsent
        last = None
        if r.get("result"):
            last = {"result": r["result"], "summary": "", "when": None, **({"epoch": ran} if ran else {})}
        return JB.reword({
            "name": r["name"], "use": "", "use_ko": "", "machine": machine, "state": r["state"],
            "switchable": pressable, "walled": r.get("walled", False), "held": r.get("held", False),
            "lane": r.get("lane"), "owner": None,
            "group": None, "schedule": r.get("schedule", ""), "plain_parts": None,
            "next": {"epoch": nxt} if nxt and nxt > time.time() else None,   # a time gone by is not drawn as ahead
            "last": last, "kind": r.get("kind", "timer"), "flags": [], "flow": None, "lane_note": None,
            "readonly": not pressable, "noruns": not pressable, "stale": old or r.get("stale", False),
            **({"peer": name, "there": r["machine"]} if takes else {}), **({} if pressable else {"say": True}),
            "fed": {k: r[k] for k in ("view", "tab") if k in r}})

    def machines(self, saved_order: list[str]) -> dict | None:
        """The fed GET /api/machines, or None when this machine shows its own."""
        if not (picked := chosen().get("machines")):
            return None
        cards: dict[str, dict] = {}
        times, busy, now = [], False, time.time()
        for name, _ in picked:
            got, running = self.read(name)
            busy |= running
            card = got.get("machines")
            at = read_time(card.get("at")) if card else None
            times.append(at)
            if card is None:
                cards[name] = {"name": name, "none": True, "online": None, "alert": False, "rows": [],
                               "alerts": [], "follow": {"kind": "unknown"}, "health": None}
                continue
            for c in card["cards"]:
                key = c["name"].casefold()
                if key not in cards or (at or 0) > (cards[key].get("ts") or 0):
                    old = at is None or now - at > MACHINES_OLD
                    cards[key] = {"online": None, "alert": False, "health": None, **c, "ts": at, "old": old}
        rank = {n: i for i, n in enumerate(saved_order)}
        ordered = sorted(cards.values(), key=lambda c: rank.get(c["name"], len(rank)))
        updated = None if None in times else min(t for t in times if t is not None)
        return {"generated": now, "tzLabel": TZ.label(), "updated": updated, "refreshing": busy,
                "machines": {"ok": True, "ts": updated, "cards": ordered}}
