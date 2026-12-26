#!/usr/bin/env python3
"""Merge the Claude Code settings sala needs (the ones ../../install.sh asks a person to add) into the given settings.json.
Keeps what is there; a second run changes nothing. A file that is not a JSON object stops it, untouched."""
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


def main(path):
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except FileNotFoundError:
        d = {}
    if not isinstance(d, dict):
        raise SystemExit("member install: %s is not a JSON object" % path)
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
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".new"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(d, f, indent=2)
        f.write("\n")
    os.replace(tmp, path)


if __name__ == "__main__":
    main(sys.argv[1])
