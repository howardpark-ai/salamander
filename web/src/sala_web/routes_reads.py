"""The read-only JSON APIs, moved out of app.py's create_app: the session list and overview, the lane names, quota, credit and spend cards, the
schedules, machines and harness pages, and the Usage tab's count, digest and replies (GET /api/sessions through GET /api/usage/replies).

`routes(st, settings, owned, _live_and_sleeping, dormant_lanes, weekly_reset)` takes the shared state as `st`, the settings, the owner-only wrapper,
and three helpers of create_app that other groups use too, so they stay there: the live-then-sleeping session list, the dormant lanes record and the
weekly reset time. The route order in create_app is unchanged: app.py splats this list where the twelve Route lines were.
"""

from __future__ import annotations

import asyncio
import logging
import time
from pathlib import Path
from typing import Awaitable, Callable

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from . import apicredit as AC
from . import harness as HX
from . import jobruns as JR
from . import lanedays as LD
from . import machines as MCH
from . import peers as PR
from . import scopes as SC
from . import sessionref as SR
from . import sessions as S
from . import spawn as SP
from . import spend as SPD
from . import transcript as TR
from . import usage as USG
from . import usage_digest as USGD
from . import vmhosts as VM
from .apphelpers import _read_prefs
from .config import sala_setting
from . import movedaway as MA
from . import moving as MV
from . import outbox as OB
from .peer_guard import chat_on, is_peer, read_only

log = logging.getLogger("sala_web.routes_reads")


LAST_ANSWER_GRACE = 0.005  # a cache that is still fresh answers well inside this; a longer read is left to run for the next ask
OVERVIEW_STALE_S = 10.0    # the page's own poll of the overview (sessions.js REFRESH_MS): a kept answer older than this is shown as of its time


class LastAnswer:
    """A slow cached read that an ask does not wait for: the last answer comes back at once, however old, and the read runs on for the
    next ask. Only the first ask waits for it."""

    def __init__(self, read):
        self._read = read
        self._task: asyncio.Task | None = None
        self._last: tuple | None = None   # (answer,): None until a read has finished; None can itself be an answer

    async def _run(self) -> None:
        self._last = (await self._read(),)

    async def get(self):
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._run())
        if self._last is None:
            await asyncio.shield(self._task)
        else:
            await asyncio.wait([self._task], timeout=LAST_ANSWER_GRACE)
        return self._last[0]


async def rows_doc(st, settings, _live_and_sleeping, save: bool = True) -> dict:
    """GET /api/sessions' answer. `save=False` (a peer's ask): the read markers are not touched."""
    live = await run_in_threadpool(_listed_here, settings, _live_and_sleeping)
    # the role and project lists as last read, refreshed behind the answer: a queued operation that ended since (or a project the page changed) is waited for
    ended = await run_in_threadpool(SP.ops_ended, settings.sala_state_dir)
    r = await st.roles.listed(ended)
    S.keep_board_pair(live, r, await run_in_threadpool(S.load_registry_rows, settings.sala_state_dir / "sessions.json"))
    scopes = S.group_sessions(live, r, await run_in_threadpool(S.side_records, settings.sala_state_dir / "side"), await st.pages.listed_types(ended))
    # sets each session's "unread_count" and "unread"
    await run_in_threadpool(st.read_state.annotate, scopes, None, save)
    # "groups" is the same projects as a flat list, for clients that predate scopes
    return {"scopes": scopes, "groups": [g for sc in scopes for g in sc["groups"]], "rolesError": st.roles.last_error}


def _listed_here(settings, _live_and_sleeping) -> list[S.Session]:
    """This machine's sessions as its lists show them: without the sleeping copy of one that runs in a VM."""
    rows = _live_and_sleeping()
    gone = MA.gone(settings)
    return [s for s in rows if s.sleeping is None or s.session_id not in gone]


def one_of_each(sessions: list[dict], rows: list[dict]) -> tuple[list[dict], list[dict]]:
    """This machine's `sessions` and other hosts' `rows` with one row a conversation. One awake here stays. A sleeping
    copy gives way to the host's row (those gone to a VM are not listed to begin with, _listed_here)."""
    awake = {s["sessionId"] for s in sessions if "sleeping" not in s}
    rows = [r for r in rows if r["sessionId"] not in awake]
    there = {r["sessionId"] for r in rows}
    return [s for s in sessions if "sleeping" not in s or s["sessionId"] not in there], rows


def moved_to(settings, ref: str, agent_id: str, rows: list[tuple[str, dict]]) -> str | None:
    """The page's name for the session in a VM that `ref` (a name, an old name or an id) stands for, else None. `rows`
    are the VMs' lists as (host, row). A session of this machine's leads there only when it is released or move-marked
    to that VM (or is the chat session living there) and none of it is awake here; a ref this machine has no record of
    leads to the one VM row that has it as its id."""
    live = S.read_live_sessions(settings)
    if SR.pick(live, agent_id or ref) or any(s.session_id == ref for s in live):
        return None
    registry = S.load_registry_rows(settings.sala_state_dir / "sessions.json")
    entry = SR.find(registry, ref) or next(
        (x for x in registry if any(isinstance(t, dict) and t.get("id") == ref for t in x.get("transcripts") or [])),
        None)
    if entry and any(s.agent_id == entry.get("id") for s in live):
        return None
    sleepers = S.read_sleeping_sessions(settings, live)
    sleeper = SR.pick(sleepers, agent_id or ref) or next(
        (s for s in sleepers if s.session_id == ref or (entry and s.agent_id == entry.get("id"))), None)

    def address(host: str, name: str, sid: str) -> str:
        # a chat host's session is in the page's own list, another's has a page of its own (static/peers.js)
        return f"{name}@{host}" if host in VM.chat_names() else f"peer:{host}:{sid}"

    if sleeper is None and entry is None:
        held = [(h, r) for h, r in rows if ref in (r["sessionId"], r.get("agentId"))]
        return address(held[0][0], held[0][1]["name"], held[0][1]["sessionId"]) if len(held) == 1 else None
    name = sleeper.name if sleeper else str((entry or {}).get("name") or "")
    mine = {t.get("id") for t in (entry or {}).get("transcripts") or [] if isinstance(t, dict)}
    if sleeper:
        mine.add(sleeper.session_id)
    released = VM.released()
    there = next(((h, r) for h, r in rows
                  if r["sessionId"] in mine and (name.lower() in released.get(h, ())
                                                 or MV.vm_of(settings.sleep_dir, r["sessionId"]) == h)), None)
    # released there, its conversation new since: by name
    there = there or next(((h, r) for h, r in rows
                           if SR.name_in(r["name"], [name]) and name.lower() in released.get(h, ())), None)
    if there is None and sleeper and (gone := MA.gone(settings, live).get(sleeper.session_id)):
        host = gone[0]   # gone there by this machine's own record: by name, or not listed (not reachable)
        there = next(((h, r) for h, r in rows if h == host and SR.name_in(r["name"], [sleeper.name])),
                     (host, {"name": sleeper.name, "sessionId": sleeper.session_id}))
    if there:
        return address(there[0], there[1]["name"], there[1]["sessionId"])
    return sleeper.name if sleeper and sleeper.moved_to else None   # in a VM nothing here can ask: its own row says so


PEER_FACTS = ("model", "effort", "modelSource", "effortSource", "board", "lane")


def add_facts(doc: dict, overview: dict) -> None:
    """For another machine's ask of the session list: what this machine's Agents table says of each session."""
    facts = {r["sessionId"]: r for r in overview["sessions"]}
    for g in doc["groups"]:
        for s in g["sessions"]:
            if row := facts.get(s["sessionId"]):
                s.update({k: row.get(k) for k in PEER_FACTS})


def add_modes(doc: dict, projects_dir: Path, modes: TR.ModelCache) -> None:
    """For the read-only peer key: each row's permission mode as its conversation file last records it. No field where
    it records none, nor on a sleeping row, which has no process to be in a mode."""
    for g in doc["groups"]:
        for s in g["sessions"]:
            if "sleeping" not in s and (path := TR.transcript_path(projects_dir, s["cwd"], s["sessionId"])):
                s.update(modes.get(path))


def with_remote(doc: dict, rows: list[dict], errors: dict[str, str]) -> dict:
    """The list with other machines' sessions, each row with `host`: one with a project stands in that project's group,
    one without in one more scope per host. `hostErrors` names a host whose list cannot be read and the word for why."""
    local, rows = one_of_each([s for g in doc["groups"] for s in g["sessions"]], rows)
    stays = {s["sessionId"] for s in local}
    scopes, groups = [], []
    for sc in doc["scopes"]:
        inside = [{**g, "sessions": kept} for g in sc["groups"]
                  if (kept := [s for s in g["sessions"] if s["sessionId"] in stays]) or not g["sessions"]]
        if inside or not sc["groups"]:
            scopes.append({**sc, "groups": inside})
    scopes = _into_projects(scopes, [r for r in rows if r.get("project")])
    groups = [g for sc in scopes for g in sc["groups"]]
    loose = [r for r in rows if not r.get("project")]
    for name in sorted({r["host"] for r in loose}):
        inside = [r for r in loose if r["host"] == name]
        title = inside[0].get("tag") or name   # the machine's label; the key keeps its name
        group = {"key": f"host:{name}", "title": title, "scope": f"host:{name}", "sessions": inside}
        scopes.append({"key": f"host:{name}", "title": title, "host": name, "groups": [group]})
        groups.append(group)
    return {**doc, "scopes": scopes, "groups": groups, **({"hostErrors": errors} if errors else {})}


def _into_projects(scopes: list[dict], rows: list[dict]) -> list[dict]:
    """`scopes` with `rows` in their projects' groups, a group or scope made where this machine has none, ordered as
    sessions.group_sessions orders them. `scopes` itself is not changed: the list behind it is kept and served again."""
    def order(sessions: list[dict]) -> list[dict]:
        return sorted(sessions, key=lambda s: (S.ROLE_ORDER.get(s.get("role") or "", 2), s["name"].lower()))

    far: dict[str, list[dict]] = {}
    for r in rows:
        far.setdefault(r["project"], []).append(r)
    out = []
    for sc in scopes:
        inside = [{**g, "sessions": order([*g["sessions"], *far.pop(g["key"])])} if g.get("key") in far else g
                  for g in sc["groups"]]
        out.append({**sc, "groups": inside})
    for key, members in far.items():   # a project with no session here
        members = order(members)
        counts = [S.session_scope(r["name"]) for r in members]
        scope = max(counts, key=counts.count)   # the first of the most frequent, as sessions._project_scope
        group = {"key": key, "title": S.project_title(key, scope), "scope": scope, "sessions": members}
        found = next((sc for sc in out if sc["key"] == scope), None)
        if found is None:
            rank = [*SC.names(), S.OTHER_SCOPE, S.UNREGISTERED]
            at = next((i for i, sc in enumerate(out) if sc["key"] not in rank[:rank.index(scope) + 1]), len(out))
            out.insert(at, {"key": scope, "title": scope, "groups": [group]})
        else:
            found["groups"] = sorted([*found["groups"], group], key=lambda g: (g["title"].lower(), g["key"]))
    return out


def with_remote_overview(doc: dict, rows: list[dict], errors: dict[str, str] | None = None) -> dict:
    local, rows = one_of_each(doc["sessions"], rows)
    return {**doc, "sessions": [*local, *rows], **({"hostErrors": errors} if errors else {})}


def docs(st, settings, _live_and_sleeping, dormant_lanes, weekly_reset) -> dict[str, Callable[[], Awaitable[object]]]:
    """The Overview's answers, each what its GET sends: the routes below serve them, and the page's stream (routes_stream.py) reads them."""
    # the Overview's three stackshot reads, each a command that takes hundreds of milliseconds once its cache expires
    last_roles, last_roster, last_types = LastAnswer(st.roles.get), LastAnswer(st.roster.get), LastAnswer(st.pages.types)

    def _listed() -> tuple[list, dict[str, dict]]:
        listed = _listed_here(settings, _live_and_sleeping)
        # a sleeper's lane and model are what its wake will start (sala's own answer: sleep --list --json), never "unknown" and never an alias with no version
        plans = st.wake_plans.latest() if any(s.sleeping is not None for s in listed) else {}
        return listed, plans

    def _overview_rows(listed: list, plans: dict[str, dict], r: dict[str, dict], roster: dict, types: dict[str, str] | None) -> list[dict]:
        S.keep_board_pair(listed, r, S.load_registry_rows(settings.sala_state_dir / "sessions.json"))
        # the Board column is each agent's own board from stackshot's roster, never the home board's by default
        rows = S.overview_rows(listed, r, S.side_records(settings.sala_state_dir / "side"), types,
                               S.roster_boards(roster))
        records = S.sala_models(settings.sala_models)  # read once per poll; {} when sala keeps no record
        # what the CLI follows with no flag and no record: the default lane's settings.json, as the New session
        # form reads it; one small file, read once per poll like the record ("" for what it cannot read: no default)
        default = SP.claude_defaults(settings.claude_dir)
        wake_cat = S.wake_catalog(st.catalogs, [row["pid"] for row in rows if row["pid"]]) if plans else {}
        for row in rows:
            path = TR.transcript_path(settings.projects_dir, row.pop("cwd"), row["sessionId"])
            reply = st.models.get(path) if path else {}
            pid = row["pid"]
            plan = plans.get(row["name"]) if row.get("sleeping") is not None else None
            if plan and plan["lane"]:
                row["lane"] = plan["lane"]
            if plan and plan["model"]:
                row.pop("tmuxSession", None)
                row.update(S.running_model({"model": plan["model"], **({"effort": plan["effort"]} if plan["effort"] else {})}, None, {}, None,
                                           plan["env"], wake_cat, None if row["lane"] in S.LANE_DIRS else default))
                row.pop("startedAt")
                continue
            # a pane with its own CLAUDE_CONFIG_DIR may follow another settings file: no default for it
            cfg = S.pane_config_dir(pid)
            own = bool(cfg) and Path(cfg).resolve() != settings.claude_dir.resolve()
            # a sleeping session has no pane process: its model is sala's record under its name (a record is keyed by the tmux session, which a sleeper keeps under its name)
            rec_key = row.pop("tmuxSession") or (row["name"] if row.get("sleeping") is not None else "")
            row.update(S.running_model(S.launch_flags(pid), records.get(rec_key), reply,
                                       row.pop("startedAt"), S.model_env(pid), st.catalogs.for_pid(pid),
                                       None if own else default))
        return rows

    newest: list = []   # [(when its read began, the newest overview answer)]

    async def overview() -> object:
        began = time.time()
        # the box's own reads (the session list, the wake plans) run beside stackshot's, not after them: on a cold server each takes a second or more
        r, roster, types, (listed, plans) = await asyncio.gather(last_roles.get(), last_roster.get(), last_types.get(), run_in_threadpool(_listed))
        rows = await run_in_threadpool(_overview_rows, listed, plans, r, roster, types)
        doc = {"sessions": rows, "rolesError": st.roles.last_error, "rosterError": st.roster.last_error}
        if not newest or began >= newest[0][0]:
            newest[:] = [(began, doc)]
        return doc

    behind: set[asyncio.Task] = set()   # the overview read a peer_overview started

    def read_done(task: asyncio.Task) -> None:
        behind.discard(task)
        if not task.cancelled() and (error := task.exception()):
            log.warning("overview read for a peer's list failed error=%s", type(error).__name__)

    async def peer_overview() -> dict:
        """What the server already has of the Overview, at once (no rows before a first read ends), a new read started
        behind it: another machine gives up on the session list after a few seconds, so that list never waits for these
        facts."""
        if not behind:
            task = asyncio.create_task(overview())
            behind.add(task)
            task.add_done_callback(read_done)
        return newest[0][1] if newest else {"sessions": []}

    async def kept_overview() -> object:
        """The newest answer the server has, at once, with when it was read ("asOf", epoch ms; "stale" once older than one poll); it is read now
        when there is none. The page's first ask (?cached=1) takes this and then reads afresh."""
        if not newest:
            return await overview()
        began, doc = newest[0]
        return {**doc, "asOf": int(began * 1000), "stale": time.time() - began > OVERVIEW_STALE_S}

    async def quota() -> object:
        if "quota" in settings.moving:   # the last saved figures: nothing is asked of Anthropic or written
            return {"lanes": st.quota.saved(dormant_lanes())}
        return {"lanes": await st.quota.get(dormant_lanes())}

    async def fed_quota() -> object:
        fed = st.feed.quota_peers(st.quota.lanes)
        if not fed:
            return await quota()
        # a fed lane counts as dormant here, so this machine asks nothing about it
        local = await st.quota.get({**dormant_lanes(), **{lane: {} for lane in fed}})
        return {"lanes": [st.feed.quota_lane(x["lane"], *fed[x["lane"]]) if x["lane"] in fed else x for x in local]}

    async def fed_credit() -> object:
        got = st.feed.money("credit")
        return await credit() if got is None else got

    async def fed_spend() -> object:
        got = st.feed.money("spend")
        return await spend() if got is None else got

    async def credit() -> object:
        # the API key's spend is the card's figure whether the lane is active or dormant (a dormant lane still shows its
        # period's spend): the same cache and the same Admin API read, at most every 15 minutes (a read of the org's cost report
        # with the admin key, which is not the inference key whose credit ran out); the dormant record is added beside it
        out = dict(st.credit.saved() if "spend" in settings.moving else await st.credit.get())
        # sala's record first; else the shared API-credit record (apicredit.py) that a job's refused key call wrote: the lane's
        # sign that the key has no credit, which the watch's record does not get when no pane stopped on it
        d = dormant_lanes().get("api") or AC.refusal()
        if d:
            out.update({"lane": "api", "dormant": d})
        return out

    async def spend() -> object:
        # the count is from this machine's own transcripts and asks nobody anything, so a dormant lane keeps its figures;
        # its entry only gains "dormant" (a dormant lane the count has not reached yet is just {lane, dormant}: the card says pending)
        moving = "spend" in settings.moving
        out = st.spend.saved() if moving else st.spend.get()
        dormant = dormant_lanes()
        lanes = [{**x, "dormant": dormant[x["lane"]]} if x.get("lane") in dormant else x for x in out.get("lanes") or []]
        have = {x.get("lane") for x in lanes}
        lanes += [{"lane": lane, "dormant": dormant[lane]} for lane in SPD.LANES if lane in dormant and lane not in have]
        # the aws-platform lane's limit, tier and pause date from Anthropic's threshold emails (spend.py read_api_limit): the file the
        # briefing job keeps, read at each ask so the stale and pause-ended flags are the moment's; null when there is none, when
        # SALA_AWS_LIMIT_ORG (read at each ask too: the environment, else sala's config) is unset, or names another organization than the file
        limit = SPD.read_api_limit(settings.sala_state_dir / SPD.LIMIT_FILE)
        lanes = [{**x, "api_limit": limit} if x.get("lane") == "aws-platform" else x for x in lanes]
        # the week and month figures the cards add (lanedays.py): the daily job's record of dollars per hour and lane, and the week of the ultra card
        # (the subscription lane's weekly reset, else the last one the Usage count used); nothing is read from a transcript or asked of anyone
        now_s = time.time()
        reset = weekly_reset()
        record = st.lane_hours.get()
        weeks = [st.usage.get(0), st.usage.get(1)]   # the Usage tab's saved count (nothing is counted here): the cards' weeks are the tab's weeks
        out["lanes"] = [{**x, **LD.card_periods(record, x["lane"], now_s, reset, weeks, x.get("monthUsd"), out.get("month"))} if x.get("lane") in SPD.LANES else x for x in lanes]
        # the bedrock lane's counts as AWS gives them (bedrockcard.py LaneCounts): asked only when the lane is set up on this machine; the
        # card shows them in place of the transcripts' figures, and says why when it cannot (never a zero for a failed read)
        set_up = any(x.get("lane") == "bedrock" and x.get("configured") is not False for x in out["lanes"])
        counts = st.bedrock_counts.get(reset) if set_up and not moving else None
        if counts:
            out["lanes"] = [{**x, "aws": counts} if x.get("lane") == "bedrock" else x for x in out["lanes"]]
            if counts.get("refreshing") or counts.get("state") == "pending":
                out["refreshing"] = True   # the page asks again shortly, so the counts replace the transcripts' figures as soon as they land
        return out

    async def bedrock() -> object:
        # the temporary Bedrock key card: {"on": false} (and no call to CloudWatch) unless SALA_BEDROCK_SM_CARD is on; else the last read at once
        return {"on": False} if "spend" in settings.moving else st.bedrock_key.get(weekly_reset())

    st.feed.local = {"quota": quota, "credit": credit, "spend": spend}
    return {"overview": overview, "kept_overview": kept_overview, "peer_overview": peer_overview, "quota": fed_quota,
            "credit": fed_credit, "spend": fed_spend, "bedrock": bedrock}


def routes(st, settings, owned, _live_and_sleeping, reads: dict, remote_rows, address_rows, owners) -> list[Route]:
    async def list_sessions(request: Request) -> Response:
        # a machine that shows this one's chats holds no sessions: its ask is where an unread count gets a first marker
        save = not is_peer(request.scope) or (chat_on() and not read_only(request.scope))
        doc = await rows_doc(st, settings, _live_and_sleeping, save=save)
        if is_peer(request.scope):
            add_facts(doc, await reads["peer_overview"]())
        if read_only(request.scope):
            await run_in_threadpool(add_modes, doc, settings.projects_dir, st.modes)
        rows, errors = await remote_rows(request)
        if rows or errors:
            doc = with_remote(doc, rows, errors)
        return JSONResponse(doc)

    def answer(name: str):
        async def get(request: Request) -> Response:
            return JSONResponse(await reads[name](), headers={"Cache-Control": "no-store"})
        return get

    async def get_overview(request: Request) -> Response:
        read = reads["kept_overview" if request.query_params.get("cached") == "1" else "overview"]
        doc = await read()
        rows, errors = await remote_rows(request, "overview")
        if rows or errors:
            doc = with_remote_overview(doc, rows, errors)
        return JSONResponse(doc, headers={"Cache-Control": "no-store"})

    async def get_lane_names(request: Request) -> Response:
        return JSONResponse(await st.lane_names.get(), headers={"Cache-Control": "no-store"})

    def recount(request: Request) -> bool:
        return "usage" not in settings.moving and request.query_params.get("fresh") == "1"

    def saved_usage(week: int, request: Request) -> dict:
        """The count's answer for a week; while usage is moving its clock is the saved count's own, never this request's."""
        out = st.usage.get(week, fresh=recount(request))
        return {**out, "now": out["generated"]} if "usage" in settings.moving and out.get("generated") else out

    async def get_usage(request: Request) -> Response:
        # the Usage analysis tab (usage.py): the last saved count at once, whoever asks and however old it is (the daily job, usage_job.py, counts);
        # only ?fresh=1 (the Reload button) starts a count, in a thread; ?week=0|1|2 picks the range
        try:
            week = int(request.query_params.get("week", "0"))
        except ValueError:
            week = -1
        if week not in range(USG.WEEKS):
            return JSONResponse({"error": "week must be 0, 1 or 2"}, status_code=400, headers={"Cache-Control": "no-store"})
        return JSONResponse(saved_usage(week, request), headers={"Cache-Control": "no-store"})

    async def get_usage_digest(request: Request) -> Response:
        # the Usage analysis tab's Digest view (usage_digest.py): the week in a few plain sentences written by code from the same saved count as
        # /api/usage (no second scan; "noCount" before the first count, "pending" and "refreshing" while a Reload's count runs); ?week=0|1|2 and ?fresh=1 as /api/usage
        try:
            week = int(request.query_params.get("week", "0"))
        except ValueError:
            week = -1
        if week not in range(USG.WEEKS):
            return JSONResponse({"error": "week must be 0, 1 or 2"}, status_code=400, headers={"Cache-Control": "no-store"})
        return JSONResponse(USGD.answer(saved_usage(week, request)), headers={"Cache-Control": "no-store"})

    async def get_usage_replies(request: Request) -> Response:
        # Explorer's drill-down (usage.py, reply_list): the single replies behind a filter, newest first, capped, from the records the last count left in memory
        # (no transcript is opened); ?week=0|1|2, then any of day, lane, model, project, agent, folder, each once or several times (alternatives), ?limit=<n> up to the cap
        q = request.query_params
        try:
            week = int(q.get("week", "0"))
            limit = int(q.get("limit", str(USG.REPLIES_CAP)))
        except ValueError:
            week, limit = -1, 0
        if week not in range(USG.WEEKS) or limit < 1:
            return JSONResponse({"error": "week must be 0, 1 or 2 and limit a positive number"}, status_code=400, headers={"Cache-Control": "no-store"})
        where = {d: q.getlist(d) for d in USG.REPLY_DIMS if q.getlist(d)}
        return JSONResponse(await st.usage.replies(week, where, limit), headers={"Cache-Control": "no-store"})


    async def get_schedules(request: Request) -> Response:
        # every scheduled job: the last reading at once, a fresh one read in the background once it is 30 s old (swr.py, the lane cards'
        # way: the read is ~1 s of systemctl calls in a thread, which no page waits on); ?fresh=1 (the Reload button) makes it due now
        out = st.schedules.get(fresh=request.query_params.get("fresh") == "1")
        return JSONResponse(out, headers={"Cache-Control": "no-store"})

    async def get_job_runs(request: Request) -> Response:
        # one job's run history (jobruns.py): its own record file, else what its journal shows; read-only, read at each request in a thread, never cached.
        # The name must be a job of the last reading or have a record file; only a job of the last reading reaches journalctl, any other name is
        # answered from its own record file alone (so with no reading yet, a name from the URL never reaches journalctl).
        job = request.path_params["job"]
        head = {"Cache-Control": "no-store"}
        if not JR.NAME_RE.match(job):
            return JSONResponse({"error": "no such job"}, status_code=404, headers=head)
        reading = st.schedules.get()
        row = next((t for t in reading.get("timers", []) if t.get("name", "").removesuffix(".timer") == job), None)
        service = (row.get("service") if row else "") or f"{job}.service"
        file_job = service.removesuffix(".service")
        runs_dir = settings.sala_state_dir / "job-runs"
        # (no reading yet, a web restart a moment ago: the name is not checked against a list that is not there, so it gets its record file or nothing)
        if row is None and reading.get("generated") and not (runs_dir / f"{file_job}.jsonl").is_file():
            return JSONResponse({"error": "no such job"}, status_code=404, headers=head)
        out = await run_in_threadpool(lambda: JR.history(runs_dir, file_job, (row or {}).get("scope", "user"), service, journal=row is not None))
        out["job"] = job
        return JSONResponse(out, headers=head)

    async def get_machines(request: Request) -> Response:
        # the Machines tab (machines.py): stackshot's last reading of the machines' versions, a few small files read at each request
        # (in a thread), never cached, never a call to GitHub or to a machine; a missing file is "no reading yet"
        out = st.feed.machines(_read_prefs(st.prefs_path)["machineOrder"])   # SALA_CARD_PEERS machines=
        if out is None:
            out = await run_in_threadpool(lambda: MCH.collect(settings, saved_order=_read_prefs(st.prefs_path)["machineOrder"]))
        return JSONResponse(out, headers={"Cache-Control": "no-store"})

    def chat_in_vm(ref: str, agent_id: str | None) -> str | None:
        """"name@host" when `ref`, or the session it resolved to, is the chat session and that lives in a VM."""
        home = PR.chat_home(settings.sala_state_dir)
        if home is None:
            return None
        there = f"{home.name}@{home.peer.label}"
        if ref == there:
            return there
        if ref not in home.refs and agent_id not in home.refs:
            return None
        live = S.read_live_sessions(settings)
        named = SR.pick([*live, *S.read_sleeping_sessions(settings, live)], ref)   # one awake here first
        return None if named is not None and not home.holds(named) else there   # a former name another bears now

    async def resolve_ref(request: Request) -> Response:
        # a session's id, id prefix, name or an old name: the session it is now (sessionref.py); the registry and the project record are read at each call
        ref = request.path_params["ref"]
        record = Path(sala_setting("SALA_PROJECT_RECORD") or settings.stackshot_state / "projects.json")
        ended = await run_in_threadpool(SP.ops_ended, settings.sala_state_dir)
        roles = await st.roles.listed(ended)   # as rows_doc reads them
        out = await run_in_threadpool(SR.answer, settings.sala_state_dir / "sessions.json", record, ref, roles)
        if there := await run_in_threadpool(chat_in_vm, ref, out.get("agentId")):
            out = {**out, "found": True, "state": "live", "name": there}
        else:
            rows = await address_rows(request)   # None: an account that sees no other machine's sessions
            if rows is not None and (
                    there := await run_in_threadpool(moved_to, settings, ref, out.get("agentId") or "", rows)):
                # a moved session is called by its row there
                out = {**out, "found": True, "state": "live", "name": there}
        return JSONResponse(out, headers={"Cache-Control": "no-store"})

    async def moved_unsent(request: Request) -> Response:
        # what this machine's outbox still holds for the copies that run in a VM: no copy is shown anywhere, so each
        # message carries the address of the VM's session, where the page draws it (and `key`, to cancel it under). None
        # is sent on by itself. With no owner list and no board server nothing of another machine is shown
        # (peers.may_see), so the address is the copy's own name: its messages are this machine's to show
        out: list[dict] = []
        if is_peer(request.scope) or not await run_in_threadpool(owners.is_admin, request):
            return JSONResponse({"messages": out}, status_code=403)
        rows = await address_rows(request)
        held = st.outbox.names_unsent()   # the store: on the loop's thread only
        for _, s in (await run_in_threadpool(MA.gone, settings)).values() if held else ():
            key = OB.key_of(s)
            if key not in held:
                continue
            to = s.name if rows is None else (
                await run_in_threadpool(chat_in_vm, s.name, s.agent_id)
                or await run_in_threadpool(moved_to, settings, s.name, s.agent_id or "", rows))
            out += [{**{k: m[k] for k in ("id", "text", "state", "why", "uploads")}, "key": key, "to": to}
                    for m in OB.public(st.outbox.entries(key)) if m["state"] in OB.UNSENT]
        return JSONResponse({"messages": out}, headers={"Cache-Control": "no-store"})

    async def get_harness(request: Request) -> Response:
        # the Harness page (harness.py): one small JSON file another program writes, parsed at each request (in a thread), never
        # cached and never written; a missing or bad file is "ok": false with a reason, still 200
        if "harness" in settings.moving:
            return JSONResponse({"ok": False}, headers={"Cache-Control": "no-store"})
        out = await run_in_threadpool(lambda: HX.collect(settings.harness_catalog))
        return JSONResponse(out, headers={"Cache-Control": "no-store"})

    return [
        Route("/api/sessions", list_sessions),
        Route("/api/resolve/{ref:path}", resolve_ref),
        Route("/api/moved-unsent", moved_unsent),
        Route("/api/overview", get_overview),
        Route("/api/lane-names", get_lane_names),
        Route("/api/quota", answer("quota")),
        Route("/api/credit", answer("credit")),
        Route("/api/spend", answer("spend")),
        Route("/api/bedrock-key", answer("bedrock")),
        Route("/api/schedules", owned(get_schedules)),
        Route("/api/schedules/{job}/runs", owned(get_job_runs)),
        Route("/api/machines", owned(get_machines)),
        Route("/api/harness", owned(get_harness)),
        Route("/api/usage", owned(get_usage)),
        Route("/api/usage/digest", owned(get_usage_digest)),
        Route("/api/usage/replies", owned(get_usage_replies)),
    ]
