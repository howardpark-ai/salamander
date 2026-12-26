# lib/stackshot-key.sh — `sala stackshot-key`: sala's own key for stackshot, and the pass it trades for (docs/stackshot-contracts.md, "A caller's own key").
# Sourced by bin/salamander; the work is lib/stackshot_key.py (standard library and the `cryptography` package). Prints no secret.
stackshot_key_usage() {
    cat <<'USAGE'
usage: sala stackshot-key init [--web]
       sala stackshot-key enroll [--web] [--board NAME]
       sala stackshot-key status [--web] [--board NAME]

  init    makes sala's Ed25519 key for stackshot if there is none (idempotent) and prints its short fingerprint (the first 16 characters). The private half is kept
          in $XDG_STATE_HOME/salamander/stackshot-key/key (folder 700, file 600), made once and never overwritten, printed, logged or put on a command line.
  enroll  init, then asks stackshot to trust the key's public half (once per machine and board; --board NAME enrolls it on another board of boards.toml, at that board's address). Prints only: the state (pending | approved), the short fingerprint, the board
          item the server answers and what happens next: the owner approves it on that item. Run it again at any time: the same key answers its state again.
  status  key present or not, its short fingerprint and the server's state for it, from a signed claim: approved (a pass came back), pending or unknown. No secret. --board NAME asks that board.

  Once the key is approved, the New session form's calls (spawn's registration of a project agent, rename, retire, forget-row, bg-agents and sala-web's form) go
  with a pass the key trades for (valid 10 minutes, reused until 60 s before it ends) instead of the machine token. It never blocks: with no key, a key still
  waiting, a server that is not reached or one that says no, the call runs with the machine token as before, and one line per five minutes in
  $SALA_LOG_DIR/salamander-stackshot-key.log says why no pass was used. SALA_STACKSHOT_PASS=off skips the pass step.
  A call the client routes to another board (a project that lives on a board of boards.toml) goes with a pass of that board's own, from a key enrolled there (enroll --board NAME): its claim
  names the board's public address (`web` in boards.toml), the trade goes to the address the board is reached at (`url`), and the pass reaches the client in STACKSHOT_CLIENT_PASS_<BOARD>. The
  home pass is never sent to another board. A board that does not trust the key yet costs one line on standard error and the call keeps the machine token. Everything else sala asks of stackshot keeps the machine token.

  --web   the web server's own key in place of sala's: a second key, enrolled under the sender sala-web, for the one question only the web server may ask (may this address
          sign in? SALA_SIGNIN_CHECK_URL). It is kept in $XDG_STATE_HOME/salamander/stackshot-web-key/key with a pass cache of its own; sala's key is not touched. Once per
          server: `sala stackshot-key enroll --web` on the web server's machine, then the owner approves it on the board item. Where SALA_SIGNIN_CHECK_URL is set, until then everyone is refused but `sala sign-in-link`.
USAGE
}
case "${1:-}" in
    ''|-h|--help|help) stackshot_key_usage; [ -n "${1:-}" ] || exit 2; exit 0 ;;
    init|enroll|status) ;;
    *) echo "salamander stackshot-key: unknown argument '$1'" >&2; stackshot_key_usage >&2; exit 2 ;;
esac
stackshot_key_args=()      # the arguments with --web (once, anywhere after the verb) left out, for the count below
stackshot_key_web=0
for stackshot_key_a in "$@"; do
    if [ "$stackshot_key_a" = --web ] && [ "$stackshot_key_web" = 0 ]; then stackshot_key_web=1; else stackshot_key_args+=("$stackshot_key_a"); fi
done
case "$1" in
    init) [ "${#stackshot_key_args[@]}" = 1 ] || { echo "salamander stackshot-key: $1 takes nothing but --web" >&2; stackshot_key_usage >&2; exit 2; } ;;
    *) [ "${#stackshot_key_args[@]}" = 1 ] || { [ "${#stackshot_key_args[@]}" = 3 ] && [ "${stackshot_key_args[1]}" = --board ]; } || { echo "salamander stackshot-key: $1 takes nothing but --web and --board NAME" >&2; stackshot_key_usage >&2; exit 2; } ;;
esac
export SALA_STATE_DIR SALA_LOG_DIR
exec python3 "$SALA_ROOT/lib/stackshot_key.py" "$@"
