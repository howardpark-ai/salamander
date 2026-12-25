# lib/sign-in-link.sh — `sala sign-in-link`: the one-time link that signs a browser in to sala-web without the board server (web/readme/218-the-emergency-link.md).
# Sourced by bin/salamander; the work is web/src/sala_web/emergency.py (standard library, run by its path). The link is printed here and nowhere else.
sign_in_link_usage() {
    cat <<'USAGE'
usage: sala sign-in-link [--url ADDRESS]

  Prints a one-time link that signs one browser in to the web server (sala-web) without the board server, for when the board server does not answer. Run it in a
  shell on the web server's machine, as the user sala-web runs as: nothing over the network can issue one. The link works once, within 10 minutes; the browser that
  opens it is signed in as the owner for 1 hour. A new link replaces the one before, and at most 5 are issued in 10 minutes. Only hashes are kept, and every issue
  and use is a line in $XDG_STATE_HOME/salamander/web-signin-link/events.log. A login the proxy puts in front of the web server still applies.

  --url ADDRESS   the address the web server is opened at (https://host or https://host/prefix). Default: SALA_SIGNIN_LINK_URL, else SALA_SESSION_URL's
                  when that ends in /s/{id}; with neither, the link is printed from /app-signin/link on, to be put after the address by hand. Set
                  SALA_SIGNIN_LINK_URL where session links name another server, such as the board server's.
USAGE
}
case "${1:-}" in
    -h|--help|help) sign_in_link_usage; exit 0 ;;
    ''|--url) ;;
    *) echo "salamander sign-in-link: unknown argument '$1'" >&2; sign_in_link_usage >&2; exit 2 ;;
esac
export SALA_SESSION_URL SALA_SIGNIN_LINK_URL
exec python3 -I "$SALA_ROOT/web/src/sala_web/emergency.py" "$@"
