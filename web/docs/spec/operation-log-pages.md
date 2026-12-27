## Operation log pages

Status: moved from the README as it was; not re-checked against the code.
Tests: `test_oplog.py`

`GET /op/<id>` serves the log of one `sala op` operation (salamander's `lib/op.sh`), as `text/plain; charset=utf-8`. The operation's Slack post ends in a link to it when sala's web
address is set, so the owner reads what an operation did from a phone; with no address set the post keeps the log file's path as text. The address is `SALA_OP_URL` with `{id}` replaced by the operation's id; unset or empty, it is `/op/<id>` on `SALA_SESSION_URL`'s scheme and host. Set it where sala-web's own pages are not at the root of the session links' host (a front server that serves the session pages at its root and the rest of sala-web under a prefix).

- **The file**: `<log dir>/salamander-op-<id>.log`, the file the CLI writes (`op_oplog`). The log dir is sala's one setting `SALA_LOG_DIR` (default `~/.claude`), read by the CLI and by sala-web from the same place: the line in sala's config file (`log_dir()`, `sala_setting`; the environment wins, as for every sala setting). A folder moved in the config therefore moves both, and the link always opens the log; the value should be a plain path (`~` or `$HOME` first is understood, as for the other settings sala-web reads from the config), a relative folder is under `$HOME` (for the CLI and sala-web alike, never under a process's working directory), and a `SALA_LOG_DIR` set only in some process's environment, or a `SALA_CONFIG` only the CLI sees, is not seen by the other side: the CLI therefore links a log only when the folder it wrote to is the one sala-web reads (the default config file's line, else `~/.claude`; the CLI reads that one line as text, the way `sala_setting` does, and never runs the file a second time) and only when the log is there as a regular file, not a link, that the CLI's user can read (the page answers 404 for anything else). The readability test is the CLI's own: sala-web and the operation units are both systemd user units of the one account (`sala-web.service` has no `User=`, and `install.sh --web` installs user units), so the two users are the same, and the check is exact. The check errs toward no link only for what the CLI can see: a log it cannot read, a file that is not a regular file, a symlink. In a split-account setup (a separate web account reading the logs, through an ACL for one, which this repo does not provide) it can err the other way: the CLI reads the log but the web account lacks read or directory access, and Slack gets a link that opens as 404 (or the reverse, a log only the web account can read gets the path). The repo's own setup is one account, so neither happens there. A check that is right for both would be a probe of the running service from the CLI (a request on its socket at each post), which makes every post depend on the service being up and costs a round trip; it is not built, and no knob overrides the check; otherwise the post names the file's path. sala-web reads the folder on each request, in the worker thread with the log read (never on the event loop), as the CLI does at each post, so a folder changed in the config is followed without a restart (the same as the other settings read from the config, e.g. `SALA_BRAND_SUFFIX`). There is no separate web setting. sala-web only reads.
- **Upgrading from `SALA_WEB_LOG_DIR`**: a deployment that set `SALA_WEB_LOG_DIR` (in the web unit's environment) must move that path to `SALA_LOG_DIR` in sala's config file (`~/.config/salamander/config`) and restart sala-web: the override is now ignored, so a page left on it reads `~/.claude` (or the config's folder) and answers 404 for logs elsewhere. The restart is for the unit's old environment; a change of the config's `SALA_LOG_DIR` alone needs none.
- **The address is the only input**: the id must be digits, one dash, digits (`^[0-9]{6,12}-[0-9]{1,10}$`, the epoch second and the process id an id is built from), and the path is built from nothing else. Any other address
  under `/op` (a `..`, a deeper path, a longer id, no id) is a 404 `no such log`, as is an id with no file. The file is opened without following a link and must be a regular file: a link, a folder or a pipe is a 404 too.
  The other files an operation leaves beside its log (`.out`, `.helper.log`) are not served.
- **The last 256 KB**: a longer log is read from its end; the page then starts with `[earlier lines cut: showing the last 256 KB of <N> bytes]` (N is the file's size) and the first, partial line of the tail is left out (a cut that falls exactly on a line start leaves every line whole). When the tail holds no complete line (one line longer than the cap, its own newline the only one or none), its last bytes are shown after a second line, `(first part of a very long line cut)`, never an empty page.
  Bytes that are not UTF-8 are replaced, never an error.
- **Shown as the file is**: the log is not parsed and not redacted. It holds what the operation printed (session names, paths, the verb's own output), and the page is as private as the whole site: there is no sign-in of its
  own, the proxy in front of the site is the sign-in ([web-proxy.md](../../../docs/web-proxy.md)) and the route is served by the same app, so it is inside that sign-in.
- **Methods**: GET and HEAD; any other method, TRACE, CONNECT and a verb no list names (PROPFIND) included, is a 405 with `Allow: GET, HEAD` and the headers below (the route has no method list, so every method reaches this handler and the framework's own 405 never answers under `/op`).

Every response under `/op/` (a log, a 404, a 405) carries:

```
Cache-Control: private, no-store
X-Content-Type-Options: nosniff
Referrer-Policy: no-referrer
Content-Security-Policy: default-src 'none'; sandbox
```

`tests/test_oplog.py` checks the route, the cut, the refusals and the headers over a log folder it makes; `tests/op.sh` checks the post's closing line with the address set and unset. Nothing deletes an operation's log file
(`lib/op.sh` removes only the marker, by moving it to `ops/done/`), so an old post's link works for as long as the file is kept.

