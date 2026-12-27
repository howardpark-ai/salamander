#!/usr/bin/env python3
"""Merge the Claude Code settings sala needs (the ones ../../install.sh asks a person to add) into the given settings.json.
Keeps what is there; a second run changes nothing. A file that is not a JSON object stops it, untouched.

  settings.py FILE                         sala's hooks; a daily spend stop that is there stays
  settings.py FILE USD DAY-START SCRIPT    and the daily spend stop (spend-stop.py), replacing the one there
  settings.py FILE off                     and no daily spend stop
  settings.py --first-run CLAUDE.JSON DIR  marks Claude Code's onboarding done and DIR trusted, in ~/.claude.json"""
import json
import os
import sys

BIN = "~/.local/bin/salamander"
HOOKS = (  # event, matcher (None = the event takes none), subcommand
    ("SessionStart", None, "snapshot"),
    ("UserPromptSubmit", None, "hook prompt"),
    ("PreToolUse", "Bash|Agent|Task|Monitor", "hook pre-tool"),
    ("PostToolUse", "*", "hook post-tool"),
    ("PostToolUse", "SendFeedback", "feedback mark"),
    ("Stop", "*", "hook stop"),
    ("Stop", "*", "feedback stop"),
    ("SubagentStop", "*", "hook subagent-stop"),
)
STOP_SCRIPT = "/contrib/member/spend-stop.py "
# every point where a next model call can still be refused (spend-stop.py)
STOP_EVENTS = ("UserPromptSubmit", "PreToolUse", "PostToolBatch", "PreCompact", "Stop", "SubagentStop")


def spend_stop(hooks, args):
    """Take the spend stop's hooks out, and for ARGS (usd, day start, script) put them in again."""
    for event, groups in list(hooks.items()):
        for g in groups:
            g["hooks"] = [h for h in g.get("hooks", []) if STOP_SCRIPT not in h.get("command", "")]
        hooks[event] = [g for g in groups if g["hooks"]]
        if not hooks[event]:
            del hooks[event]
    if args == ["off"]:
        return
    usd, start, script = args
    for event in STOP_EVENTS:
        hook = {"type": "command", "command": "python3 -I %s --usd %s --day-start %s" % (script, usd, start), "timeout": 30}
        if not event.endswith("Stop"):
            hook["onFailure"] = "block"   # a hook that times out or breaks refuses too
        hooks.setdefault(event, []).append({"hooks": [hook]})


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            text = f.read()
        d = json.loads(text) if text.strip() else {}
    except FileNotFoundError:
        d = {}
    except ValueError as err:
        raise SystemExit("member install: %s is not valid JSON: left untouched, fix or remove it and run this again" % path) from err
    if not isinstance(d, dict):
        raise SystemExit("member install: %s is not a JSON object" % path)
    return d


def save(path, d, mode=0o666):   # mode: of the new file, before the umask
    tmp = path + ".new"
    with open(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode), "w", encoding="utf-8") as f:
        json.dump(d, f, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def first_run(path, folder):
    d = load(path)
    d["hasCompletedOnboarding"] = True
    d.setdefault("theme", "dark")
    d.setdefault("projects", {}).setdefault(os.path.realpath(folder), {})["hasTrustDialogAccepted"] = True
    save(path, d, 0o600)


def main(path, *stop):
    d = load(path)
    d["feedbackDrafts"] = "quiet"
    d["feedbackSurveyRate"] = 0
    hooks = d.setdefault("hooks", {})
    for event, matcher, sub in HOOKS:
        command = "%s %s" % (BIN, sub)
        groups = hooks.setdefault(event, [])
        if any(h.get("command") == command for g in groups for h in g.get("hooks", [])):
            continue
        group = {"hooks": [{"type": "command", "command": command}]}
        if matcher:
            group["matcher"] = matcher
        groups.append(group)
    if stop:
        spend_stop(hooks, list(stop))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    save(path, d)


if __name__ == "__main__":
    if sys.argv[1] == "--first-run":
        first_run(*sys.argv[2:])
    else:
        main(*sys.argv[1:])
