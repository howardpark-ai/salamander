"""Which client a message of the owner's was sent from: PC web, mobile web or the Android app, and the app's version.

The server reads it from the request's User-Agent (the Android app's WebView user agent ends in ` salaapp/<versionName>`, static/v3.js reads the same token) and,
when the page sends it (header X-Sala-Build, the `sala-web-version` the page was loaded with), the web build. `client_from_user_agent` is pure.

The result is told to the session in one line after the owner's message,
`<system-reminder>sent from: Android app 0.5.2; msg 41</system-reminder>` (`stamp`; `msg` is the number of the chat store line that holds the message, left out
when there is none): the hook that stores the terminal's copy reads it (`ref_of`) to choose among lines with the same words. The transcript shows a system-reminder to the model and the chat page,
the chat record and the search cut it from the text (transcript.REMINDER_RE), and `unstamp` takes it off where sala compares texts (outbox.norm_text, outbox.public).
Only the owner's own typed messages are stamped (outbox_post, outbox_edit): never a slash command or a `!` command, which the line would break, and never
a message of a peer. No IP, cookie or token is read here.
"""

from __future__ import annotations

import re

UA_MAX = 200                       # the User-Agent kept with the record, cut here
KINDS = ("pc-web", "mobile-web", "android-app", "unknown")
_APP = re.compile(r"\bsalaapp/([0-9][0-9A-Za-z.\-+]*)")          # the same pattern as static/v3.js appVersion
_BUILD = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+\-]{0,39}")
STAMP_RE = re.compile(r"(?:\n\n)?<system-reminder>sent from: [^<>\n]{1,160}</system-reminder>\s*\Z")
_REF_RE = re.compile(r"; msg ([0-9]{1,15})</system-reminder>\s*\Z")
# the first match wins: Edge, Opera and the iOS wrappers carry "Chrome" or "Safari" too
_BROWSERS = (("Edg", re.compile(r"\bEdg(?:e|A|iOS)?/")), ("Opera", re.compile(r"\bOPR/|\bOPiOS/")), ("Firefox", re.compile(r"\b(?:Firefox|FxiOS)/")),
             ("Chrome", re.compile(r"\b(?:Chrome|CriOS)/")), ("Safari", re.compile(r"\bSafari/")))
_OSES = (("Android", "Android"), ("iPhone", "iOS"), ("iPad", "iOS"), ("Windows", "Windows"), ("CrOS", "ChromeOS"), ("Mac OS X", "macOS"), ("Linux", "Linux"))


def _short_ua(ua: object) -> str:
    return "".join(c if c.isprintable() else " " for c in str(ua or ""))[:UA_MAX].strip()


def is_app(ua: object) -> bool:
    """Whether the User-Agent is the Android app's: the whole text, however long."""
    return bool(_APP.search(str(ua or "")))


def client_from_user_agent(ua: object, web_build: object = None) -> dict:
    """{kind, app_version, label, ua[, web_build]} for a User-Agent. kind: android-app (the `salaapp/<version>` token), mobile-web (an Android, iPhone or iPad browser),
    pc-web (any other browser) or unknown (empty, or no browser's name in it). `label` is short English text ("Android app 0.5.2", "mobile web (Chrome, Android)",
    "PC web (Chrome, Windows)", "unknown client"); a valid `web_build` is added to it (", web build X"). `ua` is kept cut to UA_MAX characters."""
    text = _short_ua(ua)
    build = web_build.strip() if isinstance(web_build, str) and _BUILD.fullmatch(web_build.strip()) else None
    app = _APP.search(text)
    os_name = next((n for key, n in _OSES if key in text), "")
    browser = next((n for n, rx in _BROWSERS if rx.search(text)), "")
    if app:
        kind, version = "android-app", app.group(1)[:24]
        label = f"Android app {version}"
    else:
        version = None
        if not browser and "Mozilla/" not in text:
            kind, label = "unknown", "unknown client"
        elif os_name in ("Android", "iOS") or "Mobile" in text:
            kind, label = "mobile-web", "mobile web"
        else:
            kind, label = "pc-web", "PC web"
        if kind != "unknown" and (browser or os_name):
            label += f" ({', '.join(x for x in (browser, os_name) if x)})"
    if build:
        label += f", web build {build}"
    out = {"kind": kind, "app_version": version, "label": label, "ua": text}
    if build:
        out["web_build"] = build
    return out


def stamp(text: str, client: dict | None, ref: int | None = None) -> str:
    """`text` with the line that tells the session where it was sent from, after it. An empty text, a slash command and a `!` command are returned as they are
    (a line after them would change what they do), and so is any text from an `unknown` client (nothing is said that is not known); a line already there is replaced. `ref`: the number of the chat store line that holds `text`."""
    plain = unstamp(text)
    head = plain.lstrip()
    if not client or client.get("kind") in (None, "unknown") or not client.get("label") or not head or head[0] in "/!":
        return text
    number = "" if ref is None else f"; msg {ref}"
    return f"{plain}\n\n<system-reminder>sent from: {client['label']}{number}</system-reminder>"


def ref_of(text: str) -> int | None:
    """The chat store line's number in the stamp that ends `text`, else None. Only a stamp at the very end counts: one quoted among the words names nothing."""
    found = STAMP_RE.search(text) if "<system-reminder>" in text else None
    number = _REF_RE.search(found.group()) if found else None
    return int(number.group(1)) if number else None


def unstamp(text: str) -> str:
    """`text` without the line `stamp` puts after it (a text with no "<system-reminder>" in it has none: the pattern is not run on it)."""
    return STAMP_RE.sub("", text) if isinstance(text, str) and "<system-reminder>" in text else text
