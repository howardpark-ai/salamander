# lib/mockup.sh — `sala mockup`: an HTML mockup served by sala-web as a numbered page, so a session without the Artifact tool hands a reader a link
# instead of a picture (docs/mockup.md). Sourced by bin/salamander; the work is lib/mockup.py (standard library, no model call).
mockup_usage() {
    cat <<'USAGE'
usage: sala mockup add FILE|-
       sala mockup update N FILE|-
       sala mockup history N
       sala mockup undo N
       sala mockup FILE            (the same as add; a file called add, update, undo, history, list, remove or clean is written ./add …; the same for export-to-stackshot)
       sala mockup list [--json]
       sala mockup remove [--force] N
       sala mockup clean [--dry-run] [--days N] [--max-bytes N]
       sala mockup export-to-stackshot [--dry-run]
       (with SALA_CANVAS_FORWARD on, add, update, undo and remove refuse: canvases moved to stackshot, use its `canvas` tool; a page needs its board item link first)

  add     stores an HTML file (a path, or - for stdin) under the next number and prints the page's address, https://<sala's address>/mockup/<n>, on
          stdout and nothing else (so $(sala mockup add page.html) is the link). sala-web serves it behind the same sign-in as the rest of the site, in a
          sandbox: the page's own scripts and styles run, but it cannot reach sala's API or cookies and fetches nothing (no network, no external
          script or stylesheet); data: images work, and Google Fonts (fonts.googleapis.com, fonts.gstatic.com). Put
          <meta name="viewport" content="width=device-width, initial-scale=1"> in the page so a phone shows it at its own width (add notes when it is missing).
          Refused: an empty file, one over 5 MiB, one that is not UTF-8 or holds a NUL byte, a page that letters its designs
          (Variant A, Option B: name them instead, the same words as the board's options; no override), a link, form or button whose target or
          formtarget opens a new window (remove the attribute: the link opens in the same window). New windows (target, window.open) never work on
          these pages. Numbers go up by one and are never given twice, also after a page is deleted. The address is SALA_SESSION_URL's scheme and host; without that setting the path /mockup/<n> is printed and a note says so.
          Pages are stored under $SALA_STATE_DIR/mockups (mode 700), on this machine only.
  list    the stored pages: number, size, age, address (--json: the same as an array).
  update  a revision: replaces stored page N in place, so it keeps its number and its address (the same checks as add, the same output).
          The page it replaces is saved as a version first. A new page is add, never update: an unknown N is refused.
  history the saved versions of page N, newest first: when each was saved (UTC), its size and its file name in versions/<n>/.
  undo    restores the newest saved version of page N (same number, same address). The page it replaces is saved as a version too, so
          nothing is lost, and undo again goes back to where it was.
  remove  delete one page now with its versions (its number stays used). Refused when an open board item links the page
          (SALA_MOCKUP_REFERENCES, below), and also when that command fails; --force removes it anyway.
  clean   the daily pass (sala-mockup-clean.timer), two rules in this order: delete the pages older than --days (default SALA_MOCKUP_KEEP_DAYS, 7) that
          no open board item links; then, if the folder still holds more than --max-bytes (default SALA_MOCKUP_MAX_BYTES, 1 GB = 1073741824), delete
          the oldest pages first, a page an open board item links last (only when every other page is gone and it is still over).
          SALA_MOCKUP_REFERENCES says how to tell what is linked: unset = keep every page (both rules) and say why; none = nobody links a page;
          otherwise a command (run without a shell) whose output holds the open items' text: every /mockup/<n> in it counts as linked. A command
          that fails keeps every page (exit 1). --dry-run deletes nothing. With SALA_CANVAS_FORWARD on (sala-web forwards /mockup/<n> to the
          board) neither rule runs: every page is kept.
  export-to-stackshot  FOR THE MOVE OF THE PAGES TO THE BOARD ONLY; nothing runs it but you. Copies every page and saved version (same number, same version id,
          same bytes, same file time) to stackshot's canvas import, POST /client/canvas-import, and checks the SHA-256 stackshot reports against the one
          sent. The address is STACKSHOT_URL, else client.url in ~/.config/stackshot; the credential is this machine's token (client.token there), over https
          (plain http only for this box's own address). Safe to rerun: what stackshot already holds is answered `unchanged`, and a run that changes nothing
          says so. It stops at the first call stackshot refuses (exit 1). While stackshot's import is off it sends nothing, says so and exits 0. Sala's own
          pages, versions and counter are only read: never changed, moved or deleted. --dry-run lists what would be sent (number, version id, size, hash,
          time) and sends nothing; it needs no address or token.
USAGE
}
case "${1:-}" in
    ''|-h|--help|help) mockup_usage; [ -n "${1:-}" ] || exit 2; exit 0 ;;
    add|update|undo|history|list|remove|clean|export-to-stackshot) ;;
    -) set -- add "$@" ;;
    -*) echo "salamander mockup: unknown option '$1'" >&2; mockup_usage >&2; exit 2 ;;
    *) set -- add "$@" ;;
esac
export SALA_STATE_DIR
# the config file is sourced (common.sh), so a `NAME=value` line there is a shell variable, not part of the environment lib/mockup.py reads: export the
# settings it takes (a no-op for one that is unset; the systemd service has only PATH in its environment, so the config is its only source)
export SALA_MOCKUP_KEEP_DAYS SALA_MOCKUP_MAX_BYTES SALA_MOCKUP_REFERENCES SALA_CANVAS_FORWARD
SALA_MOCKUP_TEMPLATE=$(session_url_template); export SALA_MOCKUP_TEMPLATE
exec python3 -I -S "$SALA_ROOT/lib/mockup.py" "$@"
