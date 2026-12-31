"""The per-app state of the sala web server: the caches, locks, events and per-session dicts that `create_app` builds once.

`create_app` makes one AppState and its handlers read `st.<name>`. A route group that moves out of app.py into its own module takes `st`
the way appgoogle.py and appsignin.py take theirs, so it needs none of the closure's names.

Anything that depends on a module constant a test patches (`sala_web.app.SEARCH_PARALLEL`) comes in as an argument: this module imports none of them.
Callables that are closures of create_app (the lane readers, the board feed's sources) come in as arguments too.
"""

from __future__ import annotations

import asyncio
import threading
from pathlib import Path
from typing import Callable

from . import board as B
from . import cardfeed as CFD
from . import chatrendered as RN
from . import colors as CLR
from . import credit as CR
from . import debuglog as DL
from . import itempanel as IP
from . import keylog as KL
from . import lanedays as LD
from . import lanenames as LNM
from . import outbox as OB
from . import previewpanel as CVP
from . import bedrockcard as BK
from . import projpick as PP
from . import quota as Q
from . import schedules as SCH
from . import sessions as S
from . import spawn as SP
from . import spend as SPD
from . import timingdebug as TD
from . import transcript as TR
from . import unread as UR
from . import usage as USG
from . import vouch as VCH
from . import yourmove as YM
from .config import Settings, board_items_period


class AppState:
    def __init__(
        self,
        settings: Settings,
        *,
        commit: str,
        sala_version,
        search_parallel: int,
        lane_configured: Callable,
        lane_table: Callable,
        run_lane_names: Callable,
        feed_sources: Callable,
        dormant_lanes: Callable,
        weekly_reset: Callable,
    ) -> None:
        self.roles = S.RolesCache(settings)
        self.roster = S.RosterCache(settings)
        self.models = TR.ModelCache()
        self.modes = TR.ModelCache(TR.latest_permission_mode)
        # which front agents have a reply the owner has not opened yet (unread.py): the sidebar's orange count
        self.read_state = UR.ReadState(settings.state_dir / UR.FILE_NAME, settings.projects_dir, store_root=settings.sala_state_dir)
        self.catalogs = S.CatalogCache()  # each claude binary's model catalog, scanned once: resolves a bare --model alias
        self.wake_plans = S.WakePlans(SP.resolve_cmd(settings.sala_cmd))  # what a wake would launch each sleeper on (sala sleep --list --json), asked only while one sleeps
        # the account lanes that have a quota: subscription-1 is the login in claude_dir (~/.claude), subscription-2 is sala's second login
        self.quota = Q.QuotaCache({"subscription-1": settings.claude_dir, **S.LANE_DIRS}, state_dir=settings.state_dir)
        self.credit = CR.CreditCache(settings.admin_key, settings.state_dir / "api-spend.json", reset=lambda: weekly_reset())
        self.lane_names = LNM.LaneNames(run_lane_names, settings.sala_state_dir)
        # the aws-platform and bedrock lanes' month-to-date spend, counted from the transcripts (spend.py)
        self.spend = SPD.SpendCache(settings, lambda: S.read_live_sessions(settings), lane_configured)
        self.bedrock_counts = BK.LaneCounts(settings.state_dir)   # the bedrock lane card's counts as AWS gives them (CloudWatch, the same credential)
        self.bedrock_key = BK.BedrockCard(settings.state_dir)   # the temporary Bedrock key card (bedrockcard.py): off unless SALA_BEDROCK_SM_CARD
        # the Usage analysis tab (usage.py): every reply on this machine at list prices, by week, day, lane, model, project, agent and folder
        async def limits() -> list:   # a count's limit figures; with `quota` moving the saved ones, nothing asked
            if "quota" in settings.moving:
                return self.quota.saved(dormant_lanes())
            return await self.quota.get(dormant_lanes())

        self.usage = USG.UsageCache(settings, lambda: S.read_live_sessions(settings), lane_table, self.lane_names.rows,
                                    limits)
        self.lane_hours = LD.Record(settings.state_dir / LD.HOURS_FILE)   # the aws lanes' dollars per hour, written by the daily job (lanedays.py)
        # the board items of every live session: one round of client-API reads per period, served from the cache
        self.board = B.BoardCache(settings.stackshot_token, settings.stackshot_url, settings.stackshot_web,
                                  settings.state_dir / "board-items.json", sources=feed_sources,
                                  period=board_items_period(B.TTL))
        # the owner's whole Your move list for the chat session's strip (yourmove.py): one background read per 30 s, of each board
        self.your_move_cache = YM.YourMoveCache(settings.stackshot_token, settings.stackshot_url, settings.state_dir / "your-move.json", home_name=settings.home_board or "board")
        # one board item for the v3 item panel (itempanel.py): read on request with the same token, a copy kept per key
        self.item_reader = IP.ItemReader(settings.stackshot_token, settings.stackshot_url)
        self.canvas_reader = CVP.CanvasReader(self.item_reader)       # the item sheet's inline canvas (previewpanel.py): 3 s, kept 5 s
        # the color tool's saved combinations (colors.py): stackshot's one list on the account, not cached, sala's pass or else the same token
        self.color_calls = CLR.Calls(settings.stackshot_token, settings.stackshot_url)
        self.send_locks: dict[str, asyncio.Lock] = {}
        self.last_sent: dict[str, tuple] = {}
        self.sent_now: dict[str, float] = {}               # when send-now last pressed its chord in each pane (SEND_NOW_WINDOW)
        self.outbox = OB.Outbox(settings.outbox_dir)       # the messages the pages send, per session, on disk (outbox.py)
        self.cleared_log = OB.ClearedLog(settings.state_dir / OB.CLEARED_FILE)   # what was emptied out of a pane's input line before a message was typed
        self.pump_locks: dict[str, asyncio.Lock] = {}      # one sender per session at a time
        self.outbox_kick = asyncio.Event()                 # set when a message is added: the sender looks now, not at its next tick
        self.track_seen: dict[str, tuple] = {}             # what the transcript check last looked at, per session: nothing new, nothing read
        self.track_deep: dict[str, set[str]] = {}          # per session: the queued entries whose own time the transcript check has read back to (once each)
        self.refused_seen: dict[str, set] = {}             # per session: the refusal lines (ts, "/name") already used
        self.typed_direct: dict[str, list[dict]] = {}      # per pane: what api/s/<pid>/send typed in the last LINE_PATIENCE s (a take-back waits for its line too)
        self.prefs_lock = asyncio.Lock()
        # the New session form (spawn.py): the project pages, cached; one spawn through the queue at a time
        self.pages = SP.PagesCache(settings.brain_dir, settings.page_dirs, settings.projects_cmd)
        self.spawn_lock = asyncio.Lock()
        # the form's project step (projpick.py): stackshot's project calls with this machine's board token; a new project's
        # page is made by a job the page asks about, since it can take minutes
        self.stackshot = PP.Stackshot(settings.stackshot_token, settings.stackshot_url)
        self.project_jobs = PP.Jobs()
        self.prefs_path = settings.state_dir / "prefs.json"
        self.feed = CFD.Feed(settings.state_dir)   # cards filled from and sent to other machines (SALA_CARD_PEERS)
        self.commit = commit
        self.sala_version = sala_version
        # set when the server starts shutting down (a restart): open SSE streams end at once instead of holding the stop
        self.shutting_down = threading.Event()
        self.chat_cache: dict = {}
        self.promise_cache: dict = {}            # the transcript read the closing rule keeps (promisewatch.py)
        self.rendered_rate = RN.Rate()
        self.open_rate = RN.Rate()
        self.schedules = SCH.SchedulesCache(runs_dir=settings.sala_state_dir / "job-runs")
        self.search_gate = asyncio.Semaphore(search_parallel)
        self.archive_gate = asyncio.Semaphore(1)   # the retired chats' part of a search, beside those slots
        self.keylog = KL.KeyLog(settings.state_dir / KL.FILE_NAME)
        self.debug_logs = {"timing": DL.DebugLog(settings.state_dir / TD.LOG_NAME)}
        self.debug_lock = asyncio.Lock()
        self.thread_cache: dict = {}
        self.vouching = VCH.Vouching(settings.sala_state_dir / VCH.FILE_NAME, VCH.make_poster(settings.stackshot_url))
        self.vouch_paths: dict[tuple[str, str], Path] = {}
        self.vouch_stop = asyncio.Event()
        self.handoff_stop = asyncio.Event()      # ends the move-list handoff loop (handoff.py)
        self.push_stop = asyncio.Event()         # ends the notification loop (notify.py)
