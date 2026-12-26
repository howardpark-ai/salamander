#!/usr/bin/env bash
# The page contract (docs/page-bridge.md): a text match between that page and the web code, at the spots listed here.
# It catches a change on one side only to: the user agent pattern in static/v3.js and clientkind.py and the token in static/address.js;
# the bridge's name at each use listed below; the call text; the push key order and words; the answer's field names, type word and
# `blocked`; the subscription fields webpush.py reads; the update bridge's method names, the state fields read and the update words.
# It does not catch what the code does with them (waits, length limits, rounding, the order messages are sent in, how an answer is
# handled), a new use of a bridge under another name, or the other readers of the user agent. Behavior is for the tests in web/tests.
# It reads files only: nothing is written, no process is started beyond python3.
# Usage: bash tests/pagebridge.sh   (exit 0 = pass; seconds)
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd)
. "$ROOT/tests/lib.sh"

python3 -I - "$ROOT" <<'PY' || fail=1
import json, pathlib, re, sys

root = pathlib.Path(sys.argv[1])
web = root / "web/src/sala_web"
doc = (root / "docs/page-bridge.md").read_text()
v3, bar, push, app, address, kind, webpush = (
    (web / p).read_text() for p in ("static/v3.js", "static/v3-bar.js", "static/v3-push.js", "static/app.js", "static/address.js", "clientkind.py", "webpush.py"))
failed = False


def check(label, ok, seen=""):
    global failed
    failed = failed or not ok
    print(f"  ok   {label}" if ok else f"  FAIL {label}: {seen}")


def section(title):
    return doc.split(f"\n{title}\n", 1)[1].split("\n#", 1)[0]


def block(title):
    return section(title).split("```json\n", 1)[1].split("\n```", 1)[0].splitlines()


def words(title, start):
    return re.findall(r"`([^`]+)`", next(l for l in section(title).splitlines() if l.startswith(start)))


token = section("## The user agent token")
pattern = re.search(r"with `(\\b[^`]+)`", token).group(1)
check("the user agent pattern is v3.js's", f"/{pattern}/.exec(" in v3, pattern)
check("the user agent pattern is clientkind.py's", 're.compile(r"' + pattern.replace(r"\/", "/") + '")' in kind, pattern)
name = re.search(r"adds ` (\w+)/<version>`", token).group(1)
check("address.js looks for the token", rf"/\b{name}\/|" in address, name)
check("the token is the pattern's", pattern.startswith(rf"\b{name}\/"), name)

# the two bridge names are the doc's headings; every use in the code is listed here, so renaming any one of them fails
page, update = re.findall(r"(?m)^## `window\.(\w+)`$", doc)
for file, text, uses in (
        ("v3-bar.js", bar, (f"if (window.{page}) {{", f"window.{page}.postMessage(")),
        ("v3-push.js", push, (f"const app = window.{page};",)),
        ("app.js", app, (f"!!window.{page}) && !!shell.open", f"(narrow() || window.{page}) || !isShellLink(a)")),
        ("v3.js", v3, (f"const b = window.{update};",))):
    missing = [u for u in uses if u not in text]
    check(f"{file} uses the bridge by the doc's name", not missing, missing)

calls = [json.loads(line) for line in block("### Page to app")]
sent = re.findall(r"postMessage\('([^']*)'\)", bar)
check("the call message is the bar's", sent == [block("### Page to app")[0]], sent)
shape = re.search(r"app\.postMessage\(JSON\.stringify\(\{ type: \"(\w+)\", do: what, id, \.\.\.more \}\)\)", push)
check("the push messages are written as type, do, id, then more",
      bool(shape) and all(list(c)[:3] == ["type", "do", "id"] and c["type"] == shape.group(1) for c in calls[1:]), calls[1:])
asked = set(re.findall(r'\bask\("(\w+)"', push))
check("the push words are the ones asked", asked == {c["do"] for c in calls[1:]}, sorted(asked))
more = set(re.findall(r'\bask\("on", \{ (\w+):', push))
check("`on` alone carries the doc's extra key", [sorted(set(c) - {"type", "do", "id"}) for c in calls[1:]] == [[], sorted(more), []], sorted(more))

answer = json.loads(block("### App to page")[0])
read = set(re.findall(r"\breply\.(\w+)", push)) | set(re.findall(r'\(await ask\("status"\)\)\.(\w+)', push))
check("the answer's fields are the ones the page reads", read == set(answer), sorted(read))
check("the page listens on onmessage", "app.onmessage = " in push)
kinds = re.findall(r'reply\.type === "(\w+)"', push)
check("the answer's type word is the doc's", kinds == [answer["type"]], kinds)
sub = answer["subscription"]
check("the page drops a subscription by its endpoint", "subscription.endpoint" in push and "endpoint" in sub)
server = set(re.findall(r'doc(?:\["keys"\])?\.get\("(endpoint|keys|p256dh|auth)"\)', webpush))
check("the subscription's fields are the ones the server reads", server == set(sub) | set(sub["keys"]), sorted(server))
errors = re.findall(r'reply\.error === "(\w+)"', push)
check("the error word is the doc's", bool(errors) and all(f"`{w}`" in section("### App to page") for w in errors), errors)

title = f"## `window.{update}`"
methods = set(re.findall(r"(?m)^\| `(\w+)\(\)`", section(title)))
called = set(re.findall(r"\bb\.(\w+)\(\)", v3))
check("the update bridge's methods are the ones called", called == methods, sorted(called))
fields = set(re.findall(r"\bs\.(\w+)", v3.split("function readState()", 1)[1].split("function sideOpen()", 1)[0]))
listed = set(json.loads(block(title)[0]))
check("the state's fields are the ones read", fields == listed, sorted(fields))
busy = re.findall(r'"(\w+)"', re.search(r"const BUSY = \[(.*?)\];", v3).group(1))
rest = re.findall(r'"(\w+)"', re.search(r"const KNOWN = BUSY\.concat\(\[(.*?)\]\);", v3).group(1))
states = words(title, "- `update`")[1:]
check("the update words are the ones the page knows", sorted(states) == sorted(busy + rest), sorted(busy + rest))

sys.exit(1 if failed else 0)
PY

[ "$fail" = 0 ] && echo "pagebridge: pass" || echo "pagebridge: FAIL"
exit $fail
