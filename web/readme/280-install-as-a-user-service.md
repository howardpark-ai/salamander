## Install as a user service

```sh
# in ~/salamander/web, the production checkout (a deploy keeps the venv synced from here on)
uv sync --frozen
install -m 644 contrib/sala-web.socket contrib/sala-web.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now sala-web.socket
systemctl --user enable --now sala-web.service
```

The socket is systemd's (socket activation): `sala-web.socket` creates `%t/sala-web/sala-web.sock` (mode 0600, in a
0700 directory) and hands it to the service as fd 3. Because systemd holds the socket, it outlives every restart of
the service: requests that arrive while sala-web restarts wait in the kernel backlog and are answered by the new
process, so the proxy never finds the origin down. The service has no `RuntimeDirectory=` (it would delete the
directory, and the socket with it, on every stop). Both units are enabled: the service starts at boot rather than on
the first request, and the socket would start it on demand if it ever stopped. A manual run (`uv run sala-web`) binds
its own socket at `--socket` and refuses a path something is already serving on.

**The service runs from the production checkout of the salamander repo.** `ExecStart` is
`%h/salamander/web/.venv/bin/sala-web`, and `static/` is served straight from `~/salamander/web/src/sala_web/static/`,
so a frontend change is live in the owner's browser at its next reload the moment a deploy fast-forwards `main`, before
the restart (Python changes wait for it). Nothing is edited in `~/salamander` itself: a change is a branch in a
worktree (`../CONTRIBUTING.md`). A deploy does not install a changed unit under `contrib/`: copy it into
`~/.config/systemd/user/`, `daemon-reload` and restart by hand.

**On another machine**, `../install.sh --web` does the copying: it writes `sala-web.socket`, `sala-web.service` and
`sala-web-ttyd.service` into `${XDG_CONFIG_HOME:-~/.config}/systemd/user/`, with this checkout's path in their `ExecStart=`
lines (the units in `contrib/` assume the checkout is `~/salamander`; `--web` writes `%h/<path>` for a checkout elsewhere under
your home, or the absolute path outside it). It starts and enables nothing: it prints `uv sync --frozen`, `daemon-reload`,
`enable --now` for the three units and `loginctl enable-linger`. `sala-web-ttyd.service` is ttyd for the Terminal tab and the
Shell drawer at `/tty/` on its own unix socket, and `contrib/sala-web-ttyd-attach` is what it runs per tab. Neither the app nor
ttyd has a login: `../docs/web-proxy.md` puts HTTPS and a login in front of both (a Caddy example and a
tunnel one), and states the rule that neither socket is ever reachable without one.

