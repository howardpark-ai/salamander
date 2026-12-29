# sala (web/)

**The app is called sala**, at
whatever address it is served on, e.g. https://sala.example.com ([*Hosts*](docs/spec/hosts.md)). Only what a user
sees carries the name: the directory `web/`, the package `sala_web`, the command `sala-web`, the units
`sala-web.service` and `sala-web.socket` and the socket path are named sala-web ([*Renamed units*](docs/renamed-units.md)), the settings are named `SALA_WEB_*`, and this document says sala-web wherever it
means one of those.

A claude.ai-like web UI for the Claude Code sessions running in tmux on this machine: every session in one table (the
Overview's Agents tab, shown with the Advanced switch on, which can group them by project), each session's transcript rendered as a chat, its tmux pane in a Terminal tab (the existing ttyd at
<sala's address>/tty/), and a composer that types a message (with pasted images and files) into the session's pane.

It lives under `web/` of the salamander repo (`~/salamander/web` on the machine) and is changed and deployed the way
sala is, [*Deploying*](docs/deploying.md).

## Run

```sh
uv sync --frozen                   # in web/ of a checkout
uv run sala-web                     # serves on $XDG_RUNTIME_DIR/sala-web/sala-web.sock
curl --unix-socket "$XDG_RUNTIME_DIR/sala-web/sala-web.sock" http://x/api/sessions
```

It listens on a unix socket only, never a TCP port: it has no auth of its own (an access proxy in front of it
is the auth), and a loopback port would let any local user, such as a CI runner's, type into Claude panes.

It compresses with gzip, for a request that accepts it, what it serves under `static/` and its JSON answers of 500 bytes and
more (`compress.py`), so a proxy in front of it needs no compression of its own. The message stream, the other streams and
downloads leave as they are.

Settings (environment):

| Variable | Default |
|---|---|
| `SALA_WEB_SOCKET` (or `--socket`) | `$XDG_RUNTIME_DIR/sala-web/sala-web.sock`. Also read from sala's config file. Pins the socket path: `../install.sh --web` writes it as `sala-web.socket`'s `ListenStream=` (the path the app is handed under socket activation), and a manual run binds it |
| `SALA_WEB_ROLE` | empty, the whole app. `screen` draws the screens only: no background loop, no tmux, and no session route or terminal (`../docs/web-proxy.md`, *Screens on one machine, sessions on another*). Any other value stops the start. Also read from sala's config file |
| `SALA_WEB_STATE_DIR` | `$XDG_STATE_HOME/sala-web`. Also read from sala's config file, where sala's watch reads the same setting (`quota-<lane>.json`) |
| `SALA_WEB_COMPAT_SOCKET` | empty. An old socket path the app links to its own socket at start, when the path's parent directory exists (*Renamed units*); written by the migration only |
| `SALA_WEB_COMPAT_TTYD_SOCKET` | empty. The same for ttyd's old socket path, linked to `SALA_WEB_TTYD_SOCKET` |
| `SALA_WEB_TTYD_SOCKET` | `$XDG_RUNTIME_DIR/sala-web-ttyd/ttyd.sock`: where `sala-web-ttyd.service` listens; only the old ttyd path's link points at it |
| `SALA_WEB_CLAUDE_DIR` | `~/.claude` |
| `SALA_WEB_TMUX_SOCKET` (or `--tmux-socket`) | empty = the default tmux server; tests use a private `-L` name |
| `SALA_WEB_ROLES_CMD` | `python3 $SALA_STACKSHOT_DIR/stackshot/fleet/client.py get roles` (`$SALA_STACKSHOT_DIR/client.py` on a checkout from before stackshot's package) |
| `SALA_WEB_ROSTER_CMD` | `python3 $SALA_STACKSHOT_DIR/stackshot/fleet/client.py get roster`: the Overview's Board column reads each agent's own board from it |
| `SALA_STACKSHOT_DIR` | `~/stackshot`: where stackshot's checkout is, sala's one knob for it (`config.example`). Read from the environment here, not from sala's config file, so a unit that needs another path sets it in its own `Environment=`. Set empty on a machine with no stackshot: no roles command |
| `SALA_WEB_SALA_MODELS` | `$XDG_STATE_HOME/salamander/models.tsv` (sala's model record; missing or unreadable = none) |
| `SALA_WEB_TERMINAL_URL` | `/tty/?arg=` (ttyd on the same host, `--base-path /tty`; the tmux session name is appended); with `SALA_WEB_PATH_PREFIX` set, the prefix first. A value set here is used as written |
| `SALA_WEB_PATH_PREFIX` | empty = served at the root. `/sessions` when a strip-prefix reverse proxy serves the app at `https://host/sessions/` (`docs/web-proxy.md`, *Under a path prefix*); also read from sala's config file |
| `SALA_WEB_STACKSHOT_TOKEN` | `$XDG_CONFIG_HOME/stackshot/client.token`: stackshot's client token file, sent as the bearer and never kept or logged (*Board items*) |
| `SALA_WEB_STACKSHOT_URL` | `$XDG_CONFIG_HOME/stackshot/client.url`: the file with stackshot's server address; `STACKSHOT_URL` in the environment wins, as for stackshot's own client |
| `SALA_WEB_HOME_BOARD` | the home board's name, the name of a bare item id of this machine's own board. Unset: the last segment of `[instance] board_url` (`https://host/home` is `home`), else `[instance] name`, else empty |
| `SALA_WEB_STACKSHOT_WEB` | the board as a phone reaches it; an item's page is `<this>/items/<n>`. Unset: `[instance] board_url` in `~/.config/stackshot/stackshot.toml`, else empty, and an item in `api/board-items` carries no link. Set to an empty string to turn the links off |
| `SALA_WEB_SALA_CMD` | `sala`: the command the New session form queues through (`<this> op spawn …`, `<this> spawn --suggest-name …`), split on spaces; a bare name is looked for on PATH, then at `~/.local/bin/sala` and `~/salamander/bin/salamander` |
| `SALA_WEB_SAID_VOUCH` | on. Also read from sala's config file. `0`, `off`, `no` or `false` turns the said-vouch task off (*Said vouch*); read on each cycle, so no restart is needed |
| `SALA_WEB_SALA_STATE` | `$XDG_STATE_HOME/salamander`: sala's state, where the queue's markers are read (`ops/<id>.op`) |
| `SALA_WEB_STACKSHOT_STATE` | `[paths] state` in `stackshot.toml`, else `$XDG_STATE_HOME/stackshot`: stackshot's state folder, where the Machines tab reads `site/versions.json` and `clients/fleet/<letter>/machine.json` (*Machines*) |
| `SALA_WEB_FLEET_NAMES` | `[paths] fleet_names` in `stackshot.toml`, else none: the fleet's names file (a TSV of OS hostname, fleet name, board letter) that gives the Machines tab its names (read through sala's machine list, which also reads the files beside it) |
| `SALA_WEB_MACHINE_HEALTH_DIR` | sala's `SALA_MACHINE_HEALTH_DIR`, else `$XDG_STATE_HOME/machine-health`: each machine's CPU and memory readings for the Machines tab (`../docs/machine-health.md`) |
| `SALA_WEB_MACHINE_FOLLOW_MACHINES` | a `machines.toml` beside the names file's folder, else none: the list of machines that follow another (`run_on`, `[machines.<host>]`), read for each card's last line |
| `SALA_WEB_MACHINE_FOLLOW_STATE` | a state folder under `$XDG_STATE_HOME`: the folder of per-machine records (`<host>.json`, `at_epoch`) |
| `SALA_WEB_PROJECTS_CMD` | `python3 $SALA_STACKSHOT_DIR/stackshot/fleet/client.py get projects --scope all`: stackshot's project record, which the New session form's project list is read from (20 s, cached 30 s; a `listed` project is a project, a hidden or retired one is left out). When it does not answer, the pages checkout below is scanned |
| `SALA_WEB_BRAIN_DIR` | stackshot's `[paths] brain` (a local mirror of the pages): the pages checkout the project list falls back to when the project record cannot be read |
| `SALA_WEB_PAGE_DIRS` | stackshot's `[pages] dirs` (`projects` among them): the page folders, space- or comma-separated |

## The rest of the documentation

A section named in italics here or on another page is one of these pages.

Behavior rules, one page a screen or subject, each with its status and the tests that hold it:

- [The sidebar's header](docs/spec/sidebar-header.md)
- [What it can and cannot do](docs/spec/what-it-can-and-cannot-do.md)
- [The composer](docs/spec/composer.md)
- [Sidebar](docs/spec/sidebar.md)
- [The header](docs/spec/header.md)
- [The account in the menu](docs/spec/account.md)
- [The owner's accounts: with a list set, sala-web is the owner's alone](docs/spec/owner.md)
- [The chat session's picture and name](docs/spec/profile.md)
- [Board items](docs/spec/board-items.md)
- [Addresses](docs/spec/addresses.md)
- [Back](docs/spec/back.md)
- [New session](docs/spec/new-session.md)
- [Quick sessions](docs/spec/quick-sessions.md)
- [Schedules](docs/spec/schedules.md)
- [Jobs the page only reads](docs/spec/jobs-read-only.md)
- [Harness](docs/spec/harness.md)
- [Machines](docs/spec/machines.md)
- [Usage analysis](docs/spec/usage-analysis.md)
- [The language](docs/spec/language.md)
- [The palette](docs/spec/palette.md)
- [The look](docs/spec/look.md)
- [Canvas pages](docs/spec/canvas.md)
- [The chat session](docs/spec/chat-session.md)
- [Was the reply drawn: `sala chat delivered`](docs/spec/chat-delivered.md)
- [Where a message was sent from](docs/spec/sent-from.md)
- [A waiting question](docs/spec/waiting-question.md)
- [Said vouch](docs/spec/said-vouch.md)
- [Operation log pages](docs/spec/operation-log-pages.md)
- [A sign-in that ends](docs/spec/sign-in-that-ends.md)
- [The app sign-in](docs/spec/app-sign-in.md)
- [The app's native Google sign-in](docs/spec/app-google-sign-in.md)
- [The board server decides who may sign in](docs/spec/sign-in-check.md)
- [The emergency sign-in link](docs/spec/emergency-link.md)
- [Install as an app](docs/spec/install-as-an-app.md)
- [Notifications](docs/spec/notifications.md)
- [The shell drawer](docs/spec/shell-drawer.md)
- [Pull to refresh](docs/spec/pull-to-refresh.md)
- [The screen's height](docs/spec/screen-height.md)
- [Hosts](docs/spec/hosts.md)
- [Other machines' sessions](docs/spec/peers.md)
- [Data sources](docs/spec/data-sources.md)

Running, deploying, the API and development:

- [Install as a user service](docs/install-as-a-user-service.md)
- [Renamed units](docs/renamed-units.md)
- [Deploying](docs/deploying.md)
- [API](docs/api.md)
- [Develop](docs/develop.md)
