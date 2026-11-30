### `tests/githooks-chain.sh`: new (Sat Nov 7th 2026)

The client-side hooks also running the machine's global hook of the same name (`.githooks/chain-global`), in a throwaway repo with
a local bare remote, `HOME` and `XDG_CONFIG_HOME` in a temporary folder, and fake global hooks that log their arguments and keep
their stdin. Checked: no global hook, the repo's own check alone deciding (a clean message and push through, a bad message
refused); a failing global hook failing `commit-msg`, `pre-commit`, `pre-merge-commit` and `pre-push` (no commit, no merge, nothing
on the remote); the global hook getting the same arguments and, for `pre-push`, the remote's name and url and the same stdin, one
line per ref; a non-executable global hook ignored; the repo check failing although the global hook passes (and `pre-push` stopping
before the global hook); a global `core.hooksPath` with a leading `~` winning over the XDG default; a global `core.hooksPath` that
names the repo's own hooks directory not looping. Not checked: a global hook directory given as a relative path.
