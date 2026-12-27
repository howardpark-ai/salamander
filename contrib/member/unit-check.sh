#!/usr/bin/env bash
# contrib/member/unit-check.sh CHECKOUT — what the home's release and timings jobs need, asked in the environment their units have:
# install.sh --home-jobs runs this as a transient user unit with the units' PATH. It asks nothing and prints nothing; the exit code
# names what is missing: 10 gh (installed and signed in), 11 push to origin, 12 the deny list, 13 a GitHub token the release job refuses.
set -u
exec </dev/null >/dev/null 2>&1
ROOT=$1
[ -z "${GH_TOKEN:-}${GITHUB_TOKEN:-}${GH_ENTERPRISE_TOKEN:-}" ] || [ "${SALA_RELEASE_ALLOW_TOKEN:-}" = 1 ] || exit 13
gh auth status || exit 10
# ssh asks on the terminal itself, past every redirect: BatchMode makes it fail there, on top of whatever command git would use
ssh=${GIT_SSH_COMMAND:-$(git -C "$ROOT" config core.sshCommand || echo ssh)}
GIT_TERMINAL_PROMPT=0 GIT_SSH_COMMAND="$ssh -o BatchMode=yes" git -C "$ROOT" push --dry-run --quiet origin HEAD:refs/heads/sala-push-check || exit 11
# as the release job reads it (lib/release-daily.sh)
python3 -I -B -c 'import os, sys; sys.path.insert(0, sys.argv[1]); import clean_text as ct
raw, source, path = ct.local_deny(os.environ); sys.exit(0 if ct.deny_rule(raw, source) else 1)' "$ROOT/.github/scripts" || exit 12
