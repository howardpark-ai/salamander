## Renamed units

The package, the command, the three units, the socket paths and the state directory once had an older name; they
are sala-web now (`sala_web`, `sala-web`, `sala-web.socket`, `sala-web.service`, `sala-web-ttyd.service`,
`$XDG_RUNTIME_DIR/sala-web/sala-web.sock`, `$XDG_RUNTIME_DIR/sala-web-ttyd/ttyd.sock`, `$XDG_STATE_HOME/sala-web`). The page a
user sees did not change (its title and every text and attribute it shows), apart from the name of the version `<meta>`.

An install that still runs the units under the old name is migrated by `../deploy.sh` (its web step), by `../install.sh --web`
and by a plain `../install.sh` (which the deploy that brings this change runs, because `install.sh` changed). The code is
`../lib/webunits.sh`; it finds the old units by what they are (a service `X.service` whose `ExecStart=` runs
`<checkout>/web/.venv/bin/X` and that `Requires=X.socket`), never by a name written in the repository:

1. the venv is synced when it has no `sala-web` command yet;
2. the three new units are installed;
3. each old unit is stopped and disabled, its file kept as `<file>.migrated`, and the file replaced by a symlink to its new
   unit: an alias, so `systemctl --user restart X.service` (the previous `deploy.sh`'s web step, which still runs during the
   deploy that brings this change) restarts `sala-web.service`. Every `*.conf` of an old unit's drop-in directory
   (`X.service.d`, `X.socket.d`, `X-ttyd.service.d`) is copied into the new unit's (`sala-web.service.d`,
   `sala-web.socket.d`, `sala-web-ttyd.service.d`) unless a file of that name is already there (then it is left, and a line
   says so), so a drop-in such as an `AssertPathExists=` keeps applying to the renamed unit. The old directories stay in
   place; systemd reads drop-ins by the unit's own name, so they no longer apply to the alias's target and nothing else reads them;
4. the old state directory `$XDG_STATE_HOME/X` is moved to `SALA_WEB_STATE_DIR` when that does not exist yet (both existing:
   both are left, and a line says so);
5. when the old socket paths differ from the new ones, the drop-in `sala-web.service.d/old-socket-path.conf` sets
   `SALA_WEB_COMPAT_SOCKET` and `SALA_WEB_COMPAT_TTYD_SOCKET` to them and recreates their parent directories at each start
   (they live in `$XDG_RUNTIME_DIR`, which a reboot empties). At start the app makes each old path, when its parent
   directory exists, a symlink to the socket it stands for, so a proxy that still points at the old app socket or the old
   ttyd socket keeps working; a stale socket file left there by the old unit is replaced, anything else is left alone;
6. `daemon-reload`, then each new unit enabled when its old one was enabled and started when its old one was running.

A second run finds no old unit and changes nothing. The old command `<checkout>/web/.venv/bin/X`, which tooling outside this
repository may run directly, is kept for one release as a symlink to `sala-web` (the repository carries no instance name, so
`pyproject.toml` cannot name it): the migration makes it, and so does every later web step (`../deploy.sh`, `../install.sh --web`)
while the old units exist as aliases, when that path does not exist (`uv sync` rebuilds the venv without it).
The proxy (`../docs/web-proxy.md`) is not touched: point it at the new socket paths before the next release.

**Dropping the compatibility** (the release after): delete `old-socket-path.conf`, the copied drop-ins of the old units, the
old command's link in `web/.venv/bin` and the alias symlinks `X.socket`,
`X.service`, `X-ttyd.service` (and the `.migrated` copies) from `~/.config/systemd/user/`, `daemon-reload`, restart
`sala-web.service`, and remove the stale links at the old socket paths; in the code, `compat_socket`, `compat_ttyd_socket`
and `ttyd_socket` in `config.py`, `link_compat_sockets` and `_bound_path` in `apphelpers.py`, and `web_legacy_name`, `web_legacy_alias_name`, `web_legacy_cmd_link`, `web_migrate`
and their calls in `lib/webunits.sh`, `install.sh` and `deploy.sh` go, with their tests.

