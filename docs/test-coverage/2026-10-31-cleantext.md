### `tests/cleantext.sh`: new (Sat Oct 31st 2026)

The clean-text check (`.github/scripts/clean_text.py`, run by `.github/workflows/clean-text.yml`; CONTRIBUTING.md, *Clean
commit and PR text*). Outside the rule's letter (no session, draft or map is at stake), kept because the check is the only
thing between a commit message, a branch name or a PR text and a GitHub page: a pattern that silently stops matching is
invisible until the data is already out. The script against throwaway repos, never the network and never a variable of
GitHub's, in its CI mode (the texts in `CLEAN_TEXT_*`) and with `--local <base>`. Checked: each rule (a board id of both
shapes, the owner's name in any case, the board's host, a host below the owner's domain, the bare domain, a word of the deny
variable) in each place it is read (branch, title, a body line, a commit); the allowed forms passing (a bare `#123`, an org name written with its hyphen, the owner's initials);
the deny variable unset, empty, only blank and comment lines, and set (one regex per line, any case, whole words only, a
hyphen being part of a word); a merge commit skipped while the commits it merged are scanned; the
output carrying the matched text and neither the text around it nor a whole 61-line body; a call it cannot answer (a missing
variable, a base that does not resolve) exiting 2, never 0; `--local` with its branch, `--title`, `--body-file`, stdin and a
detached HEAD. Added the same day: the commit range starting at the base branch fetched fresh (a branch that merged the base
back in is not blamed for it; the base sha as the fallback), a hyphen continuing a word only with a word character on its
other side (`--name` and `name-` caught, `name-ci` not), an absent title or body exiting 2, a non-ASCII message under a C locale; and the client-side hooks (`.githooks/`) in a throwaway repo with a local bare remote: a commit refused and a clean
one passing, the `#` lines and the scissors section git drops, a merge commit's message skipped, a push refused for a bad
commit or a branch name and left off the remote, only the commits the remote lacks read (a bad one it already has is not),
a new branch read from the commits no remote-tracking branch reaches, a deletion passing, and the deny words from the
variable first, else from `$XDG_CONFIG_HOME/salamander/clean-text-deny` (comments, the `~/.config` default), skipped with a
notice when neither exists. Added with the regex round: deny lines as case-insensitive regexes (an alternation, a repeat
count with a comma, a `.`), newline-separated only, blank and `#` lines skipped and still counted in the line numbers, two
lines matching one text reported once, an invalid regex in the variable or in the deny file exiting 2 with the source and
line number and never the line, ASCII word boundaries (a name next to a non-ASCII letter caught, `name-ci` not), the base fetched as the
full `refs/remotes/origin/<ref>` (a tag named `origin/main` does not stand in) and a fetch that hangs (a fake `git` first in
`PATH`) cut off by `CLEAN_TEXT_FETCH_TIMEOUT` with the base sha as the fallback. The built-in owner-name, host and board-id rules on the same ASCII boundaries (a non-ASCII letter directly before or after each is caught; an org name with its hyphen and ASCII-adjacent words are not), the deny list split on newlines
only, and a line like `a)|(b` exiting 2. The words used as names in the cases are made up. Not checked: the workflow file itself (a runner cannot be exercised before a merge), the
variable's value, GitHub's `vars` context.

**Attribution lines and session URLs are refused (Sat Nov 28th 2026)**: the two allowances are gone, so the old passing
cases are refusals. Each on its own, in a commit message, the title and a body line: a `Co-Authored-By:` line (also lower
case and indented), a `Claude-Session:` line, a "Generated with [Claude Code]" line (with and without its emoji), a session
URL alone and one without a scheme inside a sentence; also a session URL in the branch name, each form at `commit-msg`, an
attribution line at `pre-push`, and a deny word on a `Co-Authored-By:` line now read. Passing: the same words mid-line, in
backticks or quotes, and the URL form with `...` for the id. No case reads history already on `main`: no job does (CI reads a
pull request's own commits and text, `pre-push` the commits a remote lacks).
