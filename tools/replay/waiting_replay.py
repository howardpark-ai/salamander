#!/usr/bin/env python3
"""Replay stored chat records: per owner message, which send answered it, how long that took and which lookups ran between.

Standard library only. Reads files and writes nothing but its own stdout: no network, no subprocess, no model call.
Prints numbers, times, ids without session names (#seq, t<n>, T<n>, r<n>) and fixed words. It never prints message words, names, paths or tracebacks.
"""

from __future__ import annotations

import argparse
import datetime
import glob
import gzip
import hashlib
import json
import math
import os
import re
import sys
import zlib
from collections import Counter

KST = datetime.timezone(datetime.timedelta(hours=9))
DEFAULT_SINCE = "2026-12-29T14:25+09:00"
WORDS_WINDOW = 6 * 3600      # a transcript line and a store line with the same words are one message within this
SENDER_WINDOW = 12 * 3600    # a stackshot reply with no `re m-` id: the same sender within this is a guess
SEND_KINDS = ("answer", "urgent", "news")
LOOKUP_TYPES = ("agent", "sendmessage", "stackshot-question")
BUCKETS = ((60, "<1m"), (300, "1-5m"), (900, "5-15m"), (3600, "15-60m"), (math.inf, ">=1h"))

# How a line that nobody typed starts (web/src/sala_web/chatstore.py DELIVERED, ENVELOPE; chatturns.py SALA_MARK, CLICK_TAG).
DELIVERED = ("<!-- sala -->", "<task-notification", "Another Claude session sent a message", "<cross-session-message", "[stackshot", "[sala ", "[anchor]",
             "[scheduled-turn]", "<system-reminder>", "# Autonomous loop check", "[write-up check]", "The write-up-check plugin",
             "This session is being continued from a previous conversation", "[Cross-session delivery notice]", "[Cross-session idle notice]",
             "<agent-message ", "<agent-notification", "<teammate-message")
ENVELOPE = re.compile(r"from: \S[^\n]{0,199}\n\s*\[")
CLICK = re.compile(r"^\s*\[open-reply [A-Za-z0-9._:-]{1,128}\]")
COMMAND = re.compile(r"^\s*(?:!|/[A-Za-z][\w:-]*(?:\s|$)|<command-(?:name|message)>|<bash-input>)")
STAMP = re.compile(r"<system-reminder>sent from: [^<>\n]{1,160}?; msg (\d+)</system-reminder>\s*\Z")
REMINDER = re.compile(r"<system-reminder>.*?</system-reminder>", re.S)
PASTED = re.compile(r'</?pasted_content(?:\s+id="[^"]*")?\s*>')
CHIP = re.compile(r"\[Image #\d+\]")
INTERRUPT = re.compile(r"\[Request interrupted by user(?: for tool use)?\]")
PEER_PREFIX = "Another Claude session sent a message:"
FROM_TAG = re.compile(r'<cross-session-message\b[^>]*\bfrom-name="([^"\n]*)"')
FROM_HEAD = re.compile(r"^(?:\[stackshot message\] from|from:) *([A-Za-z0-9][A-Za-z0-9._-]*)", re.M)
RE_ID = re.compile(r"\s·\sre\s(m-[0-9a-f]{8})\s*$")
MSG_ID = re.compile(r"message id (m-[0-9a-f]{8})\b")
AGENT_ID = re.compile(r"\bagentId:\s*([\w-]+)")
AGENT_WAITING = "is waiting on its own background work"
SENT = re.compile(r"^(?:sent|already sent this turn as) (r:[^\n;]+:\d+)", re.M)
CHAT_SEND = re.compile(r"\bchat\s+send\b")
CODE_STRING = re.compile(r'\btext\s*:\s*(?:"(?:[^"\\]|\\.)*"|\'(?:[^\'\\]|\\.)*\'|`(?:[^`\\]|\\.)*`)', re.S)
CODE_TO = re.compile(r'["\']?\bto["\']?\s*:\s*["\']([\w.-]+)["\']')

LIMITS = """what it assumes:
  The owner's messages are the store lines from the user; a transcript line is the same message when its "msg N" stamp names the store line, else (weak) when the
  words are the same within 6 hours. A send belongs to the turn whose chat-send call printed its id, else (weaker) to the turn that was running at its time.
  A turn starts at a typed or delivered line and ends at final text, an interrupt or the store's turn_end line.
  A lookup of a row started after the message was read and before its answer, in the message's turn (in any turn when a promise record ties the two).
  A guess takes the first later answer-kind send that no promise, settled or inferred match used; several rows may guess the same one.
what it cannot know:
  which message a send answers when no promise record marks it (methods inferred and guess);
  whether a SendMessage was a question or a note: every one is counted, and the next line from its recipient is only a guess at the reply;
  lookups made through the shell, scripts, or inside a subagent;
  anything in a transcript that is lost or not on this machine.
"""


class Unparsed:
    def __init__(self):
        self.n = Counter()

    def add(self, reason):
        self.n[reason] += 1


def secs(text):
    """An ISO time as epoch seconds; None when it is none. A time without an offset is KST."""
    try:
        t = datetime.datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None
    return (t if t.tzinfo else t.replace(tzinfo=KST)).timestamp()


def stamp(t):
    return "-" if t is None else datetime.datetime.fromtimestamp(t, KST).isoformat(timespec="seconds")


def dur(a, b):
    return None if a is None or b is None else int(round(b - a))


def shown(v):
    return "-" if v is None else str(v)


def words(text):
    """The words of a message as two records of it can be compared."""
    text = CHIP.sub(" ", PASTED.sub("", REMINDER.sub("", text or "")))
    return " ".join(text.split())


def delivered(text):
    t = (text or "").lstrip()
    return t.startswith(DELIVERED) or t.find("<!-- sala -->", 0, 200) >= 0 or bool(t.startswith("from: ") and ENVELOPE.match(t))


def no_message(text):
    """Delivered, marked, a click or a command: not a message of the owner's."""
    return delivered(text) or bool(CLICK.match(text)) or bool(COMMAND.match(text))


def text_of(content):
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return ""
    return "\n".join(b["text"] for b in content if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str))


def tag(text, name):
    m = re.search(rf"<{name}>(.*?)</{name}>", text, re.S)
    return m.group(1).strip() if m else ""


def json_lines(raw, unparsed, reason):
    for line in raw.split(b"\n"):
        if not line.strip():
            continue
        try:
            d = json.loads(line.decode("utf-8", "replace"))
        except (ValueError, RecursionError):
            unparsed.add(reason)
            continue
        if isinstance(d, dict):
            yield d
        else:
            unparsed.add(reason)


# ── inputs ───────────────────────────────────────────────────────────────────────────────────────────────

def configured_session():
    path = os.environ.get("SALA_CONFIG") or os.path.join(os.path.expanduser("~"), ".config", "salamander", "config")
    found = ""
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            for line in f:
                m = re.match(r"""\s*(?:export\s+)?SALA_CHAT_SESSION=(?:"([^"]*)"|'([^']*)'|([^\s#;]*))""", line)
                if m:
                    found = next((g for g in m.groups() if g is not None), "")
    except OSError:
        pass
    return found


class Registry:
    def __init__(self, state, unparsed):
        rows = {}
        try:
            with open(os.path.join(state, "sessions.json"), encoding="utf-8") as f:
                rows = json.load(f)["sessions"]
            rows = [r for r in rows.values() if isinstance(r, dict) and isinstance(r.get("id"), str)]
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
            unparsed.add("registry unreadable: " + type(e).__name__)
            rows = []
        self.rows = rows

    @staticmethod
    def refs(row):
        ts = [t.get("id") for t in row.get("transcripts") or [] if isinstance(t, dict)]
        return [v for v in (row["id"], row.get("name"), *(row.get("aliases") or []), *ts) if isinstance(v, str) and v]

    def find(self, ref):
        order = sorted(self.rows, key=lambda r: (r.get("state") == "retired", r.get("name") != ref, r.get("created") or ""))
        return next((r for r in order if ref in self.refs(r)), None)

    def canon(self, ref):
        """One key for a session, whatever it was called by."""
        row = self.find(ref) or next((r for r in self.rows if str(r.get("name", "")).lower() == ref.lower()), None)
        return row["id"] if row else ref.lower()


def stem_of(name):
    if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", name):
        return name
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", name)[:40]
    return "~%s-%s" % (safe, hashlib.sha256(name.encode("utf-8", "replace")).hexdigest()[:16])


def read_store(state, stems, unparsed):
    """The session's store lines, live and rolled, one per id."""
    folder = os.path.join(state, "chat-record", "store")
    out = {}
    for stem in stems:
        rolled = glob.glob(os.path.join(glob.escape(folder), glob.escape(stem) + ".*.jsonl.gz"))
        tail = re.compile(re.escape(stem) + r"\.\d{4}-\d\d-\d\d\.(\d+)\.jsonl\.gz")
        files = sorted(((int(m.group(1)), p) for p in rolled if (m := tail.fullmatch(os.path.basename(p)))))
        for path in [p for _, p in files] + [os.path.join(folder, stem + ".jsonl")]:
            try:
                with (gzip.open if path.endswith(".gz") else open)(path, "rb") as f:
                    raw = f.read()
            except FileNotFoundError:
                continue
            except (OSError, EOFError, zlib.error) as e:
                unparsed.add("store file unreadable: " + type(e).__name__)
                continue
            for d in json_lines(raw, unparsed, "store line not json"):
                if isinstance(d.get("id"), str) and isinstance(d.get("ts"), (int, float)) and isinstance(d.get("seq"), int):
                    out.setdefault(d["id"], d)
                else:
                    unparsed.add("store line without id, seq or time")
    if not out:
        unparsed.add("no store lines")
    return sorted(out.values(), key=lambda d: (d["ts"], d["seq"]))


def read_promises(state, stems, names, unparsed):
    out = []
    for path in sorted(glob.glob(os.path.join(glob.escape(state), "chat-record", "promises", "*.json"))):
        try:
            with open(path, encoding="utf-8") as f:
                r = json.load(f)
            if (r.get("sid") in stems or r.get("session") in names) and r.get("state") != "void" and isinstance(r.get("id"), str):
                out.append(r)
        except (OSError, ValueError, AttributeError, TypeError) as e:
            unparsed.add("promise record unreadable: " + type(e).__name__)
    return out


def read_drawn(state, names, unparsed):
    """{message id: when the chat page first reported it drawn}."""
    out = {}
    for name in ("chat-rendered.kept", "chat-rendered.log.1", "chat-rendered.log"):
        try:
            with open(os.path.join(state, name), encoding="utf-8", errors="replace") as f:
                for line in f:
                    cols = line.rstrip("\n").split("\t")
                    t = secs(cols[0]) if len(cols) >= 3 else None
                    if t is None:
                        unparsed.add("drawn line not in the format")
                    elif cols[1] in names:
                        out[cols[2]] = min(t, out.get(cols[2], t))
        except FileNotFoundError:
            continue
        except OSError as e:
            unparsed.add("drawn log unreadable: " + type(e).__name__)
    return out


def read_transcripts(projects, row, unparsed):
    """The lines of the session's conversations, each once, a line taken into a running turn stamped with the time it was read."""
    lines, seen, removed = [], set(), {}
    for t in (row or {}).get("transcripts") or []:
        tid = t.get("id") if isinstance(t, dict) else None
        if not isinstance(tid, str):
            continue
        hits = glob.glob(os.path.join(glob.escape(projects), "*", glob.escape(tid) + ".jsonl"))
        try:
            if not hits:
                raise FileNotFoundError
            with open(max(hits, key=os.path.getmtime), "rb") as f:
                raw = f.read()
        except OSError as e:
            unparsed.add("transcript missing or unreadable: " + type(e).__name__)
            continue
        for d in json_lines(raw, unparsed, "transcript line not json"):
            if d.get("type") == "queue-operation":
                if d.get("operation") == "remove" and d.get("reason") == "absorbed_mid_turn" and d.get("deliveryId"):
                    removed[str(d["deliveryId"])] = secs(d.get("timestamp"))
                continue
            if d.get("uuid") in seen or d.get("isSidechain") or d.get("isCompactSummary") or d.get("isVisibleInTranscriptOnly"):
                continue
            if d.get("uuid"):
                seen.add(d["uuid"])
            lines.append(d)
    out = []
    for n, d in enumerate(lines):
        ts = secs(d.get("timestamp"))
        if ts is None:
            if d.get("type") in ("user", "assistant", "attachment"):
                unparsed.add("transcript line without time")
            continue
        a = d.get("attachment")
        if isinstance(a, dict) and a.get("type") == "queued_command":
            ts = removed.get(str(a.get("delivery_id"))) or ts
        out.append((ts, n, d))
    return out


# ── turns, calls and messages ────────────────────────────────────────────────────────────────────────────

def input_line(d):
    """(kind, text) of a user or queued_command line: human, delivered, interrupt, feedback, or (None, "")."""
    if d.get("type") == "attachment":
        a = d.get("attachment")
        if not isinstance(a, dict) or a.get("type") != "queued_command":
            return None, ""
        content, origin, meta = a.get("prompt"), a.get("origin"), a.get("isMeta")
        if origin is None and a.get("commandMode") == "task-notification":
            origin = {"kind": "task-notification"}
    else:
        msg = d.get("message")
        content, origin, meta = msg.get("content") if isinstance(msg, dict) else None, d.get("origin"), d.get("isMeta")
    text = text_of(content).strip()
    if not text:
        return None, ""
    kind = origin.get("kind") if isinstance(origin, dict) else None
    if kind is None and INTERRUPT.fullmatch(text):
        return "interrupt", text
    if text.startswith("Stop hook feedback:"):
        return "feedback", text
    if kind == "human" and not meta:
        return ("delivered" if text.startswith("<!-- sala -->") else "human"), text
    if kind is None and (meta or (COMMAND.match(text) or text.startswith("<local-command"))):
        return None, ""
    return "delivered", text


def code_has_field(code, field):
    return re.search(r'["\']?\b%s\b["\']?\s*:(?!\s*(?:false|null|""|\'\'))' % re.escape(field), CODE_STRING.sub("text:0", code)) is not None


def lookup_of(name, inp, opts):
    """(type, recipient) when this tool call is a lookup, else None."""
    if name in ("Agent", "Task"):
        return "agent", None
    if name == "SendMessage":
        to = next((inp[k] for k in opts.to_field.split(",") if isinstance(inp.get(k), str) and inp[k]), None)
        return "sendmessage", to
    code = inp.get("code")
    if isinstance(code, str) and "stackshot_message" in code:
        if not code_has_field(code, opts.question_field):
            return None
        m = CODE_TO.search(CODE_STRING.sub("text:0", code))
        return "stackshot-question", m.group(1) if m else None
    if name == "mcp__stackshot__message" or "stackshot_message" in name:
        if not inp.get(opts.question_field):
            return None
        to = inp.get("to")
        return "stackshot-question", to if isinstance(to, str) and to else None
    return None


class Turn:
    def __init__(self, n, start):
        self.n, self.start, self.end, self.open = n, start, None, True


def replay(transcript, store, registry, opts):
    """Walk the transcript lines and the store's turn_end lines in time order: (turns, typed human lines, lookups, {send id: turn})."""
    events = [(ts, 0, n, d) for ts, n, d in transcript]
    events += [(d["ts"] / 1000, 1, n, None) for n, d in enumerate(store) if d.get("kind") == "turn_end"]
    events.sort(key=lambda e: e[:3])
    turns, typed, lookups, sent_in, bash_sends, by_call = [], [], [], {}, {}, {}
    cur = None

    def close(ts):
        if cur is not None and cur.open:
            cur.open, cur.end = False, ts

    def opened(ts):
        nonlocal cur
        if cur is None or not cur.open:
            cur = Turn(len(turns) + 1, ts)
            turns.append(cur)

    def finish(lk, ts, status, by):
        if lk["end"] is None:
            lk["end"], lk["status"], lk["by"] = ts, status, by

    for ts, source, _, d in events:
        if source == 1:
            close(ts)
            continue
        msg = d.get("message") if isinstance(d.get("message"), dict) else {}
        content = msg.get("content")
        if d.get("type") == "assistant":
            if d.get("isMeta") or msg.get("model") == "<synthetic>":
                continue
            for b in content if isinstance(content, list) else []:
                if not isinstance(b, dict) or b.get("type") != "tool_use":
                    continue
                if cur is None:
                    opened(ts)
                cur.open, cur.end = True, None
                name, inp, cid = str(b.get("name") or ""), b.get("input") if isinstance(b.get("input"), dict) else {}, str(b.get("id") or "")
                if name == "Bash" and CHAT_SEND.search(str(inp.get("command") or "")):
                    bash_sends[cid] = cur
                found = lookup_of(name, inp, opts)
                if found:
                    lk = {"type": found[0], "to": registry.canon(found[1]) if found[1] else None, "call": cid, "turn": cur, "start": ts,
                          "end": None, "status": None, "by": None, "ids": [], "task": None, "background": inp.get("run_in_background") in (True, "true")}
                    lookups.append(lk)
                    by_call[cid] = lk
            stop = msg.get("stop_reason")
            if stop not in (None, "tool_use") and text_of(content).strip():
                close(ts)
            continue
        if d.get("type") not in ("user", "attachment"):
            continue
        results = [b for b in content if isinstance(b, dict) and b.get("type") == "tool_result"] if isinstance(content, list) else []
        if results:
            for b in results:
                cid, body = str(b.get("tool_use_id") or ""), text_of(b.get("content"))
                if cid in bash_sends:
                    for sid in SENT.findall(body):
                        sent_in.setdefault(sid, bash_sends[cid])
                lk = by_call.get(cid)
                if lk is None:
                    continue
                if lk["type"] == "agent":
                    m = AGENT_ID.search(body)
                    if m and (lk["background"] or "Async agent launched" in body):
                        lk["background"], lk["task"] = True, m.group(1)
                    if b.get("is_error"):
                        finish(lk, ts, "failed", "result")
                    elif not lk["background"]:
                        finish(lk, ts, "completed", "result")
                elif b.get("is_error"):
                    finish(lk, ts, "failed", "result")
                else:
                    lk["ids"] = list(dict.fromkeys(MSG_ID.findall(body)))
            continue
        kind, text = input_line(d)
        if kind == "interrupt":
            close(ts)
        elif kind == "feedback":
            if cur is not None:
                cur.open, cur.end = True, None
        elif kind == "human":
            opened(ts)
            a = d.get("attachment") if d.get("type") == "attachment" else None
            typed.append({"text": text, "read": ts, "sent": secs(d.get("timestamp")) or ts, "queued": isinstance(a, dict), "turn": cur,
                          "uuid": d.get("uuid") or ""})
        elif kind == "delivered":
            opened(ts)
            if "<task-notification" in text:
                task, ident = tag(text, "task-id"), tag(text, "tool-use-id")
                lk = by_call.get(ident)
                how = "tool-use-id"
                if lk is None and task:
                    lk, how = next((x for x in lookups if x["task"] == task), None), "task-id"
                if lk is not None and lk["type"] == "agent" and AGENT_WAITING not in tag(text, "summary"):
                    status = tag(text, "status")
                    finish(lk, ts, status if status in ("completed", "failed", "killed") else "unknown", how)
            else:
                reply(lookups, registry, text, ts)
    return turns, typed, lookups, sent_in


def reply(lookups, registry, text, ts):
    """Tie a line another session sent to the lookup it answers: by the `re m-` id of its header, else (a guess) by its sender."""
    body = text[len(PEER_PREFIX):].strip() if text.startswith(PEER_PREFIX) else text
    for line in body.split("\n")[:4]:
        m = RE_ID.search(line)
        if m:
            for lk in lookups:
                if m.group(1) in lk["ids"] and lk["end"] is None:
                    lk["end"], lk["status"], lk["by"] = ts, "replied", "re-id"
                    return
            return
    m = FROM_TAG.search(body) or FROM_HEAD.search("\n".join(body.split("\n")[:3]))
    if not m:
        return
    who = registry.canon(m.group(1).strip())
    for lk in lookups:
        if lk["type"] == "agent" or lk["end"] is not None or lk["to"] != who or lk["start"] > ts:
            continue
        if lk["type"] == "stackshot-question" and ts - lk["start"] > SENDER_WINDOW:
            continue
        lk["end"], lk["status"], lk["by"] = ts, "replied", "sender-guess"
        return


def owner_messages(store, typed, unparsed):
    voided = {d.get("ref") for d in store if d.get("kind") == "void"}
    out = []
    for d in store:
        body = d.get("body") if isinstance(d.get("body"), str) else ""
        if d.get("from") != "user" or d.get("kind", "text") != "text" or d.get("status", "ok") != "ok" or d["id"] in voided:
            continue
        if no_message(body) or not (body.strip() or d.get("uploads")):
            continue
        out.append({"label": "#%d" % d["seq"], "id": d["id"], "seq": d["seq"], "sent": d["ts"] / 1000, "read": None, "turn": None, "uuid": None,
                    "source": "store", "pairing": "unpaired", "body": body, "uploads": d.get("uploads") or []})
    by_seq = {m["seq"]: m for m in out}
    left = []

    def pair(m, t, how):
        m.update(read=t["read"], turn=t["turn"], uuid=t["uuid"], pairing=how)

    for t in typed:
        number = STAMP.search(PASTED.sub("", t["text"]).strip())      # a paste arrives inside tags, the stamp inside them too
        plain = REMINDER.sub("", t["text"]).strip()
        if no_message(PASTED.sub("", plain).strip()) and not (number and int(number.group(1)) in by_seq):
            continue
        m = by_seq.get(int(number.group(1))) if number else None
        if m is None:
            left.append((t, number))
        elif m["pairing"] == "unpaired":
            pair(m, t, "number")
        else:
            unparsed.add("message typed again with a number already paired")
    extra = 0
    for t, _ in left:
        def same(m, t=t):
            said = t["text"]
            for u in m["uploads"]:
                if isinstance(u, dict) and u.get("path"):
                    said = said.replace(str(u["path"]), " ")
            return words(said) == words(m["body"])
        near = [m for m in out if m["pairing"] == "unpaired" and m["source"] == "store" and abs(t["read"] - m["sent"]) <= WORDS_WINDOW and same(m)]
        if near:
            pair(min(near, key=lambda m: abs(t["sent"] - m["sent"])), t, "words-weak")
            continue
        extra += 1
        out.append({"label": "t%d" % extra, "id": None, "seq": None, "sent": t["sent"], "read": t["read"], "turn": t["turn"], "uuid": t["uuid"],
                    "source": "transcript", "pairing": "transcript-only", "body": "", "uploads": []})
    out.sort(key=lambda m: m["sent"])
    return out


def sends_of(store, sent_in, turns):
    voided = {d.get("ref") for d in store if d.get("kind") == "void"}
    out = []
    for d in store:
        if d.get("src") != "send" or d.get("kind", "text") != "text" or d.get("status", "ok") != "ok" or d["id"] in voided:
            continue
        ts = d["ts"] / 1000
        turn, tie = sent_in.get(d["id"]), "result"
        if turn is None:
            tie = "time"
            turn = next((t for i, t in reversed(list(enumerate(turns))) if t.start <= ts
                         and (t.end is None or ts <= t.end) and (i + 1 == len(turns) or ts < turns[i + 1].start)), None)
        out.append({"id": d["id"], "label": "#%d" % d["seq"], "ts": ts, "kind": d.get("send") if d.get("send") in SEND_KINDS else "other",
                    "interim": d.get("label") == "pre-answer", "kept": [k for k in d.get("kept") or [] if isinstance(k, str)], "turn": turn, "tie": tie})
    return out


# ── matching ─────────────────────────────────────────────────────────────────────────────────────────────

def mine(record, m):
    asked = record.get("asked") if isinstance(record.get("asked"), dict) else {}
    return bool((m["id"] and asked.get("id") == m["id"]) or (m["uuid"] and asked.get("mid") == m["uuid"]))


def by_promise(m, promises, sends):
    chain = {r["id"] for r in promises if mine(r, m)}
    while True:
        more = {r["id"] for r in promises if chain & set(r.get("after") or [])}
        more |= {s["id"] for s in sends if s["interim"] and chain & set(s["kept"])}
        if more <= chain:
            break
        chain |= more
    return next((s for s in sends if not s["interim"] and chain & set(s["kept"]) and s["ts"] >= m["sent"]), None)


def match(messages, sends, promises, store, transcript):
    """Set each message's answer: (method, label, time, id of the line)."""
    known = {d["id"]: (d["ts"] / 1000, "#%d" % d["seq"]) for d in store}
    spoken = {d.get("uuid"): (ts, "transcript") for ts, _, d in transcript if d.get("uuid")}
    claimed = set()
    for m in messages:
        m["answer"] = None
        after = m["read"] if m["read"] is not None else m["sent"]
        s = by_promise(m, promises, sends)
        if s:
            m["answer"] = ("promise", s["label"], s["ts"], s["id"], s["tie"])
        if not m["answer"]:
            for r in promises:
                by = r.get("closed_by")
                hit = (known.get(by) or spoken.get(by)) if mine(r, m) and r.get("why") == "settled" and isinstance(by, str) else None
                if hit:
                    m["answer"] = ("settled", hit[1], hit[0], by, None)
                    break
        if not m["answer"] and m["turn"] is not None:
            s = next((s for s in sends if s["turn"] is m["turn"] and not s["interim"] and s["ts"] >= after), None)
            if s:
                m["answer"] = ("inferred", s["label"], s["ts"], s["id"], s["tie"])
        if m["answer"]:
            claimed.add(m["answer"][3])
    for m in messages:
        if m["answer"]:
            continue
        after = m["turn"].end if m["turn"] is not None and m["turn"].end is not None else m["read"] if m["read"] is not None else m["sent"]
        s = next((s for s in sends if s["kind"] == "answer" and not s["interim"] and s["ts"] >= after and s["id"] not in claimed), None)
        if s:
            m["answer"] = ("guess", s["label"], s["ts"], s["id"], s["tie"])


def rows_of(messages, sends, lookups, drawn):
    for m in messages:
        read = m["read"] if m["read"] is not None else m["sent"]
        method, label, at, sid, tie = m["answer"] or ("unmatched", "-", None, None, None)
        turn = m["turn"]
        in_turn = next((s for s in sends if turn is not None and s["turn"] is turn and s["ts"] >= read), None)
        first = in_turn or next((s for s in sends if s["id"] == sid), None)
        end = at if at is not None else turn.end if turn is not None and turn.end is not None else math.inf
        chained = method in ("promise", "settled")
        mine_ = [k for k in lookups if read <= k["start"] <= end and (chained or (turn is not None and k["turn"] is turn))]
        running = None if first is None else sum(1 for k in mine_ if k["start"] < first["ts"] and (k["end"] is None or k["end"] > first["ts"]))
        m.update(method=method, answer_label=label, at=at, tie=tie, delay=dur(m["sent"], at), drawn=dur(m["sent"], drawn.get(sid)) if sid else None,
                 first=first, lookups=mine_, running=running, group=None)


def groups_of(messages, sends):
    """Turns where several messages were read before one send."""
    out = []
    for s in sends:
        if s["turn"] is None:
            continue
        before = max((x["ts"] for x in sends if x["turn"] is s["turn"] and x["ts"] < s["ts"]), default=-math.inf)
        got = [m for m in messages if m["turn"] is s["turn"] and m["read"] is not None and before < m["read"] <= s["ts"]]
        if len(got) > 1:
            out.append((s["turn"], s, got))
    return out


# ── output ───────────────────────────────────────────────────────────────────────────────────────────────

def line(*cols):
    print("\t".join(shown(c) for c in cols))


def stats(name, values):
    v = sorted(values)
    if not v:
        line("SUMMARY", name, "n=0")
        return
    mid = v[len(v) // 2] if len(v) % 2 else (v[len(v) // 2 - 1] + v[len(v) // 2]) / 2
    counts = Counter(next(label for top, label in BUCKETS if x < top) for x in v)
    line("SUMMARY", name, "n=%d" % len(v), "median=%g" % mid, "p90=%d" % v[math.ceil(0.9 * len(v)) - 1], "max=%d" % v[-1],
         "mean=%.1f" % (sum(v) / len(v)), *("%s=%d" % (label, counts[label]) for _, label in BUCKETS))


def reasons(m):
    out = []
    if m["method"] in ("unmatched", "guess"):
        out.append(m["method"])
    if m["pairing"] == "words-weak":
        out.append("weak-pairing")
    if m["pairing"] == "transcript-only":
        out.append("transcript-only")
    if m["turn"] is None:
        out.append("no-turn")
    if m["tie"] == "time" and m["method"] in ("inferred", "guess"):
        out.append("send-tied-by-time")
    if any(k["by"] == "sender-guess" for k in m["lookups"]):
        out.append("reply-guessed")
    return out


def report(messages, sends, lookups, groups, unparsed, since, until):
    def within(t):
        return t >= since and (until is None or t <= until)

    rows = [m for m in messages if within(m["sent"])]
    shown_groups = [g for g in groups if any(within(m["sent"]) for m in g[2])]
    for n, (_, _, got) in enumerate(shown_groups, 1):
        for m in got:
            m["group"] = m["group"] or "G%d" % n
    print("#ROW id sent read source pairing turn first_send answer method time delay_s drawn_delay_s lookups running_at_first_send group")
    for m in rows:
        f = m["first"]
        line("ROW", m["label"], stamp(m["sent"]), stamp(m["read"]), m["source"], m["pairing"], "T%d" % m["turn"].n if m["turn"] else None,
             "%s%s:%d" % (f["kind"], "+interim" if f["interim"] else "", dur(m["sent"], f["ts"])) if f else None, m["answer_label"], m["method"],
             stamp(m["at"]), m["delay"], m["drawn"], ",".join(k["call"] for k in m["lookups"]) or None, m["running"], m["group"])
    used = [k for k in lookups if within(k["start"]) or any(k in m["lookups"] for m in rows)]
    alias = {}
    print("#LOOKUP type call turn start reply duration_s status matched_by recipient message_ids")
    for k in used:
        who = alias.setdefault(k["to"], "r%d" % (len(alias) + 1)) if k["to"] else None
        line("LOOKUP", k["type"], k["call"], "T%d" % k["turn"].n, stamp(k["start"]), stamp(k["end"]), dur(k["start"], k["end"]),
             k["status"] or ("running" if k["type"] == "agent" else "no-reply"), k["by"], who, ",".join(k["ids"]) or None)
    print("#GROUP group turn send messages@read")
    for n, (turn, s, got) in enumerate(shown_groups, 1):
        line("GROUP", "G%d" % n, "T%d" % turn.n, s["label"], ",".join("%s@%s" % (m["label"], stamp(m["read"])) for m in got))
    kinds = Counter((s["kind"], s["interim"]) for s in sends if within(s["ts"]))
    line("SUMMARY", "sends", "total=%d" % sum(kinds.values()), *("%s%s=%d" % (k, "+interim" if i else "", n) for (k, i), n in sorted(kinds.items())))
    for key in ("method", "pairing"):
        counts = Counter(m[key] for m in rows)
        line("SUMMARY", "rows-by-" + key, "total=%d" % len(rows), *("%s=%d" % kv for kv in sorted(counts.items())))
    timed = [m for m in rows if m["delay"] is not None]
    stats("delay-all", [m["delay"] for m in timed])
    stats("delay-with-running-lookups", [m["delay"] for m in timed if m["running"]])
    stats("delay-without-running-lookups", [m["delay"] for m in timed if not m["running"]])
    stats("delay-without-guesses", [m["delay"] for m in timed if m["method"] != "guess"])
    line("SUMMARY", "unmatched=%d" % sum(m["method"] == "unmatched" for m in rows),
         "uncertain=%d" % sum(m["method"] == "guess" or m["pairing"] == "words-weak" for m in rows))
    for kind in LOOKUP_TYPES:
        of = [k for k in used if k["type"] == kind]
        replied = sum(k["end"] is not None and k["status"] != "failed" for k in of)
        line("SUMMARY", "lookups", kind, "total=%d" % len(of), "replied=%d" % replied, "not-replied=%d" % (len(of) - replied))
    print("#UNPARSED reason count")
    for reason, n in sorted(unparsed.n.items()):
        line("UNPARSED", reason, n)
    print("#HAND id time reasons")
    for m in rows:
        why = reasons(m)
        if why:
            line("HAND", m["label"], stamp(m["sent"]), ",".join(why))


class Parser(argparse.ArgumentParser):
    def error(self, message):      # argparse's own message repeats the arguments, which may hold a name or a path
        print("error: bad arguments (see --help)", file=sys.stderr)
        raise SystemExit(2)


def arguments(argv):
    p = Parser(prog="waiting_replay.py", description="Count the waiting list over stored chat records. Read only.", epilog=LIMITS,
               formatter_class=argparse.RawDescriptionHelpFormatter, allow_abbrev=False)
    p.add_argument("state", nargs="?", help="sala's state folder (default: SALA_STATE_DIR, else salamander under the XDG state folder)")
    p.add_argument("session", nargs="?", help="the chat session (default: SALA_CHAT_SESSION, else the salamander config file)")
    p.add_argument("--since", default=DEFAULT_SINCE, help="owner messages sent from this time (default %(default)s)")
    p.add_argument("--until", help="and up to this time")
    p.add_argument("--to-field", default="to,recipient", help="SendMessage input fields that name the recipient (default %(default)s)")
    p.add_argument("--question-field", default="question", help="the stackshot message field that makes it a question (default %(default)s)")
    return p.parse_args(argv)


def run(opts):
    since, until = secs(opts.since), secs(opts.until) if opts.until else None
    if since is None or (opts.until and until is None):
        print("error: --since and --until take an ISO time", file=sys.stderr)
        return 2
    state = opts.state or os.environ.get("SALA_STATE_DIR") or os.path.join(
        os.environ.get("XDG_STATE_HOME") or os.path.join(os.path.expanduser("~"), ".local", "state"), "salamander")
    session = opts.session or os.environ.get("SALA_CHAT_SESSION") or configured_session()
    if not session or "/" in session:
        print("error: no usable chat session (argument, SALA_CHAT_SESSION or the config file)", file=sys.stderr)
        return 2
    if not os.path.isdir(state):
        print("error: the state folder is not there", file=sys.stderr)
        return 1
    projects = os.environ.get("SALA_PROJECTS") or os.path.join(os.path.expanduser("~"), ".claude", "projects")
    unparsed = Unparsed()
    registry = Registry(state, unparsed)
    row = registry.find(session)
    if row is None:
        unparsed.add("session not in the registry: no transcripts")
    names = [session] if row is None else [row.get("name") or session]
    if row is not None:
        others = {v for r in registry.rows if r is not row for v in (r.get("name"), *(r.get("aliases") or []))}
        names += [a for a in row.get("aliases") or [] if isinstance(a, str) and a not in others]
    stems = list(dict.fromkeys(([row["id"]] if row else []) + [stem_of(n) for n in names]))
    store = read_store(state, stems, unparsed)
    transcript = read_transcripts(projects, row, unparsed)
    promises = read_promises(state, stems, names, unparsed)
    turns, typed, lookups, sent_in = replay(transcript, store, registry, opts)
    messages = owner_messages(store, typed, unparsed)
    sends = sends_of(store, sent_in, turns)
    match(messages, sends, promises, store, transcript)
    rows_of(messages, sends, lookups, read_drawn(state, set(names), unparsed))
    report(messages, sends, lookups, groups_of(messages, sends), unparsed, since, until)
    return 0


def main(argv=None):
    try:
        return run(arguments(sys.argv[1:] if argv is None else argv))
    except SystemExit:
        raise
    except BaseException as e:      # noqa: B036 - a traceback would print paths and record words: the type alone
        try:
            print("error: " + type(e).__name__, file=sys.stderr)
        except OSError:
            pass
        return 1


if __name__ == "__main__":
    sys.exit(main())
