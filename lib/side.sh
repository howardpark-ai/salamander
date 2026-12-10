# lib/side.sh — a side session's write-up gate (quick side conversations; docs/side-sessions.md).
#
#   salamander side done [--name NAME] [--item NAME#N (or board#N)] [--item-updated EPOCH|ISO] [--summary FILE|TEXT|-] [--summary-to NAME|projects/SLUG] [--dry-run]
#
# Run by the side session itself (spawn --side made it; common.sh, THE SIDE SESSIONS), before its conversation ends. It records a marker,
# $SALA_STATE_DIR/side/<name>.done, ONLY when the write-up is in place, and `retire` of a side session is refused without it
# (lib/retire.sh; --skip-writeup the one bypass). All of these must hold; every check is run and every failure said, so one call tells what is missing:
#   1. THE ITEM CHANGED since the session started. A script cannot read an arbitrary item from stackshot: its client lists an item only under
#      the sessions that own it or are named in its needs, with `updated` (epoch). So the item is looked for under the agents the session was
#      started with (--agents, the origin, the summary's receiver), and its `updated` must be later than the session's start. When none of
#      them lists it (the session is not named on the item), the session reads the item through its stackshot connector and confirms with
#      --item-updated <the `updated` it saw, epoch or ISO time>; that confirmation is taken as the item's word. No item on the record (a fork
#      without --item): the check is skipped, and said so.
#   2. THE PROJECT PAGE has a timeline line from the session: `- **YYYY-MM-DD** | <name> — …`, dated on or after the day it started, in
#      the brain mirror ($SALA_BRAIN_DIR; the coordinator commits every put to it at once, so a put shows there). Where the
#      mirror is not on this box (or SALA_BRAIN_DIR is not set), or has no such line, or holds a pointer page (a `type: redirect` / `redirect_to:` page, or one whose first heading is `# moved`: the page moved to stackshot's brain), the page's last-change time from stackshot's client (`get page-ts`) after the start counts, said as the
#      weaker proof it is. No project on the record (a fork of an agent with none): skipped, and said so.
#   3. THE SUMMARY reached the origin agent (a fork) or the project's contact (a start about an item; its front agent, else its board's front agent, else its lead): the full write-up stays on the item and
#      the page (checks 1 and 2 proved it); sala sends only a POINTER to the receiver, once all the other checks hold, through stackshot's
#      client message, and records that it did, so a repeat of `side done` never sends it again. To an agent (a *-main, another front agent, a
#      background agent) the pointer is ONE line sent with --fyi and NO `[for <owner>]` mark, at most 200 characters before the sender label the
#      client adds: `[side done] <name> finished its conversation with <owner>[, <item> (<page>)]: <first line of the summary, cut with an
#      ellipsis to fit>`. The reference is never cut, only the excerpt: a long page key leaves less room, and a reference over 200 alone is sent whole with no
#      excerpt (said); a fork with neither item nor page says `no item or page (full text: sala sessions transcript <name>)` instead. An --fyi is held for the receiver's next turn and starts none (the mark is what starts a turn). stackshot cuts the held
#      line at 260 characters, label included, and says so (`… cut to 260 characters in the held line`: that text, not the number, is logged; exit stays 0). It refuses an --fyi to a front agent whose hook cannot fetch
#      held lines (a cloud session, a box behind on its checkout, no turn in 30 days; exit 1, nothing delivered): then side done NEVER falls
#      back to the marked form (the summary asks nothing), logs the output to salamander-side.log, prints a ⚠ line saying the pointer was not
#      delivered and that the write-up stands on the item and the page, writes the marker anyway and exits 0 (a front agent that cannot hold
#      lines must not block a wrap-up for ever), and does not record the send. --summary-to NAME sends to another agent the same way.
#      --summary-to projects/SLUG (or a key in another page dir) sends the FULL body to the project (the router rules it), plain, no --fyi, never
#      marked; a failed send there leaves no marker. Without a summary and none sent before: this check fails.
# --dry-run runs the checks and sends and writes nothing. A marker already there: said, exit 0. Exit 0 the marker is there, 1 something is missing.
# The commands (stackshot's client, one per knob, so the tests stub them): SALA_SIDE_ITEMS_CMD <agent> · SALA_SIDE_PAGE_TS_CMD <page key> ·
# SALA_SIDE_MSG_CMD <to> - --sender <name> [--fyi] (the text on stdin); empty = the check or the send is not possible and fails with that said.

stackshot_prog_r _SIDE_CLIENT "${SALA_STACKSHOT_DIR-}" client   # the client under the stackshot checkout: its package path, else the root path of an older checkout (lib/stackshot-path.sh)
: "${SALA_SIDE_ITEMS_CMD=${SALA_STACKSHOT_DIR:+python3 $_SIDE_CLIENT get items}}"        # → the agent's open items as JSON ({"items": [{"shown": "board#N", "updated": epoch, …}]})
: "${SALA_SIDE_PAGE_TS_CMD=${SALA_STACKSHOT_DIR:+python3 $_SIDE_CLIENT get page-ts}}"    # → {"key": …, "ts": epoch} (the fallback when the brain mirror is not here)
: "${SALA_SIDE_MSG_CMD=${SALA_STACKSHOT_DIR:+python3 $_SIDE_CLIENT message}}"            # → delivers the message; exit 0 delivered
: "${SALA_BRAIN_DIR:=}"                                                      # the brain mirror (read only here); empty (the default) = none on this box
: "${SALA_SIDE_TIMEOUT:=30}"                                                  # seconds for each of those commands but the message's
: "${SALA_SIDE_MSG_TIMEOUT:=150}"                                             # the message is delivered before the server answers (client.py: up to 130 s)

usage="usage: salamander side done [--name NAME] [--item NAME#N (or board#N)] [--item-updated EPOCH|ISO] [--summary FILE|TEXT|-] [--summary-to NAME|projects/SLUG] [--dry-run]"
sub="${1:-}"; [ -n "$sub" ] || die "$usage"
[ "$sub" = done ] || die "unknown side command '$sub' — $usage"
shift
NAME=""; ITEM=""; ITEM_UPDATED=""; SUMMARY=""; SUMMARY_SET=0; SUMMARY_TO=""; DRY=0
while [ $# -gt 0 ]; do case "$1" in
    --name) NAME="${2:-}"; shift 2 || die "--name needs the side session's name" ;;
    --item) ITEM="${2:-}"; shift 2 || die "--item needs NAME#N (or board#N)" ;;
    --item-updated) ITEM_UPDATED="${2:-}"; shift 2 || die "--item-updated needs an epoch or an ISO time" ;;
    --summary) SUMMARY="${2-}"; SUMMARY_SET=1; shift 2 || die "--summary needs a file, text, or - for stdin" ;;
    --summary-to) SUMMARY_TO="${2:-}"; shift 2 || die "--summary-to needs an agent's session name or projects/<slug>" ;;
    --dry-run) DRY=1; shift ;;
    *) die "unknown option: $1 — $usage" ;;
esac; done

if [ -z "$NAME" ]; then   # the caller's own session: the tmux session of its pane
    [ -n "${TMUX_PANE:-}" ] && NAME=$(tmux display -p -t "$TMUX_PANE" '#{session_name}' 2>/dev/null)
    [ -n "$NAME" ] || die "which session? run it from the side session's own pane, or pass --name NAME"
fi
side_is "$NAME" || die "'$NAME' is not a side session: no record at $(side_file "$NAME") (spawn --side writes it)"
[ -z "$ITEM" ] || item_id_ok "$ITEM" || die "--item takes a board item id as shown (<board name>#N such as ops#9023 or board#N, sN, board-tmp-box#N), not '$ITEM'"
case "$SUMMARY_TO" in   # a session name, or a project's key (<dir>/<slug>, e.g. projects/demo): /-separated parts of letters, digits . _ -
    *[!A-Za-z0-9._/-]*|-*|/*|*/|*//*|*..*) die "--summary-to needs an agent's session name or a project key (<dir>/<slug>, e.g. projects/demo), not '$SUMMARY_TO'";;
esac
if [ -f "$(side_done_file "$NAME")" ]; then
    echo "✅ '$NAME': the write-up marker is there already ($(head -1 "$(side_done_file "$NAME")")); retire it when ${SALA_OWNER_NAME} says: sala op retire $NAME --from <you> --words \"<${SALA_OWNER_NAME}'s words>\""
    exit 0
fi

STARTED=$(side_val "$NAME" started); STARTED="${STARTED:-0}"
[ -n "$ITEM" ] || ITEM=$(side_val "$NAME" item)
PROJECT=$(side_val "$NAME" project); ORIGIN=$(side_val "$NAME" origin); AGENTS=$(side_val "$NAME" agents)
[ -n "$SUMMARY_TO" ] || SUMMARY_TO=$(side_val "$NAME" summary_to)
SENT_TO=$(side_val "$NAME" summary_sent_to)
run_cmd() {  # <seconds> <command string> <args…> → the command's stdout, its status (the string word-split as the spawn's ask command is)
    local t="$1" c="$2"; shift 2
    timeout --kill-after=5 "$t" sh -c "$c \"\$@\"" side-cmd "$@" </dev/null 2>/dev/null
}

# a time as epoch seconds: a number, or an ISO 8601 time (a trailing Z or an offset; no zone = UTC)
to_epoch() {
    python3 - "$1" <<'PY' 2>/dev/null
import datetime, sys
v = sys.argv[1].strip()
try:
    print(int(float(v)))
except ValueError:
    d = datetime.datetime.fromisoformat(v.replace("Z", "+00:00"))
    if d.tzinfo is None: d = d.replace(tzinfo=datetime.timezone.utc)
    print(int(d.timestamp()))
PY
}
item_updated() {  # <item> → 0 with ITEM_UPD its `updated` (epoch): --item-updated, else the first agent whose open items list it; 1 with ITEM_WHY
    local a ep out seen=" " list
    ITEM_UPD=""; ITEM_WHY=""
    if [ -n "$ITEM_UPDATED" ]; then
        ep=$(to_epoch "$ITEM_UPDATED") && [ -n "$ep" ] || { ITEM_WHY="--item-updated '$ITEM_UPDATED' is neither an epoch nor an ISO time"; return 1; }
        ITEM_UPD="$ep"; return 0
    fi
    [ -n "$SALA_SIDE_ITEMS_CMD" ] || { ITEM_WHY="SALA_SIDE_ITEMS_CMD is empty: no way to read $1 from a script; pass --item-updated"; return 1; }
    list="$(tr ',' ' ' <<< "$AGENTS") $ORIGIN $SUMMARY_TO"
    for a in $list; do
        case "$seen" in *" $a "*) continue;; esac; seen="$seen$a "
        out=$(run_cmd "$SALA_SIDE_TIMEOUT" "$SALA_SIDE_ITEMS_CMD" "$a") || continue
        ep=$(python3 -c 'import json, sys
try:
    items = json.load(sys.stdin)["items"]
except Exception:
    sys.exit(1)
for it in items:
    if isinstance(it, dict) and it.get("shown") == sys.argv[1] and it.get("updated"):
        print(int(float(it["updated"]))); sys.exit(0)
sys.exit(1)' "$1" <<< "$out" 2>/dev/null) && [ -n "$ep" ] && { ITEM_UPD="$ep"; return 0; }
    done
    ITEM_WHY="stackshot's client lists an item only under its owner and the sessions named in its needs, and none of $(tr -s ' ' <<< "$list" | sed 's/^ //; s/ $//; s/ /, /g') lists $1 (it may be closed): read $1 with the stackshot connector and pass the time it shows as --item-updated <epoch or ISO time>"
    return 1
}
page_ts_proof() {  # <page key> <the mirror's state, for a failure> <the same, for the proof> → 0 with the weaker proof (stackshot's last change of the page is after the start); 1 with the why
    local out ts
    [ -n "$SALA_SIDE_PAGE_TS_CMD" ] || { echo "$2 and SALA_SIDE_PAGE_TS_CMD is empty: the page cannot be looked at"; return 1; }
    out=$(run_cmd "$SALA_SIDE_TIMEOUT" "$SALA_SIDE_PAGE_TS_CMD" "$1") \
        && ts=$(python3 -c 'import json,sys; print(int(json.loads(sys.stdin.read()).get("ts") or 0))' <<< "$out" 2>/dev/null) \
        || { echo "$2 and stackshot's client could not give the page's last change"; return 1; }
    if [ "${ts:-0}" -gt "$STARTED" ]; then echo "$1 changed at $(local_human "$ts") ($3: the page's last change from stackshot is the weaker proof of a timeline line)"; return 0; fi
    echo "$1 has not changed since the session started ($(local_human "$STARTED")): add a timeline line with source $NAME; if you just wrote one, stackshot's time can trail a write by up to 5 minutes, so check again in a few minutes"; return 1
}
page_line() {  # <page key> → 0 when a timeline line from this session is on the page (stdout: the proof); 1 with the why
    local f="" since out mirror rc
    [ -n "$SALA_BRAIN_DIR" ] && f="$SALA_BRAIN_DIR/$1.md"
    mirror="the brain mirror ${SALA_BRAIN_DIR:-(SALA_BRAIN_DIR, not set)}"
    since=$(cs_date -d "@$STARTED" +%Y-%m-%d)
    if [ -n "$f" ] && [ -r "$f" ]; then
        # rc 0: a matching timeline line (proof on stdout) · 1: the page has none · 2: the page is a pointer page (it moved to stackshot's brain)
        out=$(python3 - "$f" "$NAME" "$since" <<'PY' 2>/dev/null
import re, sys
path, name, since = sys.argv[1:4]
lines = open(path, encoding="utf-8", errors="replace").read().splitlines()
# a pointer page: front matter `type: redirect` or a `redirect_to:` key, else a first body heading `# moved ...`
body = [l for l in lines if l.strip()]
if lines and lines[0].strip() == "---":
    for i, line in enumerate(lines[1:], 1):
        if line.strip() == "---":
            body = [x for x in lines[i + 1:] if x.strip()]; break
        if re.match(r"^type:\s*['\"]?redirect['\"]?\s*$", line) or re.match(r"^redirect_to:\s*\S", line): sys.exit(2)
if body and re.match(r"^#\s+moved\b", body[0], re.I): sys.exit(2)
timeline = False
for line in lines:
    if re.match(r"^#{1,6}\s+Timeline\s*$", line):
        timeline = True; continue
    if timeline and re.match(r"^#{1,6}\s", line):
        timeline = False
    m = re.match(r"^- \*\*(\d{4}-\d{2}-\d{2})\*\*\s*\|\s*(.*)$", line) if timeline else None
    if not m or m.group(1) < since: continue
    head = m.group(2).split(" — ", 1)[0]
    if name in re.split(r"[\s|,/]+", head):
        print("a timeline line of %s on %s" % (m.group(1), path)); sys.exit(0)
sys.exit(1)
PY
        ); rc=$?
        [ "$rc" = 0 ] && { echo "$out"; return 0; }
        if [ "$rc" = 2 ]; then
            out=$(page_ts_proof "$1" "$f is a pointer page (it moved to stackshot's brain), so it is no proof" "$f is a pointer page") && { echo "$out"; return 0; }
            echo "$out (the mirror's $1 is a pointer page: the page moved to stackshot's brain, so only the page's last change can be checked)"; return 1
        fi
        out=$(page_ts_proof "$1" "the mirror has no such line" "no timeline line from $NAME on the mirror $f") && { echo "$out"; return 0; }
        echo "no timeline line from $NAME dated $since or later in $1 (a line \`- **YYYY-MM-DD** | $NAME — what happened\`: add_timeline_entry with source $NAME); the page-ts check was made too: $out"; return 1
    fi
    page_ts_proof "$1" "$mirror is not here" "the brain mirror is not on this box"
}

MISSING=0; LINES=()
chk() { LINES+=("   $1 $2"); }
# 1. the item
if [ -z "$ITEM" ]; then chk "–" "item: none on this session's record (a fork started without --item): not checked"
else
    if item_updated "$ITEM"; then
        if [ "$ITEM_UPD" -gt "$STARTED" ]; then chk "✓" "item: $ITEM changed at $(local_human "$ITEM_UPD"), after the session started ($(local_human "$STARTED"))"
        else chk "✗" "item: $ITEM last changed at $(local_human "$ITEM_UPD"), not after the session started ($(local_human "$STARTED")): record what was decided on it (next, description or a comment) through the stackshot connector"; MISSING=1; fi
    else chk "✗" "item: $ITEM_WHY"; MISSING=1; fi
fi
# 2. the project page
if [ -z "$PROJECT" ]; then chk "–" "page: no project on this session's record: not checked"
else
    if why=$(page_line "$PROJECT"); then chk "✓" "page: $why"; else chk "✗" "page: $why"; MISSING=1; fi
fi
# 3. the summary: sent before, or given now
TEXT=""
if [ -n "$SENT_TO" ]; then chk "✓" "summary: sent to $SENT_TO at $(local_human "$(side_val "$NAME" summary_sent_at)") already"
elif [ "$SUMMARY_SET" = 1 ]; then
    if [ "$SUMMARY" = "-" ]; then TEXT=$(cat)
    elif [ -f "$SUMMARY" ] && [ -r "$SUMMARY" ]; then TEXT=$(cat "$SUMMARY")
    else TEXT="$SUMMARY"; fi
    if [ -z "${TEXT//[[:space:]]/}" ]; then chk "✗" "summary: --summary is empty"; MISSING=1
    else chk "✓" "summary: ${#TEXT} characters, to $SUMMARY_TO once the other checks hold"; fi
else chk "✗" "summary: none sent and none given — --summary FILE|TEXT|- (written for $SUMMARY_TO)"; MISSING=1; fi

echo "side done '$NAME'$([ "$DRY" = 1 ] && echo " (dry run)"):"
printf '%s\n' "${LINES[@]}"
if [ "$MISSING" = 1 ]; then
    echo "✗ no marker written: the write-up is not complete (fix what is marked ✗ and run salamander side done again; retire is refused until then)" >&2
    exit 1
fi
if [ "$DRY" = 1 ]; then echo "dry run: nothing sent, no marker written"; exit 0; fi

# send the summary (once), then the marker
if [ -z "$SENT_TO" ]; then
    ATTEMPT_OUT=""
    # the attempt's output file goes on ANY exit, a stop included (a SIGTERM from a `timeout` or a cancelled CI job runs an EXIT trap, not a plain `rm` below)
    trap 'rm -f "${ATTEMPT_OUT:-}"' EXIT
    # A page-key target (<dir>/<slug>) goes to the router, which rules it: the full body, plain, no --fyi. Any agent name (a *-main, another front agent,
    # a background agent) gets ONE short pointer line as stackshot's --fyi, never marked: a held line starts no turn, and the full summary stays on the
    # item and the page, which the checks above proved.
    case "$SUMMARY_TO" in
        */*)
            if [ -n "$ORIGIN" ]; then what="a side conversation forked from $ORIGIN${ITEM:+ (about $ITEM)}"; else what="a side conversation about ${ITEM:-its project}${PROJECT:+ ($PROJECT)}"; fi
            body="[side done] $NAME, $what, has finished its conversation with ${SALA_OWNER_NAME}. Its summary:

$TEXT

(Automatic salamander message from sala side done; nothing to reply to. The session stays until ${SALA_OWNER_NAME} has it retired.)"
            HOW=plain; FYI="" ;;
        *)
            pointer="$ITEM"   # the item and the page, as the record has them: ", <item> (<page>)", or either alone
            if [ -n "$PROJECT" ]; then if [ -n "$pointer" ]; then pointer="$pointer ($PROJECT)"; else pointer="$PROJECT"; fi; fi
            # neither (a fork started without an item, on no project): the full summary is nowhere but this conversation, so the line says where
            [ -n "$pointer" ] || pointer="no item or page (full text: sala sessions transcript $NAME)"
            body=$(printf '%s' "$TEXT" | python3 -c '
import re, sys
name, owner, pointer = sys.argv[1:4]
text = sys.stdin.buffer.read().decode("utf-8", "replace")
first = next((l for l in text.splitlines() if l.strip()), "")
first = re.sub(r"\s+", " ", first).strip()
# the reference (the item and page, or where the full text is) is never cut: only the summary excerpt is clipped to fit
ref = "[side done] %s finished its conversation with %s, %s" % (name, owner, pointer)
room = 200 - len(ref) - len(": ")   # the whole line is at most 200 characters; the client adds its sender label
if room >= 2:                       # at least a character and the ellipsis
    line = ref + ": " + (first if len(first) <= room else first[:room - 1].rstrip() + "…")
else:                               # the reference alone fills the line: sent whole, with no excerpt, over the 200 (stackshot cuts a held line at 260)
    line = ref
    if len(line) > 200:
        sys.stderr.write("   note: the reference alone is %d characters, over the 200 of a pointer line: it is sent whole, without the summary excerpt (stackshot may cut a held line at 260, and says so)\n" % len(line))
sys.stdout.write(line)
' "$NAME" "$SALA_OWNER_NAME" "$pointer") || die "could not build the one-line pointer for $SUMMARY_TO"
            HOW=fyi; FYI="--fyi" ;;
    esac
    ATTEMPT_OUT=$(mktemp "${TMPDIR:-/tmp}/sala-side-msg.XXXXXX") || die "could not make a temp file for the message output"
    if [ -n "$SALA_SIDE_MSG_CMD" ]; then
        printf '%s' "$body" | timeout --kill-after=10 "$SALA_SIDE_MSG_TIMEOUT" sh -c "$SALA_SIDE_MSG_CMD \"\$@\"" side-msg "$SUMMARY_TO" - --sender "$NAME" $FYI > "$ATTEMPT_OUT" 2>&1; rc=$?
    elif [ "$HOW" = fyi ]; then
        # no client: the same as one that cannot be reached, so the pointer's warning and the marker follow (the write-up stands on the item and the page)
        echo "SALA_SIDE_MSG_CMD is empty: no client to send the pointer with" > "$ATTEMPT_OUT"; rc=127
    else
        die "SALA_SIDE_MSG_CMD is empty: the summary cannot be sent, so no marker is written"
    fi
    cat "$ATTEMPT_OUT" >> "$SALA_LOG_DIR/salamander-side.log"
    if [ "$HOW" = fyi ]; then
        # stackshot refuses an --fyi to a front agent whose hook cannot fetch held lines (exit 1, nothing delivered). Never fall back to the marked form:
        # the summary asks nothing, and the mark is what starts a turn. So say it, write the marker anyway, and do not record the send.
        if [ "$rc" = 0 ]; then
            echo "[$(date '+%F %T')] side done $NAME: pointer delivered to $SUMMARY_TO as --fyi, unmarked" >> "$SALA_LOG_DIR/salamander-side.log"
            if grep -Eq "cut to [0-9]+ characters" "$ATTEMPT_OUT"; then   # the client's own diagnostic (stackshot's _cut_note), never a bare number: 260 can be inside a message id
                echo "[$(date '+%F %T')] side done $NAME: stackshot reports the held line was cut (its limit is 260 characters, sender label included); delivered" >> "$SALA_LOG_DIR/salamander-side.log"
            fi
            printf 'summary_sent_to=%s\nsummary_sent_at=%s\n' "$SUMMARY_TO" "$(date +%s)" >> "$(side_file "$NAME")"
            echo "   the pointer was sent to $SUMMARY_TO (--fyi: held for its next turn, starts none)"
        else
            echo "[$(date '+%F %T')] side done $NAME: the --fyi pointer to $SUMMARY_TO was not delivered (exit $rc); no marked retry; the marker is written anyway" >> "$SALA_LOG_DIR/salamander-side.log"
            echo "⚠ the pointer to $SUMMARY_TO was not delivered (its output is in $SALA_LOG_DIR/salamander-side.log); the write-up stands on the item and the page, and the marker is written anyway"
        fi
    else
        if [ "$rc" != 0 ]; then
            rm -f "$ATTEMPT_OUT"
            die "the summary could not be sent to $SUMMARY_TO ($SALA_SIDE_MSG_CMD; its output is in $SALA_LOG_DIR/salamander-side.log): no marker written; run side done again"
        fi
        echo "[$(date '+%F %T')] side done $NAME: summary delivered to $SUMMARY_TO, plain" >> "$SALA_LOG_DIR/salamander-side.log"
        printf 'summary_sent_to=%s\nsummary_sent_at=%s\n' "$SUMMARY_TO" "$(date +%s)" >> "$(side_file "$NAME")"
        echo "   the summary was sent to $SUMMARY_TO"
    fi
    rm -f "$ATTEMPT_OUT"
fi
mkdir -p "$SALA_SIDE_DIR"
printf '%s by %s: item %s, page %s, summary to %s\n' "$(date +%s)" "$NAME" "${ITEM:-none}" "${PROJECT:-none}" "${SUMMARY_TO:-$SENT_TO}" > "$(side_done_file "$NAME").t.$$" && mv -f "$(side_done_file "$NAME").t.$$" "$(side_done_file "$NAME")" \
    || die "could not write the marker $(side_done_file "$NAME")"
echo "✅ the write-up marker is written. The session retires when ${SALA_OWNER_NAME} says: sala op retire $NAME --from <you> --words \"<${SALA_OWNER_NAME}'s words>\""
