#!/usr/bin/env python3
"""contrib/login-card.py — the login card (docs/stuck-question-recovery.md, *A login card*). Standard library only; run as
`python3 -I -S login-card.py <mode> …` by lib/logincard.sh (the watch's tick: `step`) and by sala-web (`show`, `open`, `code`, `rearm`).

A pane that shows Claude Code's sign-in screen waits for something only the owner can do. This keeps one card per session in
$SALA_STATE_DIR/logincards/<hash>.json (folder 0700, file 0600; never in the repo, never on the board): the card's state, its
expiry, and the one-use link until it is handed out. sala-web draws the card with ONE big button; the link is shown to the signed-in
owner on sala's own page and nowhere else.

  step <session> <pane> [--lane-ok 1|0] [--hold]   the watch's tick for one pane. Prints one status word (never the link) and exits
           0 when the pane is in the sign-in flow (the stuck-question path leaves it alone), 1 when it is not. Words: raised (a new
           card), waiting, expired, typed (the code is in, waiting for the CLI), method (the login-method screen, option 1 chosen),
           method-skip (that screen on a lane that is not a subscription: nothing done), done (the pane left the screen: card marked
           done, and the pane resumed), held (someone is at the pane: nothing done), moot (left the screen with the link never used),
           pending (left the screen, the prompt is not back yet), none.
  show <session>                                   the card as sala-web draws it, JSON, never with the link: {"card": null} or {"card": {...}}.
  open <session> <pane>                            hands the link out ONCE (stdout) and wipes it from the file. Exit 3 + a word: off, none,
           used, expired, stale (the pane shows another link now).
  code <session> <pane>                            the code the owner pasted is on stdin; it is typed into the pane once (a tmux buffer, so it is
           never on a command line) and discarded: never stored, never printed. Exit 3 + a word: off, none, notopened, expired, gone.
  rearm <session> <pane>                           a new card (a new expiry) for a card that expired, when the pane still shows the sign-in screen.

Settings: SALA_LOGIN_CARD (on/off; off unless set: every mode but `show` refuses, and `show` says no card), SALA_LOGIN_TTL (seconds a link
lives, default 900), SALA_LOGIN_RESUME_TEXT (what is typed into the pane once the sign-in is done; empty = nothing is typed), SALA_STATE_DIR,
SALA_TMUX_SOCKET (a socket path, as lib/common.sh) or SALA_WEB_TMUX_SOCKET (a socket name, as sala-web)."""
import fcntl, hashlib, json, os, re, secrets, subprocess, sys, time

URL_PHRASE = "Browser didn't open? Use the URL below to sign in"
PASTE_PHRASE = "Paste code here if prompted"
METHOD_PHRASE = "Select login method:"
HOSTS = ("claude.ai", "claude.com", "anthropic.com")   # a sign-in link on any other host is page text, never offered
TAIL = 14               # the sign-in screen is the pane's last lines; the same words quoted higher up are not it
LINK_MAX = 2000
CODE_RE = re.compile(r"[\x21-\x7e]{6,512}")   # a pasted code: printable, no blank, no control character
DONE_KEEP = 300         # seconds a finished card stays on the page
TYPED_WAIT = 90         # seconds after the code went in that the screen may still show the sign-in page before the card says so
RESUME_WINDOW = 600     # seconds sala keeps trying to resume a pane someone was attached to
DEFAULT_RESUME = "Sign-in is done. Please continue where you left off."


def on():
    return os.environ.get("SALA_LOGIN_CARD", "off").lower() in ("1", "on", "yes", "true")


def ttl():
    try:
        return max(int(os.environ.get("SALA_LOGIN_TTL", "900")), 30)
    except ValueError:
        return 900


def state_dir():
    base = os.environ.get("SALA_STATE_DIR") or os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state"), "salamander")
    return os.path.join(base, "logincards")


def tmux(*args, stdin=None, check=False):
    cmd = ["tmux"]
    if os.environ.get("SALA_TMUX_SOCKET"):
        cmd += ["-S", os.environ["SALA_TMUX_SOCKET"]]
    elif os.environ.get("SALA_WEB_TMUX_SOCKET"):
        cmd += ["-L", os.environ["SALA_WEB_TMUX_SOCKET"]]
    try:
        return subprocess.run(cmd + list(args), input=stdin, capture_output=True, timeout=15, check=check)
    except (OSError, subprocess.SubprocessError):
        return None


def capture(pane):
    """The pane's screen with a wrapped line joined to one (capture-pane -J), so a link a narrow pane wrapped comes back whole."""
    r = tmux("capture-pane", "-p", "-J", "-t", pane)
    return r.stdout.decode("utf-8", "replace") if r is not None and r.returncode == 0 else ""


def lines_of(screen):
    return [l.replace("\xa0", " ").rstrip() for l in screen.split("\n")]


def classify(screen):
    """→ (kind, link): kind is "url" (the sign-in URL screen), "method" (the login-method screen), "" (neither); link the one-line https
    link of the URL screen, or "". Keyed on the screen's own phrases, in the last TAIL non-blank lines."""
    nb = [l for l in lines_of(screen) if l.strip()][-TAIL:]
    at = [i for i, l in enumerate(nb) if URL_PHRASE in l]
    paste = any(PASTE_PHRASE in l for l in nb)
    if at or paste:
        link = ""
        for l in (nb[at[-1] + 1:] if at else []):
            t = l.strip().strip("│┃").strip()
            if t.startswith("https://") and " " not in t:
                link = t
                break
            if PASTE_PHRASE in l:
                break
        return "url", link if link_ok(link) else ""
    if any(METHOD_PHRASE in l for l in nb):
        return "method", ""
    return "", ""


def link_ok(link):
    m = re.fullmatch(r"https://([A-Za-z0-9.-]+)(?::443)?/[^\s\x00-\x1f\x7f]*", link or "")
    if not m or len(link) > LINK_MAX:
        return False
    h = m.group(1).lower()
    return any(h == d or h.endswith("." + d) for d in HOSTS)


def prompt_back(screen):
    """The composer is on the screen again: a ❯ line near the tail that is no numbered row."""
    nb = [l.strip().strip("│┃").strip() for l in lines_of(screen) if l.strip()][-8:]
    return any(re.match(r"❯(\s|$)", l) and not re.match(r"❯\s*\d+\.", l) for l in nb)


# ---- the store --------------------------------------------------------------------------------------------------------------------

class Store:
    def __init__(self):
        self.dir = state_dir()
        os.makedirs(self.dir, mode=0o700, exist_ok=True)
        os.chmod(self.dir, 0o700)
        self.lock = os.open(os.path.join(self.dir, ".lock"), os.O_CREAT | os.O_RDWR, 0o600)
        fcntl.flock(self.lock, fcntl.LOCK_EX)

    def close(self):
        os.close(self.lock)

    def path(self, session):
        return os.path.join(self.dir, hashlib.sha1(session.encode()).hexdigest()[:20] + ".json")

    def get(self, session):
        try:
            with open(self.path(session)) as f:
                r = json.load(f)
            return r if isinstance(r, dict) and r.get("session") == session else None
        except (OSError, ValueError):
            return None

    def put(self, rec):
        p = self.path(rec["session"])
        tmp = p + ".tmp.%d" % os.getpid()
        fd = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(rec, f)
        os.replace(tmp, p)

    def drop(self, session):
        try:
            os.unlink(self.path(session))
        except OSError:
            pass

    def prune(self, now):
        """A record left by a session that is gone: wiped one hour after it could last have mattered."""
        try:
            names = os.listdir(self.dir)
        except OSError:
            return
        for n in names:
            if not n.endswith(".json"):
                continue
            p = os.path.join(self.dir, n)
            try:
                with open(p) as f:
                    r = json.load(f)
                if now > float(r.get("expires", 0)) + 3600 and now > float(r.get("done_at") or 0) + 3600:
                    os.unlink(p)
            except (OSError, ValueError, TypeError):
                try:
                    os.unlink(p)
                except OSError:
                    pass


def new_card(session, pane, link, now):
    return {"v": 1, "id": secrets.token_hex(8), "session": session, "pane": pane, "state": "open", "created": now, "expires": now + ttl(),
            "lh": hashlib.sha256(link.encode()).hexdigest()[:16], "link": link, "resumed": 0}


def lh_of(link):
    return hashlib.sha256(link.encode()).hexdigest()[:16]


def expire_if_due(rec, now):
    """A card past its time loses the link (the file keeps nothing that signs anyone in) and reads `expired`."""
    if rec["state"] in ("open", "opened") and now > rec["expires"]:
        rec["state"] = "expired"; rec["link"] = None
        return True
    return False


def public(rec, now):
    return {"id": rec["id"], "state": rec["state"], "expires_in": max(int(rec["expires"] - now), 0) if rec["state"] in ("open", "opened") else 0}


# ---- modes ------------------------------------------------------------------------------------------------------------------------

def type_text(pane, text):
    """`text` into the pane through a tmux buffer (never a command line), then Enter. 0 when it went."""
    buf = "sala-login-%s" % secrets.token_hex(4)
    try:
        r = tmux("load-buffer", "-b", buf, "-", stdin=text.encode())
        if r is None or r.returncode != 0:
            return 1
        r = tmux("paste-buffer", "-d", "-b", buf, "-t", pane)
        if r is None or r.returncode != 0:
            return 1
        tmux("send-keys", "-t", pane, "Enter")
        return 0
    finally:
        tmux("delete-buffer", "-b", buf)   # a buffer paste-buffer -d did not reach


def mode_step(args):
    sess, pane = args[0], args[1]
    lane_ok = "--lane-ok" in args and args[args.index("--lane-ok") + 1] == "1"
    hold = "--hold" in args
    if not on():
        print("none"); return 1
    now = time.time()
    st = Store()
    try:
        st.prune(now)
        screen = capture(pane)
        kind, link = classify(screen)
        rec = st.get(sess)
        if kind == "method":
            if not lane_ok:
                print("method-skip"); return 1   # a lane that is not a subscription: no key, no card (docs: *A login card*)
            if hold:
                print("held"); return 0
            m = dict(rec or {})
            n = int(m.get("mkeys", 0)) if rec and rec.get("state") == "method" else 0
            if n >= 3:
                print("method"); return 0
            cursor_on_1 = any(re.match(r"\s*[│┃]?\s*❯\s*1\.", l) for l in lines_of(screen))
            tmux("send-keys", "-t", pane, *(["Enter"] if cursor_on_1 else ["-l", "1"]))
            st.put({"v": 1, "session": sess, "pane": pane, "state": "method", "mkeys": n + 1, "expires": now + ttl(), "id": "m", "resumed": 1})
            print("method"); return 0
        if kind == "url":
            if rec and rec.get("state") == "method":
                rec = None
            if not link:
                print("waiting" if rec else "none"); return 0 if rec else 1   # the screen is up, its link not readable (yet)
            if hold and not rec:
                print("held"); return 0
            if rec and rec["state"] == "typed" and now - rec.get("typed_at", now) > TYPED_WAIT:
                rec["state"] = "expired"; rec["link"] = None   # the code went in and the screen did not change: it was not taken
            if rec and rec["lh"] == lh_of(link) and rec["state"] != "done":
                if rec["state"] == "expired" or expire_if_due(rec, now):
                    st.put(rec); print("expired"); return 0
                print({"open": "waiting", "opened": "waiting", "typed": "typed", "expired": "expired"}.get(rec["state"], "waiting")); return 0
            st.put(new_card(sess, pane, link, now))   # no card yet, or a new sign-in link after a try: the old card is replaced
            print("raised"); return 0
        # the pane is not on a sign-in screen
        if not rec:
            print("none"); return 1
        if rec["state"] == "method":
            st.drop(sess); print("none"); return 1
        if rec["state"] == "done":
            if not rec.get("resumed") and now - rec.get("done_at", now) <= RESUME_WINDOW and prompt_back(screen):
                if hold:
                    print("held"); return 1
                resume(rec, pane); st.put(rec); print("done"); return 1
            if now - rec.get("done_at", now) > DONE_KEEP and rec.get("resumed", 1):
                st.drop(sess)
            print("none"); return 1
        if rec["state"] in ("opened", "typed"):
            if not prompt_back(screen):
                print("pending"); return 1
            rec["state"] = "done"; rec["done_at"] = now; rec["link"] = None
            if hold:
                st.put(rec); print("held"); return 1
            resume(rec, pane); st.put(rec); print("done"); return 1
        st.drop(sess)   # open or expired and never used: the owner answered in the terminal
        print("moot"); return 1
    finally:
        st.close()


def resume(rec, pane):
    text = os.environ.get("SALA_LOGIN_RESUME_TEXT", DEFAULT_RESUME)
    rec["resumed"] = 1
    if text.strip():
        type_text(pane, text.strip())


def mode_show(args):
    out = {"card": None}
    if on():
        now = time.time()
        st = Store()
        try:
            rec = st.get(args[0])
            if rec and rec["state"] != "method":
                if rec["state"] == "typed" and now - rec.get("typed_at", now) > TYPED_WAIT and classify(capture(rec.get("pane", "")))[0] == "url":
                    rec["state"] = "expired"; rec["link"] = None; st.put(rec)
                if expire_if_due(rec, now):
                    st.put(rec)
                if rec["state"] == "done" and now - rec.get("done_at", now) > DONE_KEEP:
                    rec = None
                if rec:
                    out = {"card": public(rec, now)}
        finally:
            st.close()
    print(json.dumps(out))
    return 0


def fail(word):
    print(word); return 3


def mode_open(args):
    if not on():
        return fail("off")
    sess, pane = args[0], args[1]
    now = time.time()
    st = Store()
    try:
        rec = st.get(sess)
        if not rec or rec["state"] in ("method", "done"):
            return fail("none")
        if expire_if_due(rec, now):
            st.put(rec); return fail("expired")
        if rec["state"] != "open" or not rec.get("link"):
            return fail("expired" if rec["state"] == "expired" else "used")
        kind, link = classify(capture(pane))
        if kind != "url" or lh_of(link) != rec["lh"] or link != rec["link"]:
            return fail("stale")   # the pane shows another screen or another link than the card was made for
        link = rec["link"]
        rec["state"] = "opened"; rec["link"] = None; rec["opened_at"] = now   # one use: the link leaves the file before it leaves this process
        st.put(rec)
        sys.stdout.write(link + "\n")
        return 0
    finally:
        st.close()


def mode_code(args):
    if not on():
        return fail("off")
    sess, pane = args[0], args[1]
    code = sys.stdin.read().strip()
    if not CODE_RE.fullmatch(code):
        return fail("badcode")
    now = time.time()
    st = Store()
    try:
        rec = st.get(sess)
        if not rec or rec["state"] in ("method", "done"):
            return fail("none")
        if expire_if_due(rec, now):
            st.put(rec); return fail("expired")
        if rec["state"] != "opened":
            return fail("notopened")
        if classify(capture(pane))[0] != "url":
            return fail("gone")   # the pane is no longer on the sign-in screen: nothing is typed
        if type_text(pane, code) != 0:
            return fail("gone")
        rec["state"] = "typed"; rec["typed_at"] = now
        st.put(rec)
        print("typed")
        return 0
    finally:
        code = ""
        st.close()


def mode_rearm(args):
    if not on():
        return fail("off")
    sess, pane = args[0], args[1]
    now = time.time()
    st = Store()
    try:
        rec = st.get(sess)
        if rec:
            expire_if_due(rec, now)
        if not rec or rec["state"] not in ("expired", "opened"):
            return fail("none")   # only a card that ran out of time, or one whose link was handed out and may not have arrived, is renewed; a card still holding its link is not
        kind, link = classify(capture(pane))
        if kind != "url" or not link:
            return fail("gone")
        st.put(new_card(sess, pane, link, now))
        print("raised")
        return 0
    finally:
        st.close()


MODES = {"step": (mode_step, 2), "show": (mode_show, 1), "open": (mode_open, 2), "code": (mode_code, 2), "rearm": (mode_rearm, 2)}

if __name__ == "__main__":
    m = sys.argv[1] if len(sys.argv) > 1 else ""
    if m not in MODES or len(sys.argv) - 2 < MODES[m][1]:
        print(__doc__, file=sys.stderr)
        sys.exit(2)
    sys.exit(MODES[m][0](sys.argv[2:]))
