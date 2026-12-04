# shellcheck shell=bash
# sala_board_links <base>  — stdin to stdout: every bare board item id `<board name>#<number>` (`ops#N`, or the older
# `board#N`) becomes the Slack mrkdwn link `<base>/items/N|ops#N`, so an id in a post opens its item in one click: the
# label is the text as it arrived, the page is /items/<number> for every name. base is the board's web address
# (SALA_STACKSHOT_WEB; a trailing / is dropped); empty, or one a Slack link cannot carry (a space, <, > or |), passes the text
# through unchanged. An id already inside a Slack link (`<…|ops#N>`, `<…/items/N>`), in a code span or in a bare URL is left
# alone, so a second pass never doubles a link; the characters around an id stay (`*ops#N*` → `*<…|ops#N>*`, still bold).
# A whole id only: the name starts with a letter (letters, digits, _ and - after it) and the number is all digits, so `ops#1a`
# is not an id, and neither is what comes after a / . @ # = & ? % ~ + - or a letter, digit or _ (`owner/repo#12`, `page.html#12`,
# `a=b#12`), nor a temporary `board-tmp-box#N`, which stays as it is. A bare `#12` has no name and is left alone.
# The board server's own link carries the store id `g<N>` (item board#N is stored as g<N>): a Slack link whose target is
# `<base>/items/g<N>` (this base only) is rewritten to `<base>/items/N`, and its label to `board#N` when the label is empty,
# `g<N>` or `board#N`; any other label keeps its text. A bare `g<N>` word is not touched (too ambiguous), nor a link on another host.
# A board listed in the boards file that sala-web reads (SALA_WEB_BOARDS, else $XDG_CONFIG_HOME/stackshot/boards.toml; web/src/sala_web/itemref.py) is linked
# under its own `web` address, and its letter form (`name#s7`) too; no address there, no link. lib/itemweb.py reads that file, and only when it exists.
# One awk process per post (and one python only when that file exists). Sourced by lib/common.sh (sala_notify_raw, `sala alert`, the stuck-question post) and by
# contrib/briefing/lib.sh (post_slack), which does not source lib/common.sh: the one implementation both send paths run.
_sala_board_map() {   # → one `<name> TAB <web address>` line per board of the boards file; nothing when there is no file, no python or no helper
    local f="${SALA_WEB_BOARDS:-${XDG_CONFIG_HOME:-$HOME/.config}/stackshot/boards.toml}" h="${BASH_SOURCE[0]%/*}/itemweb.py"
    [ -r "$f" ] && [ -r "$h" ] && command -v python3 >/dev/null 2>&1 || return 0
    SALA_WEB_BOARDS="$f" python3 -I -S "$h" map 2>/dev/null || true
}
sala_board_links() {
    local base="${1%/}" map=""
    case "$base" in ''|*[[:space:]\<\>\|]*) cat; return 0 ;; esac
    map=$(_sala_board_map)
    SALA_BL_MAP="$map" LC_ALL=C awk -v base="$base" '
BEGIN {   # the other boards of the boards file: <name> TAB <web address>, one per line; an address a Slack link cannot carry is none
    n = split(ENVIRON["SALA_BL_MAP"], ML, "\n")
    for (i = 1; i <= n; i++) {
        if (split(ML[i], MF, "\t") < 1 || MF[1] == "") continue
        other[MF[1]] = 1; oweb[MF[1]] = (MF[2] ~ /[ <>|]/) ? "" : MF[2]
        sub(/\/+$/, "", oweb[MF[1]])
    }
}
function ids(t,   out, pre, tok, nm, id, rest, c, key) {   # an id is <board name>#<digits>: the text stays as it arrived, the page is /items/<digits>
    out = ""
    while (match(t, /[A-Za-z][A-Za-z0-9_-]*#[a-z]?[0-9]+/)) {
        pre = substr(t, 1, RSTART - 1); tok = substr(t, RSTART, RLENGTH); rest = substr(t, RSTART + RLENGTH)
        id = substr(tok, index(tok, "#") + 1); nm = substr(tok, 1, index(tok, "#") - 1)
        c = substr(pre, length(pre), 1); key = tolower(nm)
        # not an id: part of a longer word, path, host or query (owner/repo#N, page.html#N, a=b#N), a temporary board-tmp-<word>#N, or digits then letters
        # a board of the boards file is linked under its own web address (none given: no link); a letter number (name#s7) is only such a board has
        if (c ~ /[A-Za-z0-9_\/.@#=&?%~+-]/ || rest ~ /^[A-Za-z0-9_]/ || substr(nm, 1, 10) == "board-tmp-") out = out pre tok
        else if (key in other) out = out pre (oweb[key] == "" ? tok : "<" oweb[key] "/items/" id "|" tok ">")
        else if (id !~ /^[0-9]/) out = out pre tok
        else out = out pre "<" base "/items/" id "|" tok ">"
        t = rest
    }
    return out t
}
function fixlink(seg,   pre, rest, num, lab) {   # <base/items/gN|label> → <base/items/N|board#N> (label kept when it is prose)
    pre = "<" base "/items/g"
    if (substr(seg, 1, length(pre)) != pre) return seg
    rest = substr(seg, length(pre) + 1)
    if (!match(rest, /^[0-9]+/)) return seg
    num = substr(rest, 1, RLENGTH); rest = substr(rest, RLENGTH + 1)
    if (rest == ">") lab = ""
    else if (substr(rest, 1, 1) == "|") lab = substr(rest, 2, length(rest) - 2)
    else return seg
    if (lab == "" || lab == "g" num || lab == "board#" num) lab = "board#" num
    return "<" base "/items/" num "|" lab ">"
}
{
    s = $0; out = ""
    while (match(s, /<[^<>]*>|`[^`]*`|https?:\/\/[^ \t<>`]+/)) {   # a Slack link, a code span or a bare URL: kept as it is
        st = RSTART; n = RLENGTH                                        # (ids() runs match too)
        seg = substr(s, st, n); if (substr(seg, 1, 1) == "<") seg = fixlink(seg)
        out = out ids(substr(s, 1, st - 1)) seg; s = substr(s, st + n)
    }
    print out ids(s)
}'
}
