"""Constants of sala-web's app.py that no test patches (the ones tests patch stay in app.py, where the handlers read them)."""

from __future__ import annotations

import re

IMAGE_TYPES = {"image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "image/webp": "webp"}
# on every answer that carries a session's image: whatever the bytes are, a browser opening the URL shows an image or nothing
# the chat page, and what is passed on from another machine: pictures, video and requests from this address alone, so
# no spelling in a chat's text reaches outside. data: is the page's own icons, blob: an attached picture's preview
# 'unsafe-inline': the pages carry inline scripts and styles. data: and blob: are what the page makes itself. Frames: an
# item's answer card comes from the web server its link names (chatanswer.js). _CDN: the page's optional font
_CDN = "https://cdn.jsdelivr.net"
PAGE_CSP = ("img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self'; default-src 'self'; "
            f"script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline' {_CDN}; "
            f"font-src 'self' data: {_CDN}; frame-src 'self' blob: https: http:")
IMAGE_HEADERS = {"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "default-src 'none'; sandbox"}
UPLOAD_RE = re.compile(r"^[0-9a-f]{32}\.(png|jpg|gif|webp)$")
UPLOAD_MAX_AGE_DAYS = 30
# the videos the chat plays inline (by the stored name's extension); a stored file of any other kind is only offered as a download
VIDEO_TYPES = {".mp4": "video/mp4", ".m4v": "video/mp4", ".webm": "video/webm", ".mov": "video/quicktime"}
# Any other file: stored as uploads/<32 hex>/<safe name>, the folder random per upload, the name the file's own
# made safe by safe_upload_name(); the reference the page sends back is "<hex>/<name>" (valid_file_ref()).
UPLOAD_DIR_RE = re.compile(r"^[0-9a-f]{32}$")
UPLOAD_NAME_MAX_CHARS = 120
UPLOAD_NAME_MAX_BYTES = 240   # a file name is 255 bytes at most on ext4; 120 non-ASCII letters would not fit
UPLOAD_PARTIAL = ".partial"   # what a file is called while it streams in; a safe name never starts with a dot
UPLOAD_PARTIAL_MAX_AGE_S = 86400
UPLOAD_CHUNK = 1024 * 1024    # written to disk in pieces of this size
UPLOAD_DISK_CHECK_EVERY = 64 * 1024 * 1024
UPLOAD_PART_MAX = 64 * 1024 * 1024   # one piece of a chunked upload at most: well under the 100 MB a proxy in front may allow a body
# a file from or to another machine's session goes in one request
PEER_FILE_MAX = 64 * 1024 * 1024
UPLOAD_META = ".meta"   # a chunked upload's folder keeps its declared size and safe name here until the file is whole
TAIL_N = 200
SEARCH_DEFAULT_HOURS = 24
DUP_WINDOW = 20.0  # seconds: an identical send to the same pane inside this is a double submit
MOD_SEND_MAX = 16_000      # characters a message may have to go in through the pane's mod (measured to 5 KB; a longer one is pasted as before)
MOD_ENTER_WAIT = 1.5       # seconds the box is watched after the Enter for it to stop holding the message
MOD_ENTER_POLL = 0.15
PREFS_MAX_BYTES = 64 * 1024
PREFS_MAX_GROUPS = 500
PREFS_DEFAULTS = {"scopeOrder": [], "groupOrder": [], "sessionOrder": [], "collapsed": [],
                  "laneOrder": [], "machineOrder": [], "agentsGroup": "", "agentsFolded": [], "showAll": False, "showSleeping": False, "unreadOnly": False, "showTools": False, "v3Advanced": False, "shellHeight": 300, "lang": "en",
                  "displayNames": {}}   # displayNames: signed-in address (lower case) -> the name its header shows; set only by PUT /api/account/name, never by PUT /api/prefs
NAME_MAX = 40       # characters of a display name
PREFS_LISTS = ("scopeOrder", "groupOrder", "sessionOrder", "collapsed", "laneOrder", "machineOrder", "agentsFolded")
PREFS_BOOLS = ("showAll", "showSleeping", "unreadOnly", "showTools", "v3Advanced")
PREFS_AGENT_GROUPS = ("", "status", "lane", "role", "project")   # how the Agents list is grouped ("" is the plain list); the page's AGENT_GROUPS (static/shared.js)
PREFS_LANGS = ("en", "ko")        # the interface languages (static/i18n.js); English is the default
SHELL_HEIGHT_RANGE = (120, 4000)   # px, the Shell drawer's height on a wide screen; the page keeps it inside the window
SSE_RETRY_MS = 1000           # EventSource reconnect delay after the stream drops (a restart)
LIVE_EVERY = 0.7              # seconds between two captures of a pane that runs a `!` command (the stream's "live" event: one tick of its 0.75 s loop)
LIVE_LOOK_EVERY = 2.0         # ... when none was seen running: a look at the pane for one (Claude Code 2.1.312 does not record it in the transcript)
GRACEFUL_SHUTDOWN_S = 8       # longest send (paste, wait for the image chips, Enter) finishes; streams end at once
KEEP_ALIVE_S = 180             # idle connections: longer than a proxy keeps one (Caddy 120 s), so it closes first
SD_LISTEN_FDS_START = 3       # systemd socket activation passes the listening socket as fd 3
TAKE_BACK_UNCONFIRMED = "taken back into the input line, which could not be confirmed; nothing was sent again; check the terminal"
TAKE_BACK_UNREAD = ("the terminal's input line could not be read whole after the take-back; nothing was sent again and the line was left as it is; "
                    "check the terminal")
TAKE_BACK_STILL_THERE = ("this was taken back, but it may still be in the terminal's input line, which could not be read whole and was left "
                         "as it is; Enter there would send it, and no new message goes in until that line is empty; check the terminal")
TAKE_BACK_STRAY = ("this was in the terminal's input line after the take-back and is none of the messages taken back; it was not sent; "
                   "check it, then Edit to send it")
# characters of one message: the outbox keeps no more, and the owner types no more from another machine
TEXT_MAX = 200_000
BOX_MAX = 20_000     # the pane's input text that Replace names back, between machines
