# Agent keys: a pane's own key for a direct stackshot connection

Off by default. With `SALA_AGENT_KEY_MCP_URL` empty, no pane and no lane changes.

When it is on for a session, that pane's Claude Code connects to stackshot's MCP route itself and sends **its own key**, one key per agent, in a request header. The server knows which agent is calling from the key alone. Sala makes the key once, keeps it in a private file, and hands it to Claude Code through a helper command at connection time. The key is never put in a settings file, an environment variable, a command line, a log or the pane's launch line.

## Settings (`config.example`)

| Setting | Meaning |
|---|---|
| `SALA_AGENT_KEY_MCP_URL` (`agent_key.mcp_url`) | the MCP address. Empty: the whole feature is off. No default is built in |
| `SALA_AGENT_KEY_PANES` (`agent_key.panes`) | session names or globs (spaces or commas), or `*`. The feature is on for a session only when the address is set **and** the session matches |
| `SALA_AGENT_KEY_PLACED` (`agent_key.placed`) | `on`: the key files are put on the machine from outside ([contrib/member](../contrib/member/README.md)). `ensure` never asks the board host, keeps the key for each later session of the name (not while a renamed one still runs on it), and refuses when the file is missing; `revoke` leaves the file |
| `SALA_AGENT_KEY_BOARD_HOST` (`agent_key.board_host`) | the ssh host that issues keys (the board host) |
| `SALA_AGENT_KEY_ISSUE_CMD`, `SALA_AGENT_KEY_REVOKE_CMD` | what the board host runs, with `{agent}`, `{board}` and `{board_config}` filled in. `issue` prints the key alone on standard output (a message goes to standard error) |
| `SALA_AGENT_KEY_BOARD_CONFIGS` | `board=path` pairs: the config path of each board on the board host |
| `SALA_AGENT_KEY_HEADER_NAME`, `SALA_AGENT_KEY_HEADER_FORMAT` | the header and its value: `Authorization` and `Bearer {key}` by default. One line each changes the shape |
| `SALA_AGENT_KEY_EXTRA_HEADERS` | literal `Name: value` lines sent beside the key. A credential for a front door can be added here later |
| `SALA_AGENT_KEY_RETRY` | seconds before `sala watch` tries a failed rename step again (600) |

An invented example of the board host's command (the repository holds no real one):

```
SALA_AGENT_KEY_BOARD_HOST=board-host.example.test
SALA_AGENT_KEY_ISSUE_CMD='cd /srv/example-board && EXAMPLE_CONFIG={board_config} uv run python tools/agent_keys.py issue {agent}'
SALA_AGENT_KEY_REVOKE_CMD='cd /srv/example-board && EXAMPLE_CONFIG={board_config} uv run python tools/agent_keys.py revoke {agent}'
SALA_AGENT_KEY_BOARD_CONFIGS='alpha=/etc/example/alpha.toml'
```

`{agent}`, `{board}` and the config path are checked to be plain words and paths before they are put in the command. The command runs as `ssh -o BatchMode=yes <host> '<command>'`. `issue` runs as `export STACKSHOT_KEY_MARK=ordinary; <command>`, which says which kind of key is asked for. When the session has a registry id that is a UUID, `export STACKSHOT_KEY_SESSION=<id>;` follows it, so the key notes the new session even before the published registry shows it. A board host whose stackshot does not read a variable ignores it; a command that drops its environment (`sudo`, a container) has to pass both on.

## `sala agent-key`

| Call | What it does |
|---|---|
| `ensure <session>` | when the session has no key file, or a stale one (below): asks the board host to issue one (the agent's board comes from stackshot's roster, `lib/roster.py`), and writes the answer straight into `<state>/agent-keys/<session>.key` (folder 0700, file 0600, created exclusively, no symlink followed). Writes the pane's MCP config file. Prints `ok` or `already there`. **It never calls `issue` while the session's own key file exists: issue replaces the earlier key.** A concurrent call waits on a lock |
| `header <session>` | one JSON object for `headersHelper`, e.g. `{"Authorization": "Bearer <key>"}`. Exit 1 and a short text when there is no key |
| `revoke <session>` | asks the board host to revoke, then deletes the key file and the config file. No key file: nothing to do. A failed revoke keeps the file and exits 1 |
| `list` | the sessions that have a key file, names only |
| `orphans` | of those, the names a session here was renamed away from and no session row or fleet state carries: what `sala watch` may revoke (Rename, below) |
| `path <session>` | the pane's MCP config file |

A key belongs to one session, not to its name. `ensure` notes the session's registry id ([session-registry.md](session-registry.md)) in `<session>.owner`. When the live session of the name has another id, or the key has none noted, the key is stale: `ensure` deletes the files, revokes, and issues a new one. A failed revoke does not stop the issue. A failed issue leaves no key, so the pane starts without one and the next launch tries again. A relaunch or resume keeps the id and the key. With no registry row (`SALA_SESSIONS=off`) there is nothing to compare and the key is kept. `header` refuses a pane whose `SALA_SESSION_ID` had the name and is not the key's owner: a renamed session never reads the next holder's key. A spawn that has just registered its name asks stackshot's roster afresh, for up to 180 s, until it places the name, and only then runs `ensure`: the roster trails the registration.

The pane's config file `<state>/agent-keys/<session>.mcp.json` holds no secret:

```
{"mcpServers": {"stackshot": {"type": "http", "url": "<address>", "headersHelper": "<path to sala> agent-key header <session>"}}}
```

## Launch

A pane the feature is on for launches with `--mcp-config <that file>` on every lane that runs the claude CLI (subscription-1, subscription-2, api, bedrock, aws-platform, team), beside the lane's own `--mcp-config` file where it has one (the flag takes several files). `--strict-mcp-config` is never added, so the user's own MCP entries stay. The sdk lane's pane program is not changed: it takes one config file, and a pane on it launches as before.

`ensure` runs at spawn, and at every revive, recycle and unpark; it asks the board host only when the key is missing or stale. A failed `ensure` never blocks a launch: one line without any key goes to `lanes.log` and the pane starts without the flag. The line is built fresh each time, so the flag never stacks.

`sala retire` revokes the session's key and deletes its files. A failed revoke does not stop the retire: one line in `lanes.log`, and `sala agent-key revoke <session>` repeats it.

## Rename

A renamed session's claude still runs with `--mcp-config` of the old name. Each `sala watch` tick (`agent_key_tick`, lib/watch.sh) does two things, for a rename done by `sala rename`, by hand, or long before:

1. A pane whose claude runs on another name's file gets a key of its own name. Once it is idle (no turn, background work or unsent draft) `sala revive --only <session> --force` relaunches it. Until then it keeps the old key.
2. A key is revoked and its files deleted only on evidence from this machine: the session it was issued to goes by another name here (its registry row; for a key with no owner noted, a rename in the rename log made after the key was issued), and no tmux session, pane-map row, spawn, running claude, registry row or published fleet row has the old name. This also covers renames made before. A missing, empty or partial fleet state revokes nothing by itself.

Left valid: a key with no such evidence (made by hand for a name nothing carries, a rename done on another machine or never followed here, a failed revoke at `retire`); revoke it with `sala agent-key revoke <session>`. The board host replaces and revokes by name, so a freed name taken up on a machine whose sessions are not in the fleet state here loses that key at the revoke.

A new session on a freed name, while the renamed one still runs on that name's key, launches without a key (`ensure` and `revoke` refuse, exit 3); its next launch after the renamed one has moved gets one.

A session in `SALA_NO_RELAUNCH`, or renamed to a name `agent_key.panes` does not match, stays on the old key, which is kept while that claude runs; `lanes.log` says so. `lanes.log` has a line (`agent-key`) for each issue, relaunch and revoke. A failed step is tried again after `SALA_AGENT_KEY_RETRY` seconds (600).

The server side (the key store, the issue and revoke tool, the header check) and the front door's forwarding are outside this repository.
