# lib/stuck.sh — the stuck-question helpers, sourced by lib/watch.sh (the 90 s post, stuck_tick) and lib/hook.sh (the instant
# alert, `salamander hook notify`; Thu Oct 22nd 2026). One definition of the state file, of how a pane's
# dialog is read and hashed, of how a post is composed and sent, so the two never disagree about what counts as one question.
# Needs common.sh first (SALA_STATE_DIR, SALA_PROMPT_RE, scrub_text, sala_post_text, session_url, registry_field).
: "${SALA_STUCK_POST:=on}"
SQ_STATE="$SALA_STATE_DIR/stuck.state"
sq_get() { _kv_first "$SQ_STATE" "$1"; }
sq_set() { _kv_set "$SQ_STATE" "$1" "$2"; }
sq_drop() { grep -v "^$1\." "$SQ_STATE" > "$SQ_STATE.tmp.$$" 2>/dev/null; mv -f "$SQ_STATE.tmp.$$" "$SQ_STATE"; }   # <key prefix> — every field of one session
sq_key() { local _k; _key_r _k "$1"; printf 's.%s' "$_k"; }   # <session> → its key prefix in the state
sq_key_r() { local _k; _key_r _k "$2"; printf -v "$1" 's.%s' "$_k"; }   # <var> <session>: as sq_key, no subshell
sq_get_r() { _kv_first_r "$1" "$SQ_STATE" "$2"; }   # <var> <key>
sq_on() { case "$SALA_STUCK_POST" in 0|off|no|false) return 1;; esac; return 0; }
sq_panes() {  # "<session>|<pane id>|<claude pid>" for every claude under a tmux pane (unmapped_report's walk, the pane id kept)
    local sqp; _panes_get_r sqp id; printf '%s' "$sqp" 2>/dev/null   # (a reader that exits early, `| awk … exit`, must not get an EPIPE message; the walk is the shell's own, _claude_panes_r in common.sh)
}
# sq_read <pane> → "<hash>\t<summary>" when a terminal-only prompt is on the screen (pane_prompt's reading of the same 30
# lines), nothing otherwise. The dialog is the run of non-blank lines ending at the last line the pattern matches, cut at
# the rule or box top above it and at 14 lines; its box characters are dropped. The summary is its lines from the title to
# the question (the first line that asks something), joined with " · ", scrubbed (scrub_text), cut to 200 characters; the
# hash is the whole dialog's scrubbed text, so another command in the same kind of dialog is another question. A window cut at
# the 14 lines, whose summary is over 200 characters, or whose numbered choices have more above them than those lines hold, is
# composed from the dialog read with the scrollback from its top rule: all the text above the choices where it fits, else the
# sentence that asks, else what kind of window it is, then the choices with their descriptions where they fit. SQ_WHOLE=1 prints
# all the text above the choices, for the card, when the window is composed or its summary does not hold it. With a "Do you want to ..." line (the last one) the
# question starts at that line, and a window cut mid-script quotes the question alone.
sq_read() {
    # the last 30 lines up to the last non-blank one: a dialog on a fresh pane sits in the screen's upper half, with blank rows under it
    # that a plain `tail -30` would count (seen on 2.1.307 in a 50-row pane: AskUserQuestion's menu read as nothing)
    # (read by the shell: the awk that cut the last 30 lines and the grep of pane_prompt's pattern were two processes per pane and tick)
    local screen="" i last=0 first=1 hit=0; local -a L=()
    mapfile -t L < <(tmux capture-pane -p -t "$1" 2>/dev/null)
    for i in "${!L[@]}"; do [[ ${L[i]} == *[!$' \t']* ]] && last=$((i + 1)); done
    [ "$last" -gt 30 ] && first=$((last - 29))
    local tail2=""   # the last two non-blank lines: a choice window's footer ("Esc to cancel") counts only there (SALA_CHOICE_FOOTER_RE)
    for ((i = first; i <= last; i++)); do screen+="${L[i-1]}"$'\n'; [[ ${L[i-1]} =~ $SALA_PROMPT_RE ]] && hit=1; done
    local n2=0
    for ((i = last; i >= 1 && n2 < 2; i--)); do [[ ${L[i-1]} == *[!$' \t']* ]] && { tail2+="${L[i-1]}"$'\n'; n2=$((n2 + 1)); }; done
    [[ $tail2 =~ $SALA_CHOICE_FOOTER_RE ]] && hit=1
    screen=${screen%$'\n'}
    [ "$hit" = 1 ] || return 1   # pane_prompt's own test first: python runs only for a pane that shows one
    printf '%s\n' "${L[@]}" | exit_dialog_in && return 1   # the whole screen, not the 30 lines: the CLI's "Background work is running" dialog is no question for the owner: sq_exit_dialog answers it
    { printf '%s\n' "$screen"; printf '\036\n'; tmux capture-pane -p -S -300 -t "$1" 2>/dev/null; } | RE="$SALA_PROMPT_RE" FRE="$SALA_CHOICE_FOOTER_RE" python3 -c "$SALA_SCRUB_PY"'
import hashlib, os, re, sys
pat = re.compile(os.environ["RE"]); ask = re.compile(r"Do you want to|\?\s*$|Press Enter|Any key to continue|Switch model|Send feedback|Draft preview|quality survey|Feedback drafts|unsent feedback draft")
screen, _, history = sys.stdin.read().partition("\n\x1e\n")
raw = [l.replace(" ", " ").rstrip() for l in screen.split("\n")]
fpat = re.compile(os.environ["FRE"]); last2 = [i for i, l in enumerate(raw) if l.strip()][-2:]   # a choice window'"'"'s footer counts in the last two non-blank lines only
hits = sorted({i for i, l in enumerate(raw) if pat.search(l)} | {i for i in last2 if fpat.search(raw[i])})
if not hits: sys.exit(1)
m = hits[-1]; s = m
box = lambda l: l.strip().strip("│┃║╭╮╰╯┌┐└┘─━═ ").strip()
if any(box(l).startswith("❯") and not re.match(r"❯\s*\d+\.", box(l)) for l in raw[m + 1:]): sys.exit(1)   # the composer below it: no dialog holds the pane (a question quoted in output)
BLOCK = "▁-█▔"   # block-element border characters: the startup banner box is drawn with U+2594 (web/src/sala_web/tmuxio.py keeps the same set, BLOCK_BORDER_RE)
rule = lambda l: re.fullmatch(r"[\s─━═╭╮┌┐" + BLOCK + "]*", l)
while s > 0 and m - s < 14:
    if raw[s - 1].strip() and not rule(raw[s - 1]): s -= 1
    elif not raw[s - 1].strip() and s > 1 and raw[s - 2].strip() and not rule(raw[s - 2]): s -= 1   # one blank row inside the dialog (AskUserQuestion puts one between its question and its options)
    else: break
# cut: the 14 lines ran out while the dialog still went on above them, so the first line read is the tail of something
cut = s > 0 and m - s >= 14 and any(raw[i].strip() and not rule(raw[i]) for i in ([s - 1] if raw[s - 1].strip() else [s - 2] if s > 1 else []))
# a line made only of box-drawing characters, dashes, equals, underscores, dots and spaces is a border or a rule ("╌╌╌╌", "- - - -"
# the prompt box draws), never part of the question; a line with a letter or digit is never dropped, only its box sides are
side = re.compile(r"^[\s\u2500-\u257f]+|[\s\u2500-\u257f]+$"); border = re.compile(r"[\s\-=_·\u2500-\u257f]*")
lines = [re.sub(r"\s+", " ", side.sub("", l)) for l in raw[s:m + 1] if not border.fullmatch(l) and not rule(l)]
lines = [l for l in lines if l]
if not lines: sys.exit(1)
lines = scrub_lines(lines)   # a secret the pane wrapped over two lines is whole in none of them: each line is read alone and joined with its neighbours (spaced and glued)
q = next((i for i, l in enumerate(lines) if ask.search(l)), None)
head = lines[: (q + 1) if q is not None else 1]
# a permission dialog names its question "Do you want to ...": the LAST such line in the window is the question (a long command puts
# script lines ending in "?" above it, and a quoted older dialog must not win). A window that reaches the dialog top keeps its lines
# from the title to the question when they fit in 200 characters, else the title, as much of the command as leaves room, the question;
# a window cut mid-script (14 lines) holds no title, so the question stands alone. The hash above is untouched.
dq = [i for i, l in enumerate(lines) if re.match(r"Do you want to", l)]
if dq:
    qd = dq[-1]; top = (m - s < 14) and len(dq) == 1
    qe = qd   # a question the pane wrapped runs on to the line that ends it, never into the choices
    while not lines[qe].endswith("?") and qe + 1 < len(lines) and not re.match(r"(?:❯\s*)?[1-9]\.\s", lines[qe + 1]): qe += 1
    dl = lines[:qd] + [" ".join(lines[qd : qe + 1])]
    full = scrub(" · ".join(dl))
    if top and len(full) <= 200: head = dl
    else:
        parts = [scrub(dl[qd])]
        if top and qd > 0:
            title = scrub(dl[0]); mid = scrub(" · ".join(dl[1:qd])); room = 200 - len(title) - len(parts[0]) - 6
            if mid and room > 1: parts = [title, mid[:room - 1] + "…" if len(mid) > room else mid] + parts
            else: parts = [title] + parts
        head = parts
summary = scrub(" · ".join(head))
# The dialog itself, read with the scrollback so that a question whose start left the screen is still whole. Its choices are the
# one run 1..n that holds the cursor (a numbered plan or list above it is no choice); what it asks is the paragraph above them.
rawfull = history.replace("\xa0", " ").split("\n")
full = [side.sub("", l) for l in rawfull]
opt = re.compile(r"^\s*(?:❯\s*)?([1-9])\.\s+(.+)")
# the window top is the last full rule line; one with a numbered row right under it is a divider between the choices
solid = lambda l: l.strip() and re.fullmatch(r"[\s─━═╭╮┌┐" + BLOCK + "]+", l)
top = next((i for i in range(len(rawfull) - 1, -1, -1) if solid(rawfull[i]) and not opt.match(next((l for l in full[i + 1:] if l), ""))), -1)
def dialog_rows(ls):
    # the last line that starts with the cursor is this window'"'"'s cursor: any other window'"'"'s choices are old text
    f = next((i for i in range(len(ls) - 1, top, -1) if ls[i].startswith("❯")), None)
    if f is None or not opt.match(ls[f]): return None, []
    n = int(opt.match(ls[f]).group(1)); got = {n: f}
    for i in range(f - 1, top, -1):
        if n == 1: break
        r = opt.match(ls[i])
        if r and int(r.group(1)) == n - 1: n -= 1; got[n] = i
    if n != 1: return None, []
    n = max(got)
    for i in range(f + 1, len(ls)):
        r = opt.match(ls[i])
        if r and int(r.group(1)) != n + 1: break
        if r: n += 1; got[n] = i
    out = []
    for k in sorted(got):
        label, *same = re.split(r"\s{2,}", opt.match(ls[got[k]]).group(2), maxsplit=1)
        for j in range(got[k] + 1, len(ls)):   # the description lines the window draws under the choice
            if not re.match(r"\s{3}", rawfull[j]) or not ls[j] or opt.match(ls[j]) or border.fullmatch(rawfull[j]) or fpat.search(ls[j]): break
            same.append(ls[j])
        sl = scrub_lines([label] + same)
        out.append((str(k), sl[0], re.sub(r"\s+", " ", " ".join(sl[1:])).strip().rstrip(".")))
    return got[1], out
top_row, rows = dialog_rows(full)
# what the window asks: everything between its top and the first choice, blank lines included; with no rule above, one paragraph
para, i = [], (top_row or 0) - 1
while i >= 0 and not full[i]: i -= 1
while i > top:
    if rawfull[i].strip() and border.fullmatch(rawfull[i]): break
    if not full[i] and top < 0: break
    if full[i] and not re.match(r"(?:←\s*)?[☐☒✔]", full[i]): para.insert(0, re.sub(r"\s+", " ", full[i]))
    i -= 1
asked = " ".join(scrub_lines(para)) if i >= 0 and para else ""   # i < 0: the capture ran out, so its start was never read
q = next((x for x in reversed(re.split(r"(?<=[.?!])\s+", asked)) if x.endswith("?")), "")
gone = s == 0 and sum(1 for l in full if l) > sum(1 for l in raw if l.strip())   # the reading ran out of screen with more above it
flat = summary.replace(" · ", " ")
# composed from the dialog itself: the window is past the reader, or the lines read do not hold all it asks
composed = len(summary) > 200 or not dq and (cut or gone or bool(rows) and asked not in flat)
plan = any(re.search(r"Here is Claude.s plan|Ready to code\?", l) for l in full[top + 1 : top_row or 0])
lead = "A plan is waiting for approval. " if plan else ""
if os.environ.get("SQ_WHOLE"):   # the whole text for the card, when the summary does not hold it
    if composed or rows and asked not in flat: print(asked.replace("\t", " "))
    sys.exit(0)
if composed:
    kind = "A plan is waiting for approval." if plan else "A question with numbered choices is waiting, too long to quote here." if rows else "A window is waiting in the terminal, too long to quote here."
    asks = [lead + x for x in (asked, q) if x]   # all of it; the sentence that asks only where all of it cannot fit
    if rows:
        plain = " Choices: " + ", ".join(k + " " + t for k, t, _ in rows) + "."
        told = [" Choices: " + "; ".join(k + " " + t + (": " + d if d else "") for k, t, d in rows) + "."] if any(d for _, _, d in rows) else []
        count = " It has %d numbered choices; read them in the pane." % len(rows)
        tries = [x + c for x in asks for c in told + [plain, count]] + [kind + c for c in told + [plain, count]]
    else:
        keys = " Enter picks, Esc cancels." if any("Esc to" in l for l in raw[-4:]) else ""
        tries = [x + " Read it in the pane." for x in asks] + [kind + keys + " Read it in the pane."]
    summary = next((x for x in tries if len(x) <= 200), tries[-1])
elif rows and not dq:
    summary = re.sub(r" · (?=[a-z])", " ", summary)   # a line that starts in lower case continues the one above
if len(summary) > 200: summary = summary[:199] + "…"
print(hashlib.sha1(scrub("\n".join(lines)).encode()).hexdigest()[:16] + "\t" + summary.replace("\t", " "))'
}
# sq_exit_dialog <session> <key prefix> <pane> → 0 when the pane shows the CLI's "Background work is running" dialog (common.sh, THE EXIT DIALOG),
# which is sala's own to answer and never a question for the owner: it is what a /exit typed by a relaunch (recycle, revive, a lane or model
# move) opens in a session with a background shell, monitor or subagent. A relaunch answers it within SALA_EXIT_WAIT seconds (revive.sh exit_wait);
# one still on the screen SALA_EXIT_DIALOG_AFTER seconds after a tick first saw it (default 60, so the second tick) is one that answer missed,
# and the watch sends Esc, the dialog's "Stay": no work is stopped, the session carries on, and the relaunch is tried again once the work is
# done (the deferred list). "Move to background and exit" is not chosen: it ends the claude with its work handed to the background, which a
# relaunch that resumes the session over it cannot count on. A pane someone is attached to (pane_watched) is left alone: that person is
# answering it. Nothing is posted and no board row opens. Esc is sent again at each tick the dialog is still there.
: "${SALA_EXIT_DIALOG_AFTER:=60}"
sq_exit_dialog() {
    local sess=$1 k=$2 pane=$3 now since tsess
    pane_exit_dialog "$pane" || return 1
    _now_r now; sq_get_r since "$k.exitdlg"
    if [ -z "$since" ]; then
        [ "$SQ_DRY" = 1 ] && { echo "$sess: shows the exit dialog (Background work is running); sala answers it with Esc if it is still there after $SALA_EXIT_DIALOG_AFTER s"; return 0; }
        sq_set "$k.exitdlg" "$now"
        sq_log "stuck: $sess shows the exit dialog (Background work is running): not a question for the owner; sala answers it with Esc (Stay) if it is still there after $SALA_EXIT_DIALOG_AFTER s"
        return 0
    fi
    [ $(( now - since )) -ge "$SALA_EXIT_DIALOG_AFTER" ] || return 0
    tsess=$(tmux display -p -t "$pane" '#{session_name}' 2>/dev/null)
    if [ -n "$tsess" ] && pane_watched "$tsess"; then
        [ "$SQ_DRY" = 1 ] && echo "$sess: shows the exit dialog; someone is attached ($PANE_WATCHED_AGO s ago), left to them"
        return 0
    fi
    [ "$SQ_DRY" = 1 ] && { echo "$sess: would answer the exit dialog with Esc (Stay)"; return 0; }
    tmux send-keys -t "$pane" Escape 2>/dev/null
    sq_log "stuck: $sess: the exit dialog was still there after $(( now - since )) s: answered it with Esc (Stay), so no work is stopped; the relaunch tries again once the work is done"
    return 0
}
# THE SELF-HEAL (docs/stuck-question-recovery.md, *Dialogs sala answers itself*): three dialogs of the CLI have a mechanical answer, so the watch
# answers them from the screen and never posts them, the way resume_wait answers "Resume this conversation?" (common.sh) for a resume sala typed:
#   resume  the resume menu ("This session is Nh old and N k tokens", or "Resume this conversation?") shown on a pane sala did not just resume
#           (a claude slow to register, or a resume typed by hand): the choice that resumes the FULL session, nothing lost, as the Full resume note says.
#   picker  the "Select model" picker (a bare /model) with no `sala op model` for the session still to run: Esc, which closes it and changes nothing.
#   newer   "Newer <family> model available" (the CLI's startup check of a pinned model): "Yes", and only when the model it offers is the one the
#           recorded pick names (sq_model_pick). Any other pick, or none, gets no key and the row; "No" is never pressed.
# A key goes in only when the screen is exactly that dialog and the dialog fills its tail (title, its text, its numbered rows in one run with a cursor on one, the footer as the last line, nothing else between: sq_heal_tail), so the same
# words quoted above the input box or above another dialog are not it, at most two keys, each after a fresh look, a pane in copy mode taken out of it first. Any other screen,
# a reworded dialog included, gets no key and is posted as before. The folder-trust dialog is NOT answered by the watch: sala never makes the folder a pane
# starts in (spawn's --cwd is the caller's, the default is $HOME), and trusting a folder is the owner's call; with SALA_CHOICE_BOARD on the owner
# answers it with a board button (sq_trust_load, below). One log line per answer names the dialog and the
# pane, never its text. The dialog must have been on the screen for SALA_HEAL_AFTER seconds (60, the second tick), which leaves a relaunch's own
# answer first, and a pane someone is attached to is left to them (as the exit dialog is).
: "${SALA_HEAL_AFTER:=60}"
# model_op_pending <session> → 0 when a `sala op model` that names the session has not ended (a marker in ops/ that is queued, running or waiting; an
# ended one moves to ops/done/), or the recycle lock is held (a `sala model` run by hand, and every relaunch, holds it): a picker then may be the
# operation's own, and it is not answered.
model_op_pending() {
    local f st
    for f in "$SALA_STATE_DIR"/ops/*.op; do
        [ -e "$f" ] || continue
        [ "$(_kv_first "$f" verb)" = model ] || continue
        st=$(_kv_first "$f" state); case "$st" in done|cancelled|absorbed) continue;; esac
        grep -qxF "arg=$1" "$f" && return 0
    done
    command -v flock >/dev/null 2>&1 || return 0   # no way to tell whether a relaunch is running
    mkdir -p "$SALA_LOG_DIR" 2>/dev/null
    ( flock -n 9 ) 9>>"$SALA_RECYCLE_LOCK" 2>/dev/null || return 0
    return 1
}
# sq_heal_tail <pane> <title regex> <footer regex> → the one reader both matchers share: the dialog must fill the screen's tail. Of the last 30 non-blank
# lines (side bars blanked) it takes the title line, then the dialog's own text lines (none a question or a footer), then its numbered rows in one
# run, then its footer as the very last line. A second title, a `❯` line that is not a row, a row after the run has ended, a line ending in "?", a footer
# that is not last and a footer before any row all void it, so the same words quoted higher up with another dialog (a permission prompt, say) drawn
# below them are not it. On a match prints "<cursor row> <full-session row> <summary row> <row count>" (0 for none) and returns 0; else 1 and nothing.
sq_heal_tail() {
    tmux capture-pane -p -t "$1" 2>/dev/null | grep -v '^[[:space:]]*$' | tail -n 30 | sed 's/\xc2\xa0/ /g; s/[│┃]/ /g' | awk -v title="$2" -v foot="$3" '
        $0 ~ title { t = 1; cur = full = sum = rows = ended = isfoot = 0; next }
        t && isfoot { t = 0 }
        t && /^ *❯ *([^0-9 ]|$)/ { t = 0 }
        t && /^ *(❯ +)?[0-9]+\. / {
            if (ended) { t = 0; next }
            rows++; n = $0; c = (n ~ /^ *❯/); sub(/^ *(❯ +)?/, "", n); num = n + 0; sub(/^[0-9]+\. +/, "", n)
            if (c) cur = num
            if (n ~ /^Resume full session/) full = num
            if (n ~ /^Resume from summary/) sum = num
            next
        }
        t {
            if (rows) ended = 1
            if ($0 ~ foot) { if (rows) isfoot = 1; else t = 0 }
            else if ($0 ~ /\?[[:space:]]*$/) t = 0
        }
        END { if (t && isfoot && rows) { print cur + 0, full + 0, sum + 0, rows; exit 0 } exit 1 }'
}
# sq_model_of_id <model id> → "<Family> <version>" (claude-opus-5-6 → "Opus 5.6", behind any provider prefix, before any date), 1 for anything else
sq_model_of_id() {
    [[ $1 =~ claude-(opus|sonnet|haiku)-([0-9]{1,2})(-([0-9]{1,2}))?($|[^0-9]) ]] || return 1
    local f=${BASH_REMATCH[1]}
    printf '%s %s%s\n' "${f^}" "${BASH_REMATCH[2]}" "${BASH_REMATCH[4]:+.${BASH_REMATCH[4]}}"
}
# sq_model_pick <session> <Family> → the model the owner picked for that family, as sq_model_of_id prints it: the session's own full model id
# (`sala model`) when it is of that family, else the pin of its lane (bedrock, aws-platform) when the config or environment sets it. 1 when none is
# recorded: a family alias names no version, and a built-in default is nobody's pick.
sq_model_pick() {
    local fam=${2,,} m lane v
    m=$(model_row "$1"); m=${m%%$'\t'*}
    if [[ $m == *"claude-$fam-"* ]]; then sq_model_of_id "$m"; return; fi
    lane=$(lane_for_session "$1")
    case $lane in bedrock) v=SALA_LANE_BEDROCK_${fam^^}_MODEL;; aws-platform) v=SALA_LANE_AWSPLATFORM_${fam^^}_MODEL;; *) return 1;; esac
    case " ${SALA_LANE_MODELS_SET:-} " in *" $v "*) ;; *) return 1;; esac
    sq_model_of_id "${!v}"
}
# sq_newer_model <session> <pane> → "<cursor row>\t<offered model>" when the pane shows exactly the newer-model dialog (CLI 2.1.354) AND the offered
# model is the recorded pick; 1 and nothing otherwise. The whole text from the title to the footer is matched, lines a narrow pane wrapped joined.
sq_newer_model() {
    local cur full sum rows text re pick
    read -r cur full sum rows < <(sq_heal_tail "$2" '^ *Newer [A-Za-z]+ model available *$' '^ *enter to confirm · esc to cancel *$') || return 1
    [ "${rows:-0}" = 2 ] && [ "${cur:-0}" -gt 0 ] || return 1
    text=$(tmux capture-pane -p -t "$2" 2>/dev/null | grep -v '^[[:space:]]*$' | tail -n 30 | sed 's/\xc2\xa0/ /g; s/[│┃]/ /g' \
        | awk '/^ *Newer [A-Za-z]+ model available *$/ { s = "" } { s = s " " $0 } END { print s }' | tr -s ' ')
    re='^ ?Newer (Opus|Sonnet|Haiku) model available Currently pinned: (Opus|Sonnet|Haiku) [0-9.]+ Latest available: (Opus|Sonnet|Haiku) ([0-9.]+) \([^()]*\) Update settings to use (Opus|Sonnet|Haiku) ([0-9.]+)\? Claude Code will restart to apply\. (❯ )?1\. Yes (❯ )?2\. No enter to confirm · esc to cancel ?$'
    [[ $text =~ $re ]] || return 1
    local fam=${BASH_REMATCH[1]} latest=${BASH_REMATCH[4]}
    [ "${BASH_REMATCH[2]}" = "$fam" ] && [ "${BASH_REMATCH[3]}" = "$fam" ] && [ "${BASH_REMATCH[5]}" = "$fam" ] && [ "${BASH_REMATCH[6]}" = "$latest" ] || return 1
    pick=$(sq_model_pick "$1" "$fam") && [ "$pick" = "$fam $latest" ] || return 1
    printf '%s\t%s\n' "$cur" "$pick"
}
# sq_heal_key <session> <pane> <resume|picker|newer> → prints the key that answers that dialog and returns 0 when the pane shows exactly it; 1 and nothing for any other screen
sq_heal_key() {
    local key
    case "$3" in
        resume)
            # the menu: its title, rows "Resume from summary" and "Resume full session", the cursor on one, its footer as the last line. The key is
            # Enter when the cursor is on the full row, else that row's number (the CLI takes a number as the pick; if it only moves the cursor, the
            # second look finds the cursor on the full row and sends Enter)
            local cur full sum rows
            read -r cur full sum rows < <(sq_heal_tail "$2" '^ *This session is .* old and .* tokens[. ]*$' '^ *Enter to (confirm|select)') \
                && [ "${cur:-0}" -gt 0 ] && [ "${full:-0}" -gt 0 ] && [ "${sum:-0}" -gt 0 ] \
                && { [ "$cur" = "$full" ] && echo Enter || echo "$full"; return 0; }
            resume_dialog_up "$2" && { echo Enter; return 0; }   # "Resume this conversation?", the one resume_wait answers
            return 1 ;;
        picker)
            local cur full sum rows
            read -r cur full sum rows < <(sq_heal_tail "$2" '^ *Select model *$' 'Esc to cancel *$') && [ "${rows:-0}" -ge 2 ] || return 1
            model_op_pending "$1" && return 1
            echo Escape ;;
        newer)
            local got
            got=$(sq_newer_model "$1" "$2") || return 1
            [ "${got%%$'\t'*}" = 1 ] && echo Enter || echo 1 ;;
        *) return 1 ;;
    esac
}
# sq_heal_kind <session> <pane> → prints the dialog kind (resume, picker or newer) the pane shows and sala answers; 1 for any other screen. The first
# look is one capture and a word test: a pane that shows none of the titles costs nothing more. It counts non-blank lines, as sq_heal_tail does: on a tall
# pane a dialog drawn near the top has more blank rows under it than the window holds.
sq_heal_kind() {
    tmux capture-pane -p -t "$2" 2>/dev/null | grep -v '^[[:space:]]*$' | tail -n 40 | grep -qE 'This session is|Resume this conversation\?|Select model|Newer [A-Za-z]+ model available' || return 1
    sq_heal_key "$1" "$2" resume >/dev/null && { echo resume; return 0; }
    sq_heal_key "$1" "$2" picker >/dev/null && { echo picker; return 0; }
    sq_heal_key "$1" "$2" newer >/dev/null && { echo newer; return 0; }
    return 1
}
# sq_heal_covers <session> <key prefix> <pane> → 0 when the pane shows a dialog the self-heal answers and has not already failed on in this episode
sq_heal_covers() {
    local tried; sq_get_r tried "$2.healtried"; [ -z "$tried" ] || return 1
    sq_heal_kind "$1" "$3" >/dev/null
}
# sq_heal <session> <key prefix> <pane> → 0 when the pane shows such a dialog (answered, waiting for its time, or left to the person attached): nothing is
# posted for it. 1 for any other screen, and for a dialog two keys did not clear (that one is posted, and not tried again until it has gone).
sq_heal() {
    local sess=$1 k=$2 pane=$3 kind now since tried tsess key i j cleared=0 wait=${SALA_STARTUP_ANSWER_WAIT:-3} name how
    sq_get_r tried "$k.healtried"
    if ! kind=$(sq_heal_kind "$sess" "$pane"); then   # no such dialog (any more): the next one starts its own clock
        [ -z "$tried$(sq_get "$k.healdlg")" ] || [ "$SQ_DRY" = 1 ] || { sq_set "$k.healtried" ""; sq_set "$k.healdlg" ""; }
        return 1
    fi
    [ -z "$tried" ] || return 1
    case "$kind" in
        resume) name="resume dialog"; how="the full resume";;
        picker) name="model picker"; how="Esc";;
        newer) name="newer-model dialog"; how=$(sq_newer_model "$sess" "$pane"); how="Yes (the recorded pick is ${how#*$'\t'})";;
    esac
    _now_r now; sq_get_r since "$k.healdlg"
    if [ -z "$since" ]; then
        [ "$SQ_DRY" = 1 ] && { echo "$sess: shows the $name; sala answers it with $how if it is still there after $SALA_HEAL_AFTER s"; return 0; }
        sq_set "$k.healdlg" "$now"
        sq_log "stuck: $sess shows the $name in pane $pane: not a question for the owner; sala answers it with $how if it is still there after $SALA_HEAL_AFTER s"
        return 0
    fi
    [ $(( now - since )) -ge "$SALA_HEAL_AFTER" ] || return 0
    tsess=$(tmux display -p -t "$pane" '#{session_name}' 2>/dev/null)
    if [ -n "$tsess" ] && pane_watched "$tsess"; then
        [ "$SQ_DRY" = 1 ] && echo "$sess: shows the $name; someone is attached ($PANE_WATCHED_AGO s ago), left to them"
        return 0
    fi
    [ "$SQ_DRY" = 1 ] && { echo "$sess: would answer the $name with $how"; return 0; }
    for i in 1 2; do
        if [ "$(tmux display -p -t "$pane" '#{pane_in_mode}' 2>/dev/null)" = 1 ]; then tmux send-keys -t "$pane" -X cancel 2>/dev/null; sleep 0.3; fi
        key=$(sq_heal_key "$sess" "$pane" "$kind") || { [ "$i" = 1 ] && return 1; cleared=1; break; }   # first look: it went by itself, nothing sent
        tmux send-keys -t "$pane" "$key" 2>/dev/null
        for ((j = 0; j < wait * 2; j++)); do
            sleep 0.5
            sq_heal_key "$sess" "$pane" "$kind" >/dev/null || { cleared=1; break; }
        done
        [ "$cleared" = 1 ] && break
    done
    sq_set "$k.healdlg" ""
    if [ "$cleared" = 1 ]; then sq_log "stuck: $sess: answered the $name in pane $pane with $how"
    else sq_set "$k.healtried" 1; sq_log "stuck: $sess: the $name in pane $pane was still showing after 2 keys: left as a question for the owner"; return 1; fi
    return 0
}
sq_send() {  # <headline> [bullet…] → the notify command's exit code (sala_post swallows it; a failed post is retried here), 3 with none configured
    local cmd="${SALA_NOTIFY_CMD:-${SALA_WATCH_NOTIFY_CMD:-}}"
    [ -n "$cmd" ] || return 3
    # a pane on another tmux server (a test probe's private one) never posts to the owner: nothing sent, one log line, 0 so no retry
    on_fleet_server || { sq_log "stuck: not posted, the pane is on another tmux server ($FLEET_SOCKET_SEEN, the fleet's is $(fleet_socket)): ${1:-}"; return 0; }
    sala_post_text "$@" | sala_board_links "${SALA_STACKSHOT_WEB:-}" | sala_slack_safe_send | timeout -k 5 "${SQ_SEND_TIMEOUT:-${SALA_NOTIFY_TIMEOUT:-60}}" sh -c "$cmd" >/dev/null 2>&1   # SQ_SEND_TIMEOUT: set by the hook, which must not hold a turn; else the bound of every post
}
# THE BOARD MESSAGE (SALA_ALERT_MESSAGE_TO; lib/common.sh alert_message): for a machine whose post reaches nobody. Fixed words, the session, the minutes
# waited and its link: never a word read off the pane, which the masking cannot be trusted to clean for a reader elsewhere. Once per question, after it
# has waited SALA_ALERT_MESSAGE_AFTER seconds, whatever became of the post. The watch's tick only writes it down (sq_tell, under the stuck lock);
# `sala watch --tell` sends it outside that lock, in its own unit, so a send that hangs holds up neither the lock nor a post. A clear refusal is tried
# again that much later, SALA_ALERT_MESSAGE_TRIES times in all. .told is the hash of the question claimed or told, .telltries "<hash>:<refusals>",
# .tellnext the time of the next try. A job alert (common.sh alert_job) is closed once the question has gone:
# sq_settle marks it over and `sala watch --tell` sends the job-ok.
# Unattended sessions only: none for a pane a person is at (pane_watched). Nothing is written down then, so a later
# tick sends it once nobody is there. A front agent (lib/wrapup.sh sleep_is_front, the one test) and the board's back
# agent are told of by sq_window_tell below instead; a session neither test can place is sent.
: "${SALA_ALERT_MESSAGE_AFTER:=300}"; : "${SALA_ALERT_MESSAGE_TRIES:=12}"
SQ_TELL_DIR="$SALA_STATE_DIR/tell.d"
sq_tell() {  # <session> <key prefix> <claude pid> <hash> <since> <pane id> <summary>
    local now t url tsess
    on_fleet_server || return 0
    ! sq_window_tell "$1" "$2" "$3" "$4" "$5" "$7" || return 0
    [ -n "$SALA_ALERT_MESSAGE_TO" ] || return 0
    sq_get_r t "$2.told"; [ "$t" != "$4" ] || return 0
    _now_r now
    [ $(( now - $5 )) -ge "$SALA_ALERT_MESSAGE_AFTER" ] || return 0
    sq_get_r t "$2.tellnext"; [ "${t:-0}" -le "$now" ] || return 0
    tsess=$(tmux display -p -t "$6" '#{session_name}' 2>/dev/null)
    ! pane_watched "$tsess" || return 0
    [ "$SQ_DRY" != 1 ] || { echo "$1: would send a board message about this question"; return 0; }
    url=$(session_url "$1" "$(registry_field "$3" bridgeSessionId 2>/dev/null | grep -v '^null$')")
    mkdir -p "$SQ_TELL_DIR" && printf '%s\n' "$4" "$1" "$2" "[sala watch] $1 has waited $(( (now - $5) / 60 )) min at a question in its terminal" ${url:+"$url"} > "$SQ_TELL_DIR/$2"
}
# THE WINDOW ALERT: a question window of a front agent, or of the back agent of its board, told to another agent after
# SALA_FRONT_ALERT_AFTER seconds, once per window (one hash since one moment), whether or not anyone is attached. A front
# agent's goes to the back agent the roster names for its board (`fields.back`); where none is named or it cannot be
# delivered to, and for the back agent's own window, to SALA_WINDOW_ALERT_FALLBACK, else SALA_ALERT_MESSAGE_TO. It only
# tells: no key, no post, no board row. Where nothing can be delivered to, it is filed as a job alert (common.sh alert_job).
# Cannot be delivered to: a send or an inbox push that certainly did not arrive. A recipient on another machine that the
# board message reaches is deliverable. A recipient running on this machine gets it in its inbox, and it has arrived once
# its transcript holds the window's mark; else it is a board message, arrived when the server took it. .wmark is the window
# the .w* fields are about, .wstate "" (to send) · sent (in an inbox, not seen yet) · unknown (a board send without an
# answer: never sent again) · told · gaveup.
: "${SALA_FRONT_ALERT_AFTER:=60}"; : "${SALA_WINDOW_ALERT_FALLBACK:=}"; : "${SALA_WINDOW_ALERT_SEEN:=10}"
sq_window_tell() {  # <session> <key prefix> <claude pid> <hash> <since> <summary> → 0 when this session is one of the two (the plain message is not for it)
    local now r="" board="" back="" front="" fallback names kind url mark st next
    _now_r now
    [ $(( now - $5 )) -ge "$SALA_FRONT_ALERT_AFTER" ] || [ $(( now - $5 )) -ge "$SALA_ALERT_MESSAGE_AFTER" ] || return 1
    ! sleep_is_front "$1" || front=1
    r=$(roster_run python3 -I "$SALA_ROSTER_PY" board-back "$1" 2>/dev/null) && { board=${r%%|*}; back=${r#*|}; }
    if [ "$1" = "$back" ]; then back=""; board=""
    elif [ -z "$front" ]; then return 1; fi
    [ $(( now - $5 )) -ge "$SALA_FRONT_ALERT_AFTER" ] || return 0
    mark="w-$4-$5"
    if [ "$(sq_get "$2.wmark")" = "$mark" ]; then
        sq_get_r st "$2.wstate"; sq_get_r next "$2.wnext"
        case "$st" in told|unknown|gaveup) return 0 ;; sent) ;; *) [ "${next:-0}" -le "$now" ] || return 0 ;; esac
    fi
    fallback=${SALA_WINDOW_ALERT_FALLBACK:-$SALA_ALERT_MESSAGE_TO}; fallback=${fallback//$'\n'/ }
    names="$back${back:+${fallback:+ }}$fallback"
    [ "$SQ_DRY" != 1 ] || { echo "$1: would tell ${names:-nobody (none is named: a job alert)} about this window"; return 0; }
    case "$6" in *"plan is waiting"*|*"Ready to code"*|*"Here is Claude"*) kind="plan approval" ;; *"Do you want to "*) kind="permission prompt" ;; *) kind="question window" ;; esac
    url=$(session_url "$1" "$(registry_field "$3" bridgeSessionId 2>/dev/null | grep -v '^null$')")
    mkdir -p "$SQ_TELL_DIR" && printf '%s\n' "$4" "$1" "$2" "$5" "$board" "$back" "$fallback" \
        "[sala watch] $1 has a $kind open in its terminal since $(local_human "$5"). You are only being told: do not answer it for ${SALA_OWNER_NAME}. (alert $mark)" \
        ${url:+"$url"} > "$SQ_TELL_DIR/window.$2"
}
_sq_w() {  # <key prefix> <field> <value> [<field> <value>…] — under the stuck lock
    local k=$1; shift
    ( flock -w 30 8 || exit 1; while [ $# -gt 1 ]; do sq_set "$k.$1" "$2"; shift 2; done ) 8>>"$SQ_STATE.lock"
}
_sq_seen() {  # <conversation id> <mark> → 0 the transcript holds the alert · 1 it does not · 2 there is no transcript to look in
    local f; f=$(transcript_for_uuid "$1"); [ -n "$1" ] && [ -n "$f" ] || return 2
    grep -qF -- "(alert $2)" "$f" 2>/dev/null || return 1
}
_sq_local() {  # <session> → 0 when it runs here with an inbox: SQL_PID, SQL_SOCK, SQL_UUID, SQL_STATUS
    local pane
    pane=$(tmux list-panes -t "$(tmux_win_t "$1")" -F '#{pane_pid}' 2>/dev/null | head -1); [ -n "$pane" ] || return 1
    SQL_PID=$(claude_pid_pushable "$pane" 2>/dev/null); [ -n "$SQL_PID" ] || return 1
    SQL_SOCK=$(session_socket "$SQL_PID"); [ -n "$SQL_SOCK" ] || return 1
    SQL_UUID=$(registry_field "$SQL_PID" sessionId 2>/dev/null); SQL_STATUS=$(registry_field "$SQL_PID" status 2>/dev/null)
}
_sq_window_told() {  # <key prefix> <session> <recipient>
    _sq_w "$1" wstate told; sq_log "stuck: told $3 about the window of $2"
}
# sq_window_send <file> — sends one window alert, or looks whether the one already sent has arrived
sq_window_send() {
    local hash sess k since board back fallback text mark st="" to="" now next=0 tries=0 uuid="" pid="" rc out why i c n claim
    { IFS= read -r hash; IFS= read -r sess; IFS= read -r k; IFS= read -r since; IFS= read -r board; IFS= read -r back; IFS= read -r fallback; text=$(cat); } < "$1"
    rm -f "$1"
    [ "$(sq_get "$k.hash")" = "$hash" ] && [ "$(sq_get "$k.since")" = "$since" ] || return 0   # answered meanwhile
    mark="w-$hash-$since"; _now_r now
    if [ "$(sq_get "$k.wmark")" = "$mark" ]; then
        st=$(sq_get "$k.wstate"); to=$(sq_get "$k.wto"); uuid=$(sq_get "$k.wuuid"); pid=$(sq_get "$k.wpid")
        next=$(sq_get "$k.wnext"); tries=$(sq_get "$k.wtries")
    else _sq_w "$k" wmark "$mark" wstate "" wto "" wuuid "" wpid "" wnext "" wtries "" || return 0; fi
    case "$st" in
        told|unknown|gaveup) return 0 ;;
        sent)   # never a second copy: again only when the transcript can be read, lacks it, and nothing can still be queued there
            _sq_seen "$uuid" "$mark"; rc=$?
            [ "$rc" != 0 ] || { _sq_window_told "$k" "$sess" "$to"; return 0; }
            [ "$rc" = 1 ] && [ "${next:-0}" -le "$now" ] || return 0
            ! _sq_local "$to" || [ "$SQL_PID" != "$pid" ] || [ "$SQL_STATUS" = idle ] || return 0 ;;
        *) [ "${next:-0}" -le "$now" ] || return 0 ;;
    esac
    # after SALA_ALERT_MESSAGE_TRIES tries no more messages, the job alert alone; as many tries at that, then given up
    if [ "${tries:-0}" -ge $(( SALA_ALERT_MESSAGE_TRIES * 2 )) ]; then
        _sq_w "$k" wstate gaveup; sq_log "stuck: the alert about the window of $sess did not arrive in $tries tries: given up for this window"; return 0
    fi
    _sq_w "$k" wtries $(( ${tries:-0} + 1 )) wnext $(( now + SALA_ALERT_MESSAGE_AFTER )) || return 0
    local -a list=()
    [ "${tries:-0}" -ge "$SALA_ALERT_MESSAGE_TRIES" ] || IFS=$' \t\n,' read -r -d '' -a list <<<"$back $fallback"
    n=0
    for to in ${list[@]+"${list[@]}"}; do
        n=$(( n + 1 )); [ "$n" = 1 ] || [ "$to" != "$back" ] || continue   # the back agent once, on its own board
        [ "$to" != "$sess" ] || continue
        if _sq_local "$to"; then
            ! _sq_seen "$SQL_UUID" "$mark" || { _sq_window_told "$k" "$sess" "$to"; return 0; }
            _sq_w "$k" wstate sent wto "$to" wuuid "$SQL_UUID" wpid "$SQL_PID" || return 0
            if ! session_push "$SQL_SOCK" "$text" >/dev/null 2>&1; then
                _sq_w "$k" wstate ""; sq_log "stuck: the alert to $to about $sess did not go into its inbox"; continue
            fi
            for (( i = 0; i < SALA_WINDOW_ALERT_SEEN * 2; i++ )); do
                ! _sq_seen "$SQL_UUID" "$mark" || { _sq_window_told "$k" "$sess" "$to"; return 0; }
                sleep 0.5
            done
            sq_log "stuck: the alert to $to about $sess is not in its transcript yet: not marked told, looked for again"; return 0
        fi
        c=$(stackshot_client) || { _sq_w "$k" wstate ""; sq_log "stuck: the alert to $to about $sess was not sent: no stackshot client on this machine"; continue; }
        local -a on=(); [ "$to" != "$back" ] || [ -z "$board" ] || on=(--board "$board")
        _sq_w "$k" wstate unknown wto "$to" || return 0   # before the call: a sender that dies sends nothing twice
        out=$(printf '%s\n' "$text" | timeout -k 5 "$SALA_ALERT_SEND_TIMEOUT" python3 -I "$c" message "$to" - --sender sala-watch ${on[@]+"${on[@]}"} 2>&1); rc=$?
        [ "$rc" != 0 ] || { _sq_window_told "$k" "$sess" "$to"; return 0; }
        why=$(grep -m1 '^\[[0-9]' <<<"$out" || tail -n 1 <<<"$out"); why=${why:0:200}
        if ! _alert_refused "$rc" "$why"; then
            sq_log "stuck: the alert to $to about $sess got no answer (exit $rc): not marked told; whether it arrived cannot be checked from here, so it is not sent again: $why"; return 0
        fi
        _sq_w "$k" wstate ""; sq_log "stuck: the alert to $to about $sess was refused (exit $rc): $why"
    done
    # nothing took it: the job alert. The claim lets it follow a rename, or end, as the plain message's does (_sq_tell_ended)
    claim="${BASHPID:-$$}.$RANDOM.$RANDOM"
    ( flock -w 30 8 || exit 1; [ "$(sq_get "$k.hash")" = "$hash" ] && sq_set "$k.claim" "$claim" ) 8>>"$SQ_STATE.lock" || return 0
    rc=0; alert_job question "$sess" || rc=1
    ( flock -w 30 8 || exit 0; _sq_tell_ended "$k" "$sess" "$claim" ) 8>>"$SQ_STATE.lock"
    if [ "$rc" = 0 ]; then
        _sq_w "$k" wstate told; sq_log "stuck: nobody could be told about the window of $sess: filed as job alert $ALERT_UNIT"
    else _sq_w "$k" wstate ""; fi
}
# claimed before the send, so a sender that dies sends nothing twice
_sq_tell_claim() {  # <key prefix> <hash> <token> — under the stuck lock: the question still stands and nobody has it
    [ "$(sq_get "$1.hash")" = "$2" ] && [ "$(sq_get "$1.told")" != "$2" ] &&
        sq_set "$1.told" "$2" && sq_set "$1.claim" "$3"
}
_sq_tell_refused() {  # <key prefix> <hash> <session> — under the stuck lock
    local t n=0
    [ "$(sq_get "$1.hash")" = "$2" ] || return 0
    t=$(sq_get "$1.telltries"); [ "${t%:*}" != "$2" ] || n=${t##*:}
    n=$(( n + 1 )); sq_set "$1.telltries" "$2:$n"
    if [ "$n" -ge "$SALA_ALERT_MESSAGE_TRIES" ]; then sq_set "$1.tellnext" ""; sq_log "stuck: the message about $3 was refused $n times: given up for this question"
    else sq_set "$1.told" ""; sq_set "$1.tellnext" $(( $(date +%s) + SALA_ALERT_MESSAGE_AFTER )); sq_log "stuck: the message about $3 was not sent: tried again in $SALA_ALERT_MESSAGE_AFTER s"; fi
}
# What a send finds once it is over, filed or not (a job-failed that failed may have arrived). A session still at a
# question keeps the alert; one renamed meanwhile (the claim's token now under another key) takes it along; else the
# question has ended. Never matched by what the screen showed: two sessions can show one dialog from the same tick on.
_sq_tell_ended() {  # <key prefix> <session> <token> — under the stuck lock
    local k2
    [ -z "$(sq_get "$1.hash")" ] || return 0
    k2=$(awk -F= -v t="$3" '$1 ~ /\.claim$/ && $2 == t {print substr($1, 1, length($1) - 6); exit}' \
        "$SQ_STATE" 2>/dev/null)
    if [ -n "$k2" ]; then alert_job_rename "$2" "${k2#s.}"; else alert_job_over question "$2"; fi
}
sq_tell_run() {  # `sala watch --tell`: sends what the ticks wrote down; the stuck lock is held only to claim and to record
    local f hash sess k text to claim rc
    alert_job_flush   # first: an ended question's job-ok goes before the next one's job-failed
    for f in "$SQ_TELL_DIR"/*; do
        [ -e "$f" ] || continue
        case "${f##*/}" in window.*) sq_window_send "$f"; continue ;; esac
        { IFS= read -r hash; IFS= read -r sess; IFS= read -r k; text=$(cat); } < "$f"
        rm -f "$f"
        claim="${BASHPID:-$$}.$RANDOM.$RANDOM"; rc=0
        ( flock -w 30 8 || exit 1; _sq_tell_claim "$k" "$hash" "$claim" ) 8>>"$SQ_STATE.lock" || continue
        to=$(alert_message "$sess" "$text" question) || rc=1
        ( flock -w 30 8 || exit 0; _sq_tell_ended "$k" "$sess" "$claim" ) 8>>"$SQ_STATE.lock"
        if [ "$rc" = 0 ]; then
            ( flock -w 30 8 || exit 0; sq_set "$k.tellnext" ""; sq_log "stuck: told $to about $sess" ) 8>>"$SQ_STATE.lock"
        else
            ( flock -w 30 8 || exit 0; _sq_tell_refused "$k" "$hash" "$sess" ) 8>>"$SQ_STATE.lock"
        fi
    done
    alert_job_flush
}
sq_log() { if declare -F wlog >/dev/null 2>&1; then wlog "$@"; else echo "[$(date -Is)] $*" >> "${WLOG:-$SALA_LOG_DIR/salamander-watch.log}"; fi; }   # the watch's own log, from the hook too
# sq_compose <session> <claude pid> <summary> → SQ_HL and SQ_B (the post's headline and bullets): the one wording of the 90 s
# post and of the instant alert
sq_compose() {
    local url; url=$(session_url "$1" "$(registry_field "$2" bridgeSessionId 2>/dev/null | grep -v '^null$')")
    SQ_HL="⚠️ *$1 is waiting for an answer in its terminal*"
    # "sala" is the web UI's name (Wed Oct 14th 2026: the web UI took the name sala), the one the owner sees in the page
    SQ_B=("it asks: $3" "${url:+answer it in sala: $url}" "until then the session does nothing, and sala types nothing into a pane that shows a question")
}
# THE YOUR MOVE ROW: the same moment that posts the notice also opens a stackshot "Your move" row for the owner
# (`client.py post terminal-prompt open`), and the pane's leaving the wait closes it (`… clear`). stackshot's side may not exist on
# this box yet: a call that fails is logged to the sala log and never touches the notice, its retry or its dedup. The state keeps
# s.<session>.row (1 = the row is open; 2 to 4 = that many clears have failed and are tried again), .pane and .sess beside it.
: "${SALA_STUCK_SENDER:=sala-stuck}"
sq_row_run() {  # <open|clear> <client args…> → 0 when stackshot took the call; its answer goes to the sala log, never to the notice
    local verb=$1 c out rc; shift
    c=$(stackshot_client) || { sq_log "stuck: terminal-prompt $verb: no stackshot client.py on this box (SALA_STACKSHOT_CLIENT, SALA_STACKSHOT_DIR/stackshot/fleet/client.py)"; return 1; }
    out=$(timeout "${SALA_STUCK_ROW_TIMEOUT:-10}" python3 "$c" post terminal-prompt "$verb" "$@" --sender "$SALA_STUCK_SENDER" 2>&1 </dev/null); rc=$?
    # the client's own lines first, so a library's warnings never push the server's refusal past the bound
    out=$(grep '^stackshot:' <<< "$out"; grep -v '^stackshot:' <<< "$out")
    out=${out//$'\n'/ }; out=${out:0:4000}
    if [ "$rc" = 0 ]; then sq_log "stuck: terminal-prompt $verb ok${out:+: $out}"; return 0; fi
    sq_log "stuck: terminal-prompt $verb failed (exit $rc)${out:+: $out}"; return 1
}
sq_row_open() {  # <session> <key prefix> <pane id> <summary> — opens (or updates) the session's row; row=1 in the state once stackshot took it
    on_fleet_server || return 0   # no board row for a pane on another tmux server (sq_send logged why)
    local q; q=$(printf '%s' "$4" | tr -s '[:space:]' ' '); q=${q:0:200}   # one line, 200 characters at most (stackshot's TERMINAL_PROMPT_Q_MAX)
    # `--question` and its text are two arguments: client.py cuts `--name value` pairs out of argv, so `--question=…` is left over and
    # prints the usage (exit 1; seen on the first live run), while a text starting with "-" is fine, taken from the next slot as it is
    # the row goes to the board the session is on (the roster; no flag for the default board), and its clear to the same one (.board).
    # `--board` goes before `--question`: client.py takes `--board` out first and reads the argument after a text starting with "--" as that text's value
    local b; b=$(roster_run python3 -I "$SALA_ROSTER_PY" board-of "$1" 2>/dev/null)
    sq_row_run open --session "$1" ${b:+--board "$b"} --question "$q" || return 0
    sq_set "$2.row" 1; sq_set "$2.pane" "$3"; sq_set "$2.sess" "$1"; sq_set "$2.board" "$b"
}
sq_row_clear() {  # <session> <key prefix> — closes the session's open row, when it has one (a failed clear keeps it for the next try)
    local row board
    sq_get_r row "$2.row"; [ -n "$row" ] || return 0; sq_get_r board "$2.board"
    sq_row_run clear --session "$1" ${board:+--board "$board"} && sq_set "$2.row" ""
    return 0
}
# sq_item_step <session> <key prefix> <pane> <hash> <summary> — the ONE item a posted window gets. With SALA_CHOICE_BOARD on, the
# choice card is that item where one can be raised (sq_board_step), and no "Your move" row stands beside it; where none can (a window
# that recommends no option or that the card readers do not take, a raise the board refused every try) the row is the item. With the
# board path off the row is it. .rowhash is the window a row was opened for, so it opens once. Under SQ_BOARD_DEFER (the hook) the
# watch's next tick decides.
sq_item_step() {
    local sess=$1 k=$2 pane=$3 hash=$4 sum=$5 item bskip t rh
    if sq_board_on && on_fleet_server && [[ $hash =~ ^[0-9a-f]{16}$ ]]; then
        [ -z "${SQ_BOARD_DEFER:-}" ] || return 0
        sq_board_step "$sess" "$k" "$pane" "$hash" "$sum"
        sq_get_r item "$k.bitem"
        if [ -n "$item" ]; then sq_row_clear "$sess" "$k"; return 0; fi
        sq_get_r bskip "$k.bskip"; sq_get_r t "$k.btries"
        [ "$bskip" = "$hash" ] || { [ "${t%%:*}" = "$hash" ] && [ "${t#*:}" -ge "${SALA_CHOICE_TRIES:-3}" ]; } || return 0
    fi
    sq_get_r rh "$k.rowhash"; [ "$rh" != "$hash" ] || return 0
    sq_set "$k.rowhash" "$hash"
    sq_row_open "$sess" "$k" "$pane" "$sum"
}
sq_settle() {  # <session> <key prefix> — the pane shows no question any more: close its row and its board item and drop its record (a failed clear or close keeps what the retry needs, four tries at most)
    local sess=$1 k=$2 row pane bpend bpendn board
    sq_board_retire "$sess" "$k" "moot: the window was answered in the terminal, so nothing was typed; a tap now is too late"   # one flush of the close per tick, made inside the retire
    sq_get_r bpend "$k.bpend"; sq_get_r bpendn "$k.bpendn"
    sq_get_r row "$k.row"; sq_get_r pane "$k.pane"; sq_get_r board "$k.board"
    if [ -n "$row" ]; then
        [[ $row =~ ^[0-9]+$ ]] || row=1
        if sq_row_run clear --session "$sess" ${board:+--board "$board"}; then row=""
        elif [ "$row" -ge 4 ]; then sq_log "stuck: terminal-prompt clear for $sess given up after $row tries"; row=""
        else row=$(( row + 1 )); fi
    fi
    [ -z "$(sq_get "$k.tellnext")" ] || sq_log "stuck: $sess left its question before the message about it could be sent"
    sq_drop "$k"
    alert_job_over question "$sess"   # after the drop: a flush that runs now must not read the question as still up
    [ -z "$row" ] || { sq_set "$k.row" "$row"; sq_set "$k.board" "$board"; }
    [ -z "$bpend" ] || { sq_set "$k.bpend" "$bpend"; sq_set "$k.bpendn" "$bpendn"; }
    [ -z "$row$bpend" ] || { sq_set "$k.pane" "$pane"; sq_set "$k.sess" "$sess"; }
}
sq_row_hook() {  # <pane id> — a PostToolUse / Stop hook ran in this pane (run under the stuck lock): when it holds a row and shows no question, settle it
    local l kk k="" r sess
    while IFS= read -r l; do
        case $l in s.*.pane="$1") kk=${l%%=*}; k=${kk%.pane}; break ;; esac
    done < "$SQ_STATE" 2>/dev/null
    [ -n "$k" ] || return 0
    [ -n "$(sq_get "$k.row")" ] || return 0
    if r=$(sq_read "$1") && [ -n "$r" ]; then return 0; fi   # another tool finished while a dialog still holds the pane: the row stays
    sess=$(sq_get "$k.sess"); sq_settle "${sess:-${k#s.}}" "$k"
}
# sq_instant <session> <pane id> <claude pid> <notification type> <notification message> [dry] — the Notification hook's alert,
# run under the stuck lock. Claude Code raises permission_prompt only once a prompt has waited about 6 s with no keystroke, which
# is the wait the 90 s post needs a tick for. The dialog is read off the pane exactly as the watch reads it (sq_read), so the
# episode is the watch's own: this writes the same keys (hash, since, posted, tries) and the watch, finding the question
# posted, stays silent. The post goes out through the path the watch uses (sq_send: SALA_NOTIFY_CMD, else SALA_WATCH_NOTIFY_CMD).
# A screen sq_read cannot read (a dialog SALA_PROMPT_RE does not know) is still alerted, on the notification's own words, under a
# hash of its own. With SQ_BOARD_DEFER set (the hook sets it) the board step is not run here: the post is the alert, and the watch's next
# tick, finding the question posted, takes the board step, so the hook never waits on the board's client. A post the notify command refuses is left as the watch's retry (posted empty, tries 1): its next tick sends it.
sq_instant() {
    local sess="$1" pane="$2" pid="$3" ntype="$4" msg="$5" dry="${6:-}" now k r hash sum prev since posted tries rc
    now=$(date +%s); k=$(sq_key "$sess")
    pane_exit_dialog "$pane" && return 0   # the exit dialog is sala's to answer (sq_exit_dialog, at the watch's tick), not an alert
    sq_heal_covers "$sess" "$k" "$pane" && return 0   # the dialogs sala answers too (sq_heal, at the watch's tick)
    if r=$(sq_read "$pane") && [ -n "$r" ]; then hash=${r%%$'\t'*}; sum=${r#*$'\t'}
    else
        sum=$(printf '%s' "${msg:-$ntype}" | scrub_text | tr -s '[:space:]' ' ' | cut -c1-200)
        hash="n$(printf '%s|%s|%s' "$ntype" "$sum" "$(( now / 300 ))" | sha1sum | cut -c1-15)"   # no dialog to hash: the type and the words, per five minutes
    fi
    prev=$(sq_get "$k.hash"); posted=$(sq_get "$k.posted"); since=$(sq_get "$k.since"); tries=$(sq_get "$k.tries")
    if [ "$prev" = "$hash" ] && [ -n "$posted" ]; then
        [ -n "$dry" ] && echo "$sess: this question is posted already (by the watch or an earlier alert); nothing to send"
        [ -n "$dry" ] || sq_item_step "$sess" "$k" "$pane" "$hash" "$sum"
        return 0
    fi
    [ "$prev" = "$hash" ] || { since=$now; tries=0; }
    sq_compose "$sess" "$pid" "$sum"
    if [ -n "$dry" ]; then echo "would post for $sess (instant, $ntype):"; sala_post_text "$SQ_HL" "${SQ_B[@]}" | sed 's/^/    /'; return 0; fi
    sq_set "$k.hash" "$hash"; sq_set "$k.since" "${since:-$now}"
    sq_send "$SQ_HL" "${SQ_B[@]}"; rc=$?
    case "$rc" in
        0) sq_set "$k.posted" "$now"; sq_set "$k.tries" 0; sq_set "$k.instant" "$now"; sq_log "stuck: instant alert for $sess ($ntype): $sum"; sq_item_step "$sess" "$k" "$pane" "$hash" "$sum" ;;
        3) sq_set "$k.posted" "$now"; sq_set "$k.tries" 0; sq_log "stuck: $sess shows a question ($ntype), but no notify command is configured (SALA_WATCH_NOTIFY_CMD): $sum"; sq_item_step "$sess" "$k" "$pane" "$hash" "$sum" ;;
        *) sq_set "$k.posted" ""; sq_set "$k.tries" $(( ${tries:-0} + 1 )); sq_log "stuck: the instant alert for $sess failed (exit $rc) — the watch tries again at its next tick" ;;
    esac
    return 0
}

# THE BOARD-DECISION PATH (docs/stuck-question-recovery.md, *A choice window answered from the board*). A pane stuck on a numbered,
# single-select choice window that nobody is watching gets ONE board item whose options are the window's own labels, through the parked
# question seam (contrib/question-board.py choice-raise / choice-answer / choice-close; stackshot's `post question`, `get answer` and
# `post question-close`). The owner's pick is typed into the window as its number, and only when (a) nobody is at the pane now
# (pane_watched) and (b) the window is the one the item was raised for (the same hash) and the label is one of the window's options as
# it is now. Anything else presses nothing: a window that changed has its item closed and raised again, a watched pane is held and asked
# again at the next tick, and no wait ever ends in a press. A pane that leaves the window by hand has its item closed (sq_settle).
# Both the 90 s watch (sq_locked) and the instant alert (sq_instant) call the one step, sq_board_step, under the stuck lock.
# State beside .row/.pane/.sess: .bitem (the open item), .breq (its request id), .bhash (the window it was raised for; kept after the
# press, so one window is raised once), .bnonce, .btries, .bskip, .bnote, and .bpend/.bpendn (a close that has not gone through yet).
# Off unless SALA_CHOICE_BOARD is on: the key is a destructive action.
: "${SALA_CHOICE_BOARD:=off}"
: "${SALA_CHOICE_SENDER:=sala-choice}"
sq_board_on() { case "$SALA_CHOICE_BOARD" in 1|on|yes|true) return 0;; esac; return 1; }
# sq_options <pane> → what the numbered window offers, as rows of tab-separated fields (nothing and exit 1 when the pane shows none):
#   skip<TAB><why>                 a window the board path never answers: a multi-select, a count that does not match the numbers, fewer
#                                   than 2 or more than 6 options, a label that is empty or collides with another after it is cut to 40
#                                   characters
#   ok<TAB>choice|preview          then focus<TAB><the focused number> and opt<TAB><number><TAB><label><TAB><its description> per option, in
#                                   the order the window draws them (a label is cut to 40 characters, a "=" in it turned to "-")
sq_options() {
    tmux capture-pane -p -t "$1" 2>/dev/null | python3 -c "$SALA_SCRUB_PY"'
import re, sys
P = "❯"; SIDES = "│┃|"; BLOCK = "▁-█▔"
raw = sys.stdin.read().split("\n")
lines = [l.replace(" ", " ").strip().strip(SIDES).strip() for l in raw]
opt = re.compile(r"^(?:" + P + r"\s*)?([1-9])\.\s+\S")
frame_re = re.compile(r"^(\s*(?:" + P + r"\s*)?1\.\s+\S.*?\s{3,})┌(─+)┐$")
rule = lambda l: re.fullmatch(r"[\s─━═╭╮┌┐╰╯└┘" + BLOCK + r"]{3,}", l) is not None
col = lambda s: re.sub(r"\s+", " ", s).strip()
def skip(why):
    print("skip\t" + why); sys.exit(0)
if any(re.match(r"^(?:" + P + r"\s*)?[1-9]\.\s+\[[ ✔xX]\]\s*\S", l) for l in lines): skip("multi-select")
focused = next((i for i in range(len(lines) - 1, -1, -1) if lines[i].startswith(P) and opt.match(lines[i])), None)
if focused is None: sys.exit(1)
top = next((i for i in range(focused - 1, -1, -1) if rule(raw[i].strip())), -1) + 1
foot = []
for l in reversed(lines):
    if l: foot.insert(0, l)
    elif foot: break
words = " ".join(" ".join(foot).split())
start, frame = None, None
for i in range(top, len(raw)):
    frame = frame_re.match(raw[i].rstrip())
    if frame: start = i; break
preview = frame is not None and words.startswith("Enter to select") and "n to add notes" in words
if frame is not None and not preview: skip("a numbered row beside a box that is no question preview")
idx, cells = [], {}
if preview:
    cut = len(frame.group(1))
    for i in range(start, len(raw)):
        left = raw[i][:cut].replace(" ", " ").strip().strip(SIDES).strip()
        m = opt.match(left)
        if m and m.group(1) == str(len(idx) + 1): idx.append(i); cells[i] = left
        else: break
    focus = next((str(n + 1) for n, i in enumerate(idx) if cells[i].startswith(P)), None)
    if focus is None: sys.exit(1)
    texts = [cells[i] for i in idx]; descs = [[] for _ in idx]
else:
    for i in range(top, len(lines)):
        m = opt.match(lines[i])
        if not m: continue
        if m.group(1) == str(len(idx) + 1): idx.append(i)
        elif i <= focused: idx = [i] if m.group(1) == "1" else []
        else: break
    if not idx or focused not in idx: sys.exit(1)
    if any(opt.match(lines[i]) and i not in idx for i in range(top, len(lines))): skip("the numbers do not match the options")
    if any(lines[i].startswith(P) for i in range(idx[-1] + 1, len(lines))): skip("a prompt box under the window")
    focus = str(idx.index(focused) + 1)
    texts, descs = [], []
    for n, i in enumerate(idx):
        texts.append(lines[i]); d = []
        end = idx[n + 1] if n + 1 < len(idx) else len(lines)
        for j in range(i + 1, end):
            if not lines[j] or rule(raw[j].strip()): break
            d.append(lines[j])
        descs.append(d)
if not 2 <= len(idx) <= 6: skip("%d options (the board takes 2 to 6)" % len(idx))
rows, seen, shown = [], set(), set()
for n, t in enumerate(texts):
    body = re.sub(r"^(?:" + P + r"\s*)?[1-9]\.\s+", "", t)
    parts = re.split(r"\s{2,}", body, maxsplit=1)
    raw = col(parts[0]).replace("=", "-")   # the collision check reads the label as the window draws it; only what is sent goes through the scrub
    if len(raw) > 40: raw = raw[:39].rstrip() + "…"
    if not raw or raw.lower() in seen: skip("a label is empty or collides with another once cut to 40 characters")
    seen.add(raw.lower())
    # the label, its own description and the lines under it are read together (a label can end in NAME= with the value on the next line), then split back
    own = col(parts[1]) if len(parts) > 1 else ""
    sl = scrub_lines([col(parts[0])] + ([own] if own else []) + descs[n])
    label = sl[0].replace("=", "-"); desc = col(" ".join(sl[1:]))
    if len(label) > 40: label = label[:39].rstrip() + "…"
    if label.lower() in shown: label = label[:34].rstrip() + " (%d)" % (n + 1)   # two labels that read the same once masked stay two rows
    shown.add(label.lower()); rows.append((str(n + 1), label, desc[:160]))
print("ok\t" + ("preview" if preview else "choice")); print("focus\t" + focus)
for n, label, desc in rows: print("opt\t%s\t%s\t%s" % (n, label, desc))
'
}
sq_opts_load() {  # <pane> → SQ_OPT_STATUS (ok|skip), SQ_OPT_WHY, SQ_OPT_KIND, SQ_OPT_FOCUS, SQ_OPT_N[] and SQ_OPT_L[] (numbers and labels in the window's order), SQ_OPT_ROWS (the opt rows); 1 when the pane shows no numbered window
    local out t a b c
    SQ_OPT_STATUS=""; SQ_OPT_WHY=""; SQ_OPT_KIND=""; SQ_OPT_FOCUS=""; SQ_OPT_N=(); SQ_OPT_L=(); SQ_OPT_ROWS=""
    out=$(sq_options "$1") && [ -n "$out" ] || return 1
    while IFS=$'\t' read -r t a b c; do
        case $t in
            skip) SQ_OPT_STATUS=skip; SQ_OPT_WHY=$a ;;
            ok) SQ_OPT_STATUS=ok; SQ_OPT_KIND=$a ;;
            focus) SQ_OPT_FOCUS=$a ;;
            opt) SQ_OPT_N+=("$a"); SQ_OPT_L+=("$b"); SQ_OPT_ROWS+="opt"$'\t'"$a"$'\t'"$b"$'\t'"$c"$'\n' ;;
        esac
    done <<< "$out"
    [ -n "$SQ_OPT_STATUS" ]
}
# THE PERMISSION CARD (docs/stuck-question-recovery.md, *A permission dialog answered from the board*). With the board path on, a pane that shows
# a permission dialog gets the same kind of item, with two buttons and no others: Allow once (the dialog's "Yes" row) and Deny (its "No" row);
# the "don't ask again" row is never offered. The item's text carries the command and the file it touches, secrets masked. A dialog that
# touches a protected place (the surfaces lib/permissions.py never auto-approves) needs a second tap: the first one only arms it (barm, the
# time, with the screen's hash in barmh: an arm counts only for that screen) and raises a second item, "Confirm allow", good for SALA_PERM_ARM seconds (300); a second tap later than that arms again.
: "${SALA_PERM_ARM:=300}"
# sq_perm_read <pane> → rows for sq_perm_load, or exit 1 when the screen is no permission dialog this reader takes (the title "Do you want to…"
# right above numbered rows, one of them exactly "Yes" and one "No"); prints yes/no (the row numbers), tool, cmd (the dialog's text above its
# title, masked, one line), file (the paths in it, masked), prot (why it is protected, empty when it is not; lib/permissions.py's own rules)
# and summary (masked). Whether the dialog fills the screen's tail is sq_heal_tail's call, made first by sq_perm_load.
sq_perm_read() {
    tmux capture-pane -p -t "$1" 2>/dev/null | SALA_ROOT="$SALA_ROOT" python3 -c "$SALA_SCRUB_PY"'
import importlib.util, os, re, sys
_scrub = scrub
_V = r"(?:\\+\"[^\"\\]*\\*\"|\"[^\"]*\"|\x27[^\x27]*\x27|[^\s&\"\x27`;|,})]+)"   # one value, quoted (a quote a shell string escapes too) or bare
def premask(s):   # forms the shared scrub misses, read before it runs (it would take the scheme word after Authorization for the value)
    s = re.sub(r"(?i)\b(cookie\s*:\s*)[^\"\x27\r\n]+", r"\1…", s)   # Cookie: and Set-Cookie: take every pair up to the closing quote or the end of the line
    s = re.sub(r"(?i)\b(authorization\s*[=:]\s*)[^\"\x27\r\n]+", r"\1…", s)   # any scheme, a Digest line response= and nonce= with it
    s = re.sub(r"(?i)\b(bearer\s+)[A-Za-z0-9._~+/=-]{6,}", r"\1…", s)
    s = re.sub(r"(?i)\b(basic\s+)(?=[A-Za-z0-9+/._-]*[0-9=+/])[A-Za-z0-9+/=._-]{6,}", r"\1…", s)
    s = re.sub(r"(?i)\b([A-Za-z0-9_.-]{0,60}(?:password|passwd|passphrase|pwd|pass|secret|token|api[_-]?key|key|response|cnonce|nonce)s?\\*[\"\x27]?\s*[:=]\s*)" + _V, r"\1…", s)
    s = re.sub(r"(?i)(?<![A-Za-z0-9])((?:password|passwd|passphrase|pwd|pass|secret|token|api[_-]?key|key)s?\s+)(?![/.~-])(?=[^\s]*\d)[^\s\"\x27&;|,)}]{8,}", r"\1…", s)   # a secret word, a space, then a word of 8 or more with a digit
    s = re.sub(r"(?i)((?<![A-Za-z0-9_-])(?:(?:--user|--proxy-user)(?:\s+|=)|-u\s*))(?:\"[^\"]*:[^\"]*\"|\x27[^\x27]*:[^\x27]*\x27|[^\s:\"\x27]+:[^\s\"\x27]+)", r"\1…", s)
    return re.sub(r"(\b[A-Za-z][A-Za-z0-9+.-]*://[^\s/:@\"\x27]+:)[^\s/@\"\x27]+@", r"\1…@", s)
def mask(s):
    s = _scrub(premask(s))
    s = re.sub(r"(?i)(?<![A-Za-z0-9_])(c|s|code|state)=[^\s&\"]*", lambda m: m.group(1) + "=…", s)
    return re.sub(r"(?<![A-Za-z0-9+=_/.-])(?=[A-Za-z0-9_-]*\d)(?=[A-Za-z0-9_-]*[A-Za-z])[A-Za-z0-9_-]{24,}(?![A-Za-z0-9+=_/.-])", "…", s)
# The pane wraps a long line mid-word, so a secret can be cut in two by a line break: mask reads the lines joined every way a wrap can cut them (scrub_lines, common.sh).
redact = lambda lines: scrub_lines(lines, mask)
side = lambda l: re.sub(r"\s+", " ", l[:4000].replace("\xa0", " ").replace("│", " ").replace("┃", " ")).strip()   # a line is read to 4000 characters: the log keeps a cut anyway, and the key-name pattern is quadratic in a long run of name characters
ls = [side(l) for l in sys.stdin.read().split("\n")]
nb = [i for i, l in enumerate(ls) if l][-30:]
t = next((i for i in reversed(nb) if ls[i].startswith("Do you want to ")), None)
if t is None: sys.exit(1)
rows = []
for i in nb:
    if i <= t: continue
    m = re.match(r"^(?:❯\s*)?([0-9]+)\.\s+(.+)$", ls[i])
    if not m: break
    rows.append((m.group(1), m.group(2).strip()))
yes = [n for n, x in rows if x.lower() == "yes"]
no = [n for n, x in rows if re.match(r"no(,| \(|$)", x.lower())]
if len(yes) != 1 or len(no) != 1: sys.exit(1)
rule = lambda l: re.fullmatch(r"[\s─━═╭╮┌┐╰╯└┘▁█▔-]{3,}", l)
body = []
for i in reversed([j for j in nb if j < t]):
    if rule(ls[i]) or len(body) >= 40: break
    body.append(ls[i])
body.reverse()
hdr = re.compile(r"^(Bash|PowerShell|Edit|Update|Create|Write|Read|Fetch|Notebook|Delete|Search|Tool use)", re.I)
red = redact(body)   # every line as it may be shown: a secret the pane wrapped is gone whole
h = min([i for i, l in enumerate(body) if hdr.match(l)], default=None)
header = body[h] if h is not None else ""
rheader = red[h] if h is not None else ""
if h is not None: body = body[h + 1:]; red = red[h + 1:]
hl = header.lower()
tool = "Bash" if hl.startswith(("bash", "powershell")) else "Edit" if hl.startswith(("edit", "update")) else "Write" if hl.startswith(("create", "write")) else "Read" if hl.startswith("read") else ""
pi = next((i for i, l in enumerate(body) if " " not in l and ("/" in l or "." in l)), None)
path = body[pi] if pi is not None else ""
prot = "nothing readable above the question" if not body else ""
try:
    sp = importlib.util.spec_from_file_location("sala_permissions", os.path.join(os.environ.get("SALA_ROOT", ""), "lib", "permissions.py"))
    P = importlib.util.module_from_spec(sp); sp.loader.exec_module(P)
    # the pane wraps a long line mid-word, so a path can be cut by the join: the rules read the lines joined with a space and joined with nothing, and either one protected is protected
    for raw in (" ".join(body), "".join(body)):
        if tool == "Bash": d = {"tool_name": "Bash", "tool_input": {"command": raw}}
        elif tool and path: d = {"tool_name": tool, "tool_input": {"file_path": path}}
        else: d = {"tool_name": "PermissionDialog", "tool_input": {"text": raw}}
        ok, why = P.decide(d)
        if not ok and not prot: prot = why
        if tool != "Bash" and tool and path:
            ok, why = P.decide({"tool_name": "PermissionDialog", "tool_input": {"text": raw}})
            if not ok and not prot: prot = why
except Exception:
    prot = prot or "the permission rules could not be read"
lines = red
cmd = " ⏎ ".join(lines)
if len(cmd) > 1400: cmd = cmd[:1399] + "…"
files = [red[pi]] if tool and path else []
if not files:
    for l in lines:
        for tok in re.split(r"[\s\x27\"`;|&<>(),=]+", l):
            if tok and not tok.startswith(("-", "http")) and len(tok) < 200 and ("/" in tok or tok.startswith(".") or re.search(r"\.[A-Za-z0-9]{1,6}$", tok)) and tok not in files: files.append(tok)
summary = (rheader or "Permission") + " · " + (lines[0] if lines else "")
print("yes\t" + yes[0]); print("no\t" + no[0]); print("tool\t" + rheader); print("cmd\t" + cmd)
print("file\t" + ", ".join(files[:8])); print("prot\t" + prot); print("summary\t" + summary[:120])
'
}
# sq_perm_load <pane> → 0 and SQ_PERM_YES, SQ_PERM_NO (the rows' numbers as the screen shows them now), SQ_PERM_TOOL, SQ_PERM_CMD, SQ_PERM_FILE,
# SQ_PERM_PROT and SQ_PERM_SUMMARY when the pane's tail is a permission dialog: sq_heal_tail's strict rule (the title, its numbered rows in one run
# with a cursor on one, the footer as the very last line), the title being the line right above the rows. Else 1 (a permission dialog quoted
# above another dialog, one without a footer, any other screen); 2 when the pane could not be read at all (nothing is known of the screen then).
sq_perm_load() {
    local out t a
    SQ_PERM_YES=""; SQ_PERM_NO=""; SQ_PERM_TOOL=""; SQ_PERM_CMD=""; SQ_PERM_FILE=""; SQ_PERM_PROT=""; SQ_PERM_SUMMARY=""
    tmux capture-pane -p -t "$1" >/dev/null 2>&1 || return 2   # the pane could not be read: neither a dialog nor a screen without one
    sq_heal_tail "$1" '^ *Do you want to ' 'Esc to cancel|Enter to select' >/dev/null || return 1
    out=$(sq_perm_read "$1") && [ -n "$out" ] || return 1
    while IFS=$'\t' read -r t a; do
        case $t in yes) SQ_PERM_YES=$a;; no) SQ_PERM_NO=$a;; tool) SQ_PERM_TOOL=$a;; cmd) SQ_PERM_CMD=$a;; file) SQ_PERM_FILE=$a;; prot) SQ_PERM_PROT=$a;; summary) SQ_PERM_SUMMARY=$a;; esac
    done <<< "$out"
    [ -n "$SQ_PERM_YES" ] && [ -n "$SQ_PERM_NO" ]
}
# sq_perm_lookalike <pane> → 0 when the screen says "Do you want to" and a row (SQ_OPT_L, loaded) offers a standing grant: no item for it
sq_perm_lookalike() {
    local l
    tmux capture-pane -p -t "$1" 2>/dev/null | tail -n 30 | grep -q 'Do you want to ' || return 1
    for l in "${SQ_OPT_L[@]}"; do case "${l,,}" in "yes, and"*|"yes, during"*|"yes, allow"*|*"ask again"*|*"keep allowing"*) return 0;; esac; done
    return 1
}
sq_perm_rows() {  # <perm|protected|confirm> → the rows the raise seam reads for the card (sq_perm_load has run)
    local what="Request (${SQ_PERM_TOOL:-unknown})" l1 l2
    case "$SQ_PERM_TOOL" in [Bb]ash*|[Pp]ower[Ss]hell*) what=Command;; esac
    printf 'mode\t%s\ndetail\t%s: %s\ndetail\tFile: %s\n' "$1" "$what" "${SQ_PERM_CMD:-none readable}" "${SQ_PERM_FILE:-none seen in the text}"
    [ -z "$SQ_PERM_PROT" ] || printf 'detail\tProtected place: %s\n' "$SQ_PERM_PROT"
    case "$1" in
        confirm) l1="Confirm allow"; l2="Second tap: types the Yes row into the pane now." ;;
        protected) l1="Allow once"; l2="First tap: arms it; a second item asks for the confirming tap." ;;
        *) l1="Allow once"; l2="Types the Yes row into the pane." ;;
    esac
    printf 'opt\t%s\t%s\t%s\nopt\t%s\tDeny\tTypes the No row into the pane.\n' "$SQ_PERM_YES" "$l1" "$l2" "$SQ_PERM_NO"
}
# THE FOLDER-TRUST CARD (docs/stuck-question-recovery.md, *The folder-trust dialog answered from the board*). With the board path on, a pane that
# shows the folder-trust dialog ("Do you trust the files in this folder?", or "Quick safety check: Is this a project you created or one you trust?")
# gets an item of its own with two buttons: Trust this folder (the dialog's "Yes" row) and Do not trust (exit) (its "No, exit" row, the recommended
# one). The item's text carries the folder the dialog names, masked as everything on a card is. The dialog must fill the screen's tail (sq_heal_tail:
# title, its text, exactly two numbered rows in one run, the footer as the last line), so the same words quoted above another dialog are no card.
# sq_trust_read <pane> → rows for sq_trust_load, or exit 1 when the screen is not the dialog this reader takes (exactly one row "Yes, proceed" or
# "Yes, I trust this folder" and one row "No, exit"); prints yes/no (the row numbers), folder (the path the dialog names, masked, one line, "" when
# none is shown) and summary.
sq_trust_read() {
    tmux capture-pane -p -t "$1" 2>/dev/null | python3 -c "$SALA_SCRUB_PY"'
import re, sys
_scrub = scrub
def mask(s):
    s = _scrub(s)
    s = re.sub(r"(?i)(?<![A-Za-z0-9_])(c|s|code|state)=[^\s&\"]*", lambda m: m.group(1) + "=…", s)
    return re.sub(r"(?<![A-Za-z0-9+=_/.-])(?=[A-Za-z0-9_-]*\d)(?=[A-Za-z0-9_-]*[A-Za-z])[A-Za-z0-9_-]{24,}(?![A-Za-z0-9+=_/.-])", "…", s)
side = lambda l: re.sub(r"\s+", " ", l.replace("\xa0", " ").replace("│", " ").replace("┃", " ")).strip()
ls = [side(l) for l in sys.stdin.read().split("\n")]
nb = [i for i, l in enumerate(ls) if l][-30:]
title = re.compile(r"^(Do you trust the files in this folder\?|Quick safety check: Is this a project you created or one you trust)")
t = next((i for i in reversed(nb) if title.match(ls[i])), None)
if t is None: sys.exit(1)
rows = []
for i in nb:
    if i <= t: continue
    m = re.match(r"^(?:❯\s*)?([0-9]+)\.\s+(.+)$", ls[i])
    if m: rows.append((m.group(1), m.group(2).strip()))
yes = [n for n, x in rows if re.fullmatch(r"Yes, (proceed|I trust this folder)", x)]
no = [n for n, x in rows if x == "No, exit"]
if len(rows) != 2 or len(yes) != 1 or len(no) != 1: sys.exit(1)
near = [i for i in nb if t - 6 <= i <= t + 6]
lines = scrub_lines([ls[i] for i in near], mask)   # a secret the pane wrapped is gone whole
folder = next((l for l in lines if re.fullmatch(r"(~|/)[^\s]*", l)), "")[:200]
print("yes\t" + yes[0]); print("no\t" + no[0]); print("folder\t" + folder)
print("summary\tFolder trust" + ((" · " + folder) if folder else ""))
'
}
# sq_trust_load <pane> → 0 and SQ_TRUST_YES, SQ_TRUST_NO (the rows' numbers as the screen shows them now), SQ_TRUST_FOLDER and SQ_TRUST_SUMMARY when the
# pane's tail is that dialog by the strict rule; else 1 (a quote above another dialog, one with no footer, a reworded one, any other screen).
sq_trust_load() {
    local out t a
    SQ_TRUST_YES=""; SQ_TRUST_NO=""; SQ_TRUST_FOLDER=""; SQ_TRUST_SUMMARY=""
    sq_heal_tail "$1" '^ *(Do you trust the files in this folder[?]|Quick safety check: Is this a project you created or one you trust)' 'Enter to confirm|Esc to cancel' >/dev/null || return 1
    out=$(sq_trust_read "$1") && [ -n "$out" ] || return 1
    while IFS=$'\t' read -r t a; do
        case $t in yes) SQ_TRUST_YES=$a;; no) SQ_TRUST_NO=$a;; folder) SQ_TRUST_FOLDER=$a;; summary) SQ_TRUST_SUMMARY=$a;; esac
    done <<< "$out"
    [ -n "$SQ_TRUST_YES" ] && [ -n "$SQ_TRUST_NO" ]
}
# sq_trust_lookalike <pane> → 0 when the screen's tail names the trust dialog and sq_trust_load did not take it: no item, so the ordinary choice item
# never offers a trust dialog this strict reader refused. 2.1.358's "Trust this folder?" has unnumbered rows, so sq_trust_load cannot take it; its short
# title counts only as a line of its own with the dialog's footer in the screen's last two non-blank lines.
sq_trust_lookalike() {
    local scr; scr=$(tmux capture-pane -p -t "$1" 2>/dev/null)
    tail -n 30 <<< "$scr" | grep -qE 'Do you trust the files in this folder|Is this a project you created or one you trust' && return 0
    scr=$(grep -v '^[[:space:]]*$' <<< "$scr" | tail -n 30)
    tail -n 2 <<< "$scr" | grep -q 'esc to cancel' && grep -qE '^ *Trust this folder[?] *$' <<< "$scr"
}
sq_trust_rows() {  # → the rows the raise seam reads for the card (sq_trust_load has run)
    printf 'mode\ttrust\ndetail\tFolder: %s\n' "${SQ_TRUST_FOLDER:-not shown by the dialog}"
    printf 'opt\t%s\tTrust this folder\tTypes the Yes row into the pane.\nopt\t%s\tDo not trust (exit)\tTypes the No row into the pane: the session exits.\n' "$SQ_TRUST_YES" "$SQ_TRUST_NO"
}
# sq_board_cmd <RAISE|POLL|CLOSE> → the command text of that seam, 1 when there is none. SALA_CHOICE_<verb>_CMD names it (shell text), `off`
# turns it off; unset or empty: the board script of contrib/question-board.py when the stackshot client exists.
sq_board_cmd() {
    local v m; eval "v=\${SALA_CHOICE_$1_CMD:-}"
    case "$v" in off) return 1;; '') ;; *) printf '%s' "$v"; return 0;; esac
    stackshot_client >/dev/null || return 1
    case "$1" in RAISE) m=choice-raise;; POLL) m=choice-answer;; *) m=choice-close;; esac
    printf 'python3 -I -S "$SALA_ROOT/contrib/question-board.py" %s' "$m"   # SALA_ROOT reaches the shell as an env value (sq_board_run), so no path is ever spliced into shell text
}
sq_board_run() {  # <RAISE|POLL|CLOSE> [VAR=value…] → the seam's output (stderr with it), its exit code; 3 when the seam has no command; stdin goes to it
    local cmd verb=$1 scope; shift
    cmd=$(sq_board_cmd "$verb") || return 3
    scope=${SALA_QUESTION_SCOPE:-${SALA_DEFAULT_SCOPE:-${SALA_SCOPES:-}}}; scope=${scope%% *}
    env "$@" SALA_ROOT="$SALA_ROOT" SALA_QUESTION_SCOPE="$scope" SALA_CHOICE_SENDER="$SALA_CHOICE_SENDER" SALA_STATE_DIR="$SALA_STATE_DIR" SALA_QUESTION_PROJECT="${SALA_QUESTION_PROJECT:-}" timeout -k 5 "${SALA_CHOICE_TIMEOUT:-${SQ_SEND_TIMEOUT:-25}}" sh -c "$cmd" 2>&1
}
sq_board_note() {  # <key prefix> <text> — one log line per change of what the board path says about a pane (a held press is not logged every tick)
    local old; sq_get_r old "$1.bnote"; [ "$old" != "$2" ] || return 0
    sq_set "$1.bnote" "$2"; sq_log "choice: $2"
}
sq_board_flush() {  # <session> <key prefix> — tries the close that is waiting (one slot); done, or four failed tries, clears it. A client without the verb fails here: logged, tried again at the next tick, never a press
    local sess=$1 k=$2 pend n req item why out rc
    sq_get_r pend "$k.bpend"; [ -n "$pend" ] || return 0
    req=${pend%%=*}; pend=${pend#*=}; item=${pend%%=*}; why=${pend#*=}
    sq_get_r n "$k.bpendn"; n=$(( ${n:-0} + 1 ))
    out=$(sq_board_run CLOSE SALA_CHOICE_REQUEST="$req" SALA_CHOICE_ITEM="$item" SALA_CHOICE_REASON="$why" SALA_CHOICE_SESSION="$sess" </dev/null); rc=$?
    out=${out//$'\n'/ }; out=${out:0:300}
    if [ "$rc" = 0 ]; then sq_log "choice: closed $item ($why)"; sq_set "$k.bpend" ""; sq_set "$k.bpendn" ""
    elif [ "$rc" = 3 ]; then sq_log "choice: no close command (SALA_CHOICE_CLOSE_CMD is off, or there is no stackshot client); $item stays open"; sq_set "$k.bpend" ""; sq_set "$k.bpendn" ""
    elif [ "$n" -ge 4 ]; then sq_log "choice: closing $item failed (exit $rc) $n times, given up${out:+: $out}"; sq_set "$k.bpend" ""; sq_set "$k.bpendn" ""
    else sq_log "choice: closing $item failed (exit $rc), try $n of 4, again at the next tick${out:+: $out}"; sq_set "$k.bpendn" "$n"; fi
    return 0
}
sq_board_retire() {  # <session> <key prefix> <reason> — the open item is answered or moot: forget it here and close it on the board (a close that fails waits in .bpend)
    local k=$2 req item
    sq_get_r req "$k.breq"; sq_get_r item "$k.bitem"
    [ -n "$req" ] || { sq_board_flush "$1" "$k"; return 0; }   # nothing new to close: the close still waiting gets this tick's one try
    sq_set "$k.bitem" ""; sq_set "$k.breq" ""
    sq_board_flush "$1" "$k"   # an older close still waiting goes first; it is given up when this one takes its slot
    sq_set "$k.bpend" "$req=${item:--}=${3//$'\n'/ }"; sq_set "$k.bpendn" 0
    sq_board_flush "$1" "$k"
}
sq_board_raise() {  # <session> <key prefix> <pane> <hash> <summary> — raises the item for the window, once
    local sess=$1 k=$2 pane=$3 hash=$4 sum=$5 skip t n=0 nonce req out rc item r rows kind="" mode armed ahash now
    sq_get_r skip "$k.bskip"; [ "$skip" != "$hash" ] || return 0
    r=$(sq_read "$pane") && [ "${r%%$'\t'*}" = "$hash" ] || return 0   # the screen moved on since this tick read it
    if sq_perm_load "$pane"; then   # a permission dialog: the card with Allow once and Deny only (the second tap of a protected one is asked on its own item)
        kind=perm; sum=$SQ_PERM_SUMMARY; mode=perm; _now_r now; sq_get_r armed "$k.barm"
        if [ -n "$SQ_PERM_PROT" ]; then
            sq_get_r ahash "$k.barmh"   # an arm counts only for the screen it was made on
            if [[ $armed =~ ^[0-9]+$ ]] && [ "$ahash" = "$hash" ] && [ $(( now - armed )) -le "$SALA_PERM_ARM" ]; then mode=confirm; sum="Second tap: $sum"; else mode=protected; sq_set "$k.barm" ""; sq_set "$k.barmh" ""; fi
        fi
        rows=$(sq_perm_rows "$mode")
    elif sq_trust_load "$pane"; then   # the folder-trust dialog: Trust this folder and Do not trust (exit) only
        kind=trust; sum=$SQ_TRUST_SUMMARY; rows=$(sq_trust_rows)
    else
        if sq_trust_lookalike "$pane"; then sq_set "$k.bskip" "$hash"; sq_log "choice: $sess: no board item for this window (a folder-trust dialog the card reader does not take)"; return 0; fi
        sq_opts_load "$pane" || { sq_set "$k.bskip" "$hash"; sq_log "choice: $sess: no board item for this window (it has no numbered choices)"; return 0; }
        if [ "$SQ_OPT_STATUS" != ok ]; then sq_set "$k.bskip" "$hash"; sq_log "choice: $sess: no board item for this window (${SQ_OPT_WHY:-no options})"; return 0; fi
        if sq_perm_lookalike "$pane"; then sq_set "$k.bskip" "$hash"; sq_log "choice: $sess: no board item for this window (a permission dialog the card reader does not take: no standing grant is offered)"; return 0; fi
        if [[ "${SQ_OPT_L[*],,}" != *"(recommended)"* ]]; then sq_set "$k.bskip" "$hash"; sq_log "choice: $sess: no board item for this window (it recommends no option, and a board item has to mark one)"; return 0; fi
        rows=$SQ_OPT_ROWS
        t=$(SQ_WHOLE=1 sq_read "$pane") && [ -n "$t" ] && [[ $sum != *"$t"* ]] && rows+="detail"$'\t'"$t"$'\n'
    fi
    pane_watched "$sess" && return 0   # somebody is at the pane: raise nothing, ask again at the next tick
    sq_get_r t "$k.btries"; [ "${t%%:*}" != "$hash" ] || n=${t#*:}
    [ "$n" -lt "${SALA_CHOICE_TRIES:-3}" ] || return 0
    sq_get_r nonce "$k.bnonce"; [ -n "$nonce" ] || { _now_r nonce; nonce+=$RANDOM$RANDOM; sq_set "$k.bnonce" "$nonce"; }   # random: two sessions showing one window in one second must not share a request id
    req="sc-$hash-$nonce"
    out=$({ printf 'session\t%s\nrequest\t%s\nsummary\t%s\n' "$sess" "$req" "$sum"; printf '%s' "$rows"; } | sq_board_run RAISE); rc=$?
    item=${out%%$'\n'*}; item=${item%% *}
    if [ "$rc" = 0 ] && [[ $item =~ ^[A-Za-z0-9#_.:-]+$ ]]; then
        sq_set "$k.bitem" "$item"; sq_set "$k.breq" "$req"; sq_set "$k.bhash" "$hash"; sq_set "$k.btries" ""; sq_set "$k.bkind" "$kind"
        sq_set "$k.sess" "$sess"; sq_set "$k.pane" "$pane"
        if [ "$kind" = perm ]; then sq_log "choice: raised $item for $sess (a permission dialog)"
        elif [ "$kind" = trust ]; then sq_log "choice: raised $item for $sess (the folder-trust dialog)"
        else sq_log "choice: raised $item for $sess: $sum"; fi
    else
        sq_set "$k.btries" "$hash:$(( n + 1 ))"; out=${out//$'\n'/ }
        sq_log "choice: raising for $sess failed (exit $rc), try $(( n + 1 )) of ${SALA_CHOICE_TRIES:-3}${out:+: ${out:0:300}}"
    fi
}
sq_board_press() {  # <pane> <number> <preview 0|1> <label> → 0 when the key went in. A preview card takes the digit (it only moves the focus), then Enter, and Enter only while the same card is still drawn with the focus on that number
    tmux send-keys -t "$1" -l "$2" 2>/dev/null || return 1
    [ "$3" = 1 ] || return 0
    sleep "${SALA_CHOICE_SETTLE:-0.4}"
    if sq_opts_load "$1" && [ "$SQ_OPT_STATUS" = ok ] && [ "$SQ_OPT_KIND" = preview ] && [ "$SQ_OPT_FOCUS" = "$2" ] && [ "${SQ_OPT_L[$(( $2 - 1 ))]:-}" = "$4" ]; then
        tmux send-keys -t "$1" Enter 2>/dev/null
    else sq_log "choice: the focus did not move to option $2 of the preview card; Enter not pressed"; fi
    return 0
}
sq_board_late() {  # <session> <key prefix> <log text> <reason> — a tap came after its window was gone: nothing is typed, the item is closed with the reason (plain words, shown on the item) and forgotten with its window, so what the pane shows now is raised fresh
    sq_board_note "$2" "$1: $3"
    sq_board_retire "$1" "$2" "$4"
    sq_set "$2.bhash" ""; sq_set "$2.bnonce" ""; sq_set "$2.barm" ""; sq_set "$2.barmh" ""; sq_set "$2.btries" ""
}
sq_perm_what() {  # → " · command: …; file: …" for a permission log line: the card's own masked text (sq_perm_read), one line, each cut to 200 characters
    local c=${SQ_PERM_CMD//[[:cntrl:]]/ } f=${SQ_PERM_FILE//[[:cntrl:]]/ }
    [ "${#c}" -le 200 ] || c="${c:0:199}…"; [ "${#f}" -le 200 ] || f="${f:0:199}…"
    printf ' · command: %s; file: %s' "${c:-none}" "${f:-none}"
}
sq_board_answer() {  # <session> <key prefix> <pane> <hash> — the item is open for this window: read the pick and press it when it is safe
    local sess=$1 k=$2 pane=$3 hash=$4 item ans r i n="" lab want pv=0 raised kind
    sq_get_r item "$k.bitem"
    ans=$(sq_board_run POLL SALA_QUESTION_ITEM="$item" </dev/null) || return 0
    ans=${ans%%$'\n'*}; [ -n "$ans" ] || return 0   # not answered yet
    if pane_watched "$sess"; then sq_board_note "$k" "$sess: $item is answered ($ans), held: somebody is at the pane"; return 0; fi
    sq_get_r raised "$k.bhash"   # the window the item was raised for, as the state recorded it: the screen is read again right before the key
    r=$(sq_read "$pane") || r=""
    if [ -z "$r" ] || [ -z "$raised" ]; then sq_board_note "$k" "$sess: $item is answered, held: the window could not be read now"; return 0; fi   # a read that failed says nothing about the window: held, tried again at the next poll
    if [ "${r%%$'\t'*}" != "$raised" ]; then sq_board_late "$sess" "$k" "$item is answered, held: the window is not the one it was raised for" "moot: too late, the window changed before your tap, so nothing was typed"; return 0; fi
    sq_get_r kind "$k.bkind"
    if [ "$kind" = perm ]; then sq_perm_answer "$sess" "$k" "$pane" "$item" "$ans"; return 0; fi
    if [ "$kind" = trust ]; then sq_trust_answer "$sess" "$k" "$pane" "$item" "$ans"; return 0; fi
    if sq_trust_load "$pane"; then sq_board_note "$k" "$sess: $item is answered, held: it was raised before the folder-trust dialog got its own card"; return 0; fi
    if sq_perm_load "$pane"; then sq_board_note "$k" "$sess: $item is answered, held: it was raised before permission dialogs got their own card"; return 0; fi
    sq_opts_load "$pane" && [ "$SQ_OPT_STATUS" = ok ] || { sq_board_note "$k" "$sess: $item is answered, held: the window is not one the board path answers"; return 0; }
    want=${ans,,}; want=${want//[[:space:]]/ }
    for i in "${!SQ_OPT_L[@]}"; do lab=${SQ_OPT_L[i]}; [ "$lab" = "$ans" ] && { n=${SQ_OPT_N[i]}; break; }; done
    if [ -z "$n" ]; then for i in "${!SQ_OPT_L[@]}"; do lab=${SQ_OPT_L[i]}; [ "${lab,,}" = "$want" ] && { n=${SQ_OPT_N[i]}; ans=$lab; break; }; done; fi
    [ -n "$n" ] || { sq_board_note "$k" "$sess: $item is answered ($ans), held: that is not one of the window's options"; return 0; }
    [ "$SQ_OPT_KIND" = preview ] && pv=1
    if sq_board_press "$pane" "$n" "$pv" "$ans"; then
        sq_log "choice: pressed $n ($ans) in $sess for $item"
        sq_board_retire "$sess" "$k" "pressed: $ans"
    else sq_board_note "$k" "$sess: $item is answered, but the key could not be sent"; fi
}
sq_perm_arm() {  # <session> <key prefix> <pane> <item> [late|noarm] — the first tap on a protected dialog (or a second one that came too late, or with no first tap on record): nothing is typed; the item is retired and the confirming one raised
    local sess=$1 k=$2 pane=$3 item=$4 late=${5:-} now hash why="armed: nothing was typed; the confirming tap is asked on a new item"
    _now_r now; sq_get_r hash "$k.bhash"
    case $late in
        late) why="moot: too late, the confirming tap came more than $SALA_PERM_ARM seconds after the first, so nothing was typed; asked again on a new item" ;;
        noarm) why="moot: too late, no first tap is on record for this window, so nothing was typed; asked again on a new item" ;;
    esac
    sq_log "choice: permission dialog of $sess touches a protected place ($SQ_PERM_PROT): $item arms it, nothing typed; a second tap within $SALA_PERM_ARM s sends it$(sq_perm_what)"
    sq_board_retire "$sess" "$k" "$why"
    sq_set "$k.barm" "$now"; sq_set "$k.barmh" "$hash"; sq_set "$k.bnonce" "$now$RANDOM$RANDOM"; sq_set "$k.bhash" ""; sq_set "$k.btries" ""
    sq_board_raise "$sess" "$k" "$pane" "$hash" ""
}
sq_perm_answer() {  # <session> <key prefix> <pane> <item> <label> — the card was answered; the watched check and the window's hash are done. Types the Yes or No row only on the strict permission reading of the screen right now
    local sess=$1 k=$2 pane=$3 item=$4 ans=$5 act armed ahash bh now key what rc
    sq_perm_load "$pane"; rc=$?
    if [ "$rc" = 2 ]; then sq_board_note "$k" "$sess: $item is answered, held: the screen could not be read now"; return 0; fi   # a read that failed does not show the dialog gone: held, tried again at the next poll
    if [ "$rc" != 0 ]; then sq_board_late "$sess" "$k" "$item is answered, held: the screen is no longer a permission dialog" "moot: too late, the permission dialog is gone, so nothing was typed"; return 0; fi
    case "${ans,,}" in deny) act=deny;; "allow once") act=first;; "confirm allow") act=second;; *) sq_board_note "$k" "$sess: $item is answered ($ans), held: not one of the card's buttons"; return 0;; esac
    _now_r now; sq_get_r armed "$k.barm"; [[ $armed =~ ^[0-9]+$ ]] || armed=""
    sq_get_r ahash "$k.barmh"; sq_get_r bh "$k.bhash"; [ "$ahash" = "$bh" ] || armed=""   # the arm belongs to the screen the item was raised for
    case $act in
        deny) key=$SQ_PERM_NO; what=deny ;;
        first) [ -z "$SQ_PERM_PROT" ] || { sq_perm_arm "$sess" "$k" "$pane" "$item"; return 0; }; key=$SQ_PERM_YES; what=allow ;;
        second) if [ -n "$SQ_PERM_PROT" ]; then
                    [ -n "$armed" ] || { sq_perm_arm "$sess" "$k" "$pane" "$item" noarm; return 0; }   # no first tap on record for this screen
                    [ $(( now - armed )) -le "$SALA_PERM_ARM" ] || { sq_perm_arm "$sess" "$k" "$pane" "$item" late; return 0; }   # the first tap has expired
                fi
                key=$SQ_PERM_YES; what=allow ;;
    esac
    if sq_board_press "$pane" "$key" 0 "$ans"; then
        sq_log "choice: permission dialog of $sess: $item answered from the board: $what (typed row $key)$(sq_perm_what)"
        sq_set "$k.barm" ""; sq_set "$k.barmh" ""; sq_board_retire "$sess" "$k" "pressed: $what"
    else sq_board_note "$k" "$sess: $item is answered, but the key could not be sent"; fi
}
sq_trust_answer() {  # <session> <key prefix> <pane> <item> <label> — the card was answered; the watched check and the window's hash are done. Types the Yes or No row only on the strict reading of the screen right now
    local sess=$1 k=$2 pane=$3 item=$4 ans=$5 key what
    sq_trust_load "$pane" || { sq_board_note "$k" "$sess: $item is answered, held: the screen is no longer the folder-trust dialog"; return 0; }
    case "${ans,,}" in "trust this folder") key=$SQ_TRUST_YES; what=trust ;; "do not trust (exit)") key=$SQ_TRUST_NO; what="do not trust" ;; *) sq_board_note "$k" "$sess: $item is answered ($ans), held: not one of the card's buttons"; return 0 ;; esac
    if sq_board_press "$pane" "$key" 0 "$ans"; then
        sq_log "choice: folder-trust dialog of $sess: $item answered from the board: $what (typed row $key)"
        sq_board_retire "$sess" "$k" "pressed: $what"
    else sq_board_note "$k" "$sess: $item is answered, but the key could not be sent"; fi
}
sq_board_step() {  # <session> <key prefix> <pane> <hash> [summary] — the one board step, under the stuck lock, for a pane whose question is posted
    sq_board_on || return 0
    on_fleet_server || return 0   # no board item for a pane on another tmux server
    local sess=$1 k=$2 pane=$3 hash=$4 sum=${5:-} item bhash r
    [[ $hash =~ ^[0-9a-f]{16}$ ]] || return 0   # a question sq_read could not read (the instant alert's own hash): no window to answer
    sq_board_flush "$sess" "$k"
    sq_get_r item "$k.bitem"; sq_get_r bhash "$k.bhash"
    if [ -n "$item" ] && [ "$bhash" != "$hash" ]; then
        sq_log "choice: the window of $sess changed; closing $item and raising again"
        sq_board_retire "$sess" "$k" "moot: the window changed, so this item is closed and nothing was typed; a tap now is too late"; item=""; bhash=""; sq_set "$k.bhash" ""; sq_set "$k.bnonce" ""; sq_set "$k.barm" ""; sq_set "$k.barmh" ""
    fi
    if [ -z "$item" ]; then
        [ "$bhash" != "$hash" ] || return 0   # this window was raised once and is answered: never again
        if [ -z "$sum" ]; then r=$(sq_read "$pane") && sum=${r#*$'\t'}; fi
        sq_board_raise "$sess" "$k" "$pane" "$hash" "$sum"; return 0
    fi
    sq_board_answer "$sess" "$k" "$pane" "$hash"
}
