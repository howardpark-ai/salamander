# lib/version.sh — `sala version` and `sala --version`: the release this checkout is at, read from its own git tags (docs/subcommands.md).
# Sourced by bin/salamander before common.sh, so it needs nothing from it. Offline: `git describe` reads the local repository only.
#   v0.1.0             this commit carries the tag
#   v0.1.0-3-g1a2b3c4  three commits after it (-dirty is added when tracked files have uncommitted changes)
#   unknown            no v* tag is reachable from here, git is missing, or the checkout is not a git repository (still exit 0)
# Exit: 0 printed, 2 usage.

version_usage() {
    cat <<'USAGE'
usage: sala version | --version

  Prints `sala <version>`: the output of `git describe --tags --dirty` in sala's own checkout, for the newest v* tag it
  contains. `sala v0.1.0` on a release commit, `sala v0.1.0-<n>-g<sha>` n commits after it. When no tag is reachable, git is
  not installed or the checkout is not a git repository it prints `sala unknown`. Never uses the network (it reads the tags
  already in the checkout; a deploy fetches them). Exit 0 · 2 usage.
USAGE
}

version_main() {
    local v
    case "${1:-}" in
        -h|--help) version_usage; return 0 ;;
        '') ;;
        *) echo "sala version: unexpected argument '$1'" >&2; version_usage >&2; return 2 ;;
    esac
    [ $# -le 1 ] || { version_usage >&2; return 2; }
    v=$(unset GIT_DIR GIT_WORK_TREE GIT_INDEX_FILE; git -C "$SALA_ROOT" describe --tags --dirty --match 'v[0-9]*' 2>/dev/null) || v=""
    echo "sala ${v:-unknown}"
}
