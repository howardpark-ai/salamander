# Agent keys: a pane's own key for a direct stackshot connection

Off by default. With `SALA_AGENT_KEY_MCP_URL` empty, no pane and no lane changes.

When it is on for a session, that pane's Claude Code connects to stackshot's MCP route itself and sends **its own key**, one key per agent, in a request header. The server knows which agent is calling from the key alone. Sala makes the key once, keeps it in a private file, and hands it to Claude Code through a helper command at connection time. The key is never put in a settings file, an environment variable, a command line, a log or the pane's launch line.

## Settings (`config.example`)

| Setting | Meaning |
|---|---|
| `SALA_AGENT_KEY_MCP_URL` (`agent_key.mcp_url`) | the MCP address. Empty: the whole feature is off. No default is built in |
| `SALA_AGENT_KEY_PANES` (`agent_key.panes`) | session names, registry ids or globs (spaces or commas), or `*`. The feature is on for a session only when the address is set **and** the session matches |
| `SALA_AGENT_KEY_PLACED` (`agent_key.placed`) | `on`: the key files are put on the machine from outside ([contrib/member](../contrib/member/README.md)). `ensure` never asks the board host, keeps a file placed as `<name>.key` under that name (the tool that placed it expects it) and notes in `<name>.owner` which session it is (that of the live session of the name, kept through a rename), takes a file placed as `<id>.key` as that session's own (a rename included), and refuses when that session has none (a later session of the name needs a key placed again); `revoke` leaves the file |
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

`<session>` is a registry id or the name of a live session ([session-registry.md](session-registry.md)). The files are named by the key's **board and the session's id** (`<board>-<id>.key`, `.mcp.json`, `.board`, `.agent`; with no board known, the board the session name begins with, else the name's first word), so a rule that matches paths can tell one board's keys from another's, a rename moves nothing and a new session of an old name never finds another's key. A registry that cannot be read refuses every call that touches a key; with `SALA_SESSIONS=off` only `revoke` runs.

| Call | What it does |
|---|---|
| `ensure <session>` | when the session has no key, or one issued under an earlier name of it: asks the board host to issue one (the agent's board comes from stackshot's roster, `lib/roster.py`), and writes the answer straight into `<state>/agent-keys/<board>-<id>.key` (folder 0700, file 0600, created exclusively, no symlink followed). Writes the MCP config file. Prints `ok` or `already there`. **It never calls `issue` while the session's key of its present name exists: issue replaces the earlier key.** A concurrent call waits on a lock |
| `header <session>` | one JSON object for `headersHelper`, e.g. `{"Authorization": "Bearer <key>"}`. Exit 1 and a short text when there is no key |
| `revoke <session>` | asks the board host to revoke, then deletes the key file and the config file. No key file: nothing to do. A failed revoke keeps the file and exits 1 |
| `list` | the sessions that have a key file, names only |
| `orphans` | the names a key was issued under that its session was renamed away from and no session row or fleet state carries: what `sala watch` may revoke (Rename, below) |
| `path <session>` | the session's MCP config file |

**Rollback.** A release from before reads only files named by session names. Run `sala agent-key unmigrate --dry-run`, then `sala agent-key unmigrate`, then roll back. A key whose name begins with its board prefix is renamed back; any other gets links under the name to the prefixed files, so no key file exists without the prefix. Until `sala agent-key migrate` (run it after releasing again) nothing is moved to an id and `ensure` issues nothing. A pane launched after the release names its id in its config and has to be relaunched after the rollback.

A key belongs to one session. The board host issues and revokes by **name**, so `<board>-<id>.agent` holds the name (and board) the key was issued under, and each further line an earlier name still to be revoked. When a session gets a name another session's key was issued under, that key's files are deleted once the new issue has succeeded (it replaced theirs on the board host; a key on another board is revoked then too). A failed issue leaves no new key and keeps the old files; the next launch tries again. A relaunch or resume keeps the id and the key. A spawn that has just registered its name asks stackshot's roster afresh, for up to 180 s, until it places the name, and only then runs `ensure`.

**Files from before**, named by the session name, are moved to the id by any of the calls above (renamed, never copied; mode 0600): to the session noted in `<name>.owner`, or for a placed key to the session of that name. A file with neither stays, is replaced at the next issue for the name, and is never taken over. A claude started with `<name>.mcp.json` keeps calling `header <name>`: it gets the key of its own session (`SALA_SESSION_ID`), and with no id, the key of the one session the name can mean; two candidates get nothing.

A move to another machine keeps the session's id. No key file travels: the machine it arrives on issues its own. A session moved away and back still has its old file here, which that issue replaced: `sala agent-key revoke <session>`, then the next launch issues a new one.

The pane's config file `<state>/agent-keys/<board>-<id>.mcp.json` holds no secret:

```
{"mcpServers": {"stackshot": {"type": "http", "url": "<address>", "headersHelper": "<path to sala> agent-key header <id>"}}}
```

## Launch

A pane the feature is on for launches with `--mcp-config <that file>` on every lane that runs the claude CLI (subscription-1, subscription-2, api, bedrock, aws-platform, team), beside the lane's own `--mcp-config` file where it has one (the flag takes several files). `--strict-mcp-config` is never added, so the user's own MCP entries stay. The sdk lane's pane program is not changed: it takes one config file, and a pane on it launches as before.

`ensure` runs at spawn, and at every revive, recycle and unpark; it asks the board host only when the key is missing or stale. A failed `ensure` never blocks a launch: one line without any key goes to `lanes.log` and the pane starts without the flag. The line is built fresh each time, so the flag never stacks.

`sala retire` revokes the session's key and deletes its files. A failed revoke does not stop the retire: one line in `lanes.log`, and `sala agent-key revoke <session>` repeats it. A key still filed under the session's name (no `<name>.owner` moved it) is revoked and removed with it, unless it may be another session's: another owner noted, another session here or in the fleet state that goes by the name (or was renamed away from it), another board, a placed key, or a key older than the session where an earlier one had the name.

## Rename

The key files follow the session, but the board host knows the key by the old name. Each `sala watch` tick (`agent_key_tick`, lib/watch.sh) does two things, for a rename done by `sala rename`, by hand, or long before:

1. A session whose key was issued under another name gets one of its present name, into the same file. Once its pane is idle (no turn, background work or unsent draft) `sala revive --only <session> --force` relaunches it. Until then the running claude keeps the old key.
2. An earlier name is revoked only on evidence from this machine: the session goes by another name here (its registry row; for a file still named by the session name, a rename in the rename log made after the key was issued), no claude runs on the old key, and no tmux session, pane-map row, spawn, registry row or published fleet row has the old name. A missing, empty or partial fleet state revokes nothing by itself.

Left valid: a key with no such evidence (made by hand for a name nothing carries, a rename done on another machine or never followed here, a failed revoke at `retire`); revoke it with `sala agent-key revoke <session>`. The board host replaces and revokes by name, so a freed name taken up on a machine whose sessions are not in the fleet state here loses that key at the revoke.

A new session on a freed name, while the renamed one still runs on that name's key, launches without a key (`ensure` and `revoke` refuse, exit 3); its next launch after the renamed one has moved gets one.

A session in `SALA_NO_RELAUNCH`, or renamed to a name `agent_key.panes` does not match, stays on the old key, which is kept while that claude runs; `lanes.log` says so. `lanes.log` has a line (`agent-key`) for each issue, relaunch and revoke. A failed step is tried again after `SALA_AGENT_KEY_RETRY` seconds (600).

The server side (the key store, the issue and revoke tool, the header check) and the front door's forwarding are outside this repository.
