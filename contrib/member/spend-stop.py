#!/usr/bin/env python3
"""contrib/member/spend-stop.py: the daily model-spend stop of a --node member VM (README.md, "A daily spend stop").

Claude Code runs it as a hook. It adds up what this user's transcripts say was spent since the day started, at list price (lib/jobwall.py's
table), and at the limit, or when it cannot tell, refuses the next model use with a reason and logs a line. Under the limit it says nothing.

It guards against a runaway session, and is no wall: a session with administrator rights, or one that edits the settings, gets around it,
and usage that leaves no transcript is not counted.

  spend-stop.py --usd N --day-start HH:MM+HH:MM      (the hook's JSON on stdin)
"""
import argparse
import datetime
import fcntl
import glob
import json
import os
import sys

sys.dont_write_bytecode = True   # nothing new in the checkout
sys.path.append(os.path.join(os.path.dirname(os.path.realpath(__file__)), os.pardir, os.pardir, "lib"))


def day_start(boundary, now):
    """The moment the day holding NOW began, for BOUNDARY 'HH:MM+HH:MM' (a time of day and its offset from UTC)."""
    at = datetime.datetime.strptime(boundary, "%H:%M%z")
    local = now.astimezone(at.tzinfo)
    start = local.replace(hour=at.hour, minute=at.minute, second=0, microsecond=0)
    return start if start <= local else start - datetime.timedelta(days=1)


def state_dir():
    base = os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state")
    return os.path.join(base, "salamander")


def projects():
    """Every transcripts folder of this user: the default one, each other config folder beside it, and CLAUDE_CONFIG_DIR's."""
    tops = glob.glob(os.path.join(os.path.expanduser("~"), ".claude*"))
    tops.append(os.environ.get("CLAUDE_CONFIG_DIR") or "")
    found = {os.path.realpath(os.path.join(t, "projects")) for t in tops if t}
    return sorted(p for p in found if os.path.isdir(p))


def count(state, start):
    """Read into STATE what each transcript gained since the last call. Only whole lines are read: one still being written waits."""
    import jobwall

    def stop(error):
        if not isinstance(error, FileNotFoundError):
            raise error

    for top in projects():
        for folder, _, names in os.walk(top, onerror=stop):
            for path in [os.path.join(folder, n) for n in names if n.endswith(".jsonl")]:
                try:
                    st = os.stat(path)
                    at = state["offsets"].get(path, 0)
                    if st.st_mtime < start or st.st_size == at:
                        continue
                    with open(path, "rb") as f:
                        at = at if at < st.st_size else 0   # rewritten shorter: read it again, a reply counts once by its id
                        f.seek(at)
                        for line in f:
                            if not line.endswith(b"\n"):
                                break
                            at += len(line)
                            if b'"usage"' not in line:
                                continue
                            try:
                                jobwall.count_line(state["replies"], line.decode(), start, path)
                            except Exception as e:   # the line is passed, and the day it was read stays unknown
                                state["unread"] = "a usage line of %s was not read (%s)" % (path, type(e).__name__)
                        state["offsets"][path] = at
                except FileNotFoundError:
                    continue


def spent_today(boundary, now):
    """(US dollars at list price since the day started, why that is not the whole of it or None)."""
    import jobwall

    start = day_start(boundary, now)
    folder = state_dir()
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "model-spend.json")
    with open(path + ".lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            with open(path, encoding="utf-8") as f:
                state = json.load(f)
            if state["boundary"] != boundary:
                state = None
        except (FileNotFoundError, ValueError, KeyError, TypeError):
            state = None   # counted again from the transcripts
        if state is None:
            state = {"boundary": boundary, "day": "", "offsets": {}, "replies": {}, "unread": None}
        if state["day"] != start.isoformat():
            state.update(day=start.isoformat(), replies={}, unread=None)
        count(state, start.timestamp())
        with open(path + ".new", "w", encoding="utf-8") as f:
            json.dump(state, f)
        os.replace(path + ".new", path)
    return jobwall.cost(state["replies"]), state["unread"]


def answer(event, reason):
    """What the hook of EVENT prints to stop further model use."""
    if event in ("UserPromptSubmit", "PreCompact"):   # nothing has been sent yet: refuse it
        return {"decision": "block", "reason": reason}
    out = {"continue": False, "stopReason": reason}   # ends the turn before the next model call
    if event == "PreToolUse":
        out["hookSpecificOutput"] = {"hookEventName": event, "permissionDecision": "deny", "permissionDecisionReason": reason}
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--usd", type=float, required=True)
    ap.add_argument("--day-start", required=True)
    args = ap.parse_args(argv)
    now = datetime.datetime.now(datetime.timezone.utc)
    data = {}
    try:
        data = json.load(sys.stdin)
        spent, unread = spent_today(args.day_start, now)
        next_day = day_start(args.day_start, now) + datetime.timedelta(days=1)
        if spent >= args.usd:
            why = "about $%.2f of model use since the day began, and the limit is $%.2f a day" % (spent, args.usd)
        elif unread:
            why = "today's spend cannot be counted: %s" % unread
        else:
            return 0
        reason = "Daily model-spend stop: %s. No more model use here until %s." % (why, next_day.strftime("%Y-%m-%d %H:%M %z"))
    except Exception as e:
        reason = "Daily model-spend stop: today's spend cannot be counted (%s: %s), so no model use. See the README's daily spend stop." % (
            type(e).__name__, " ".join(str(e).split())[:200])
    event = str(data.get("hook_event_name") or "UserPromptSubmit") if isinstance(data, dict) else "UserPromptSubmit"
    try:
        os.makedirs(state_dir(), exist_ok=True)
        with open(os.path.join(state_dir(), "model-spend-stop.log"), "a", encoding="utf-8") as f:
            session = data.get("session_id") if isinstance(data, dict) else None
            f.write("%s %s session=%s %s\n" % (now.isoformat(timespec="seconds"), event, session or "-", reason))
    except OSError as e:
        print("spend stop: the log line was not written: %s" % e, file=sys.stderr)
    print(json.dumps(answer(event, reason)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
