# Machine readings: one file for the Machines tab

`lib/machinereadings.py` runs on one box by a timer. It asks each configured machine over ssh whether it answers and
which `claude` and `sala` it runs, takes a CPU and memory sample every 5 minutes (`lib/machinehealth.py`,
[machine-health.md](machine-health.md)), and puts one file where the web pages run. It only reads the asked machines,
uses the box's own ssh keys, uses no sudo and posts nothing to a server. It does nothing until the box has a config
file.

## Config

A private file on the collector box, `~/.config/salamander/machine-readings.toml`. The machines it asks are the ones
named here and no others: one more machine is one more table.

```toml
state = "~/.local/state/machine-readings"
# ssh_config = "~/.config/salamander/readings.ssh"   # optional: `ssh -F` for every login, put and slots read

[machines."alpha-box"]
ssh = "alpha"            # an ssh target; "" is this box

[machines."beta-box"]
ssh = ""

[test_slots]             # optional
ssh = "gamma"
module = "~/tools/testslots.py"     # on this box; sent to `python3 -` on the target
dir = "~/slots"                     # on the target

[[put]]
ssh = "web"              # "" is this box
path = "/srv/readings/machine-readings.json"
```

With `ssh_config` set, that file replaces the login's ssh config for every ssh the collector runs. A named file that is
missing or not a regular file stops the run as a config error. There are no per-machine ssh options.

## Install

On the collector box, after the release that holds these files is deployed and the config is written. The box's repo
table (`~/.config/salamander/unit-repos.tsv`, [units.md](units.md)) needs its `salamander` row.

```bash
sala job add machine-readings --repo salamander --existing --class server
```

It links `systemd/machine-readings.service` and `.timer` as they are and starts the timer, every minute.
`~/salamander/lib/machinereadings.py collect --config <file> --dry-run` prints each command and runs none. A target that
holds a user name or an address is printed as `<target>`.

## The file

```
{"schema": 1, "written": <epoch s>,
 "machines": {"<name>": {"read_at": <epoch s|null>, "last_seen": <epoch s of the last answer|null>,
   "online": true|false|null,
   "versions": {"claude": "", "sala": ""}|null, "cpu": <%|null>, "mem": <%|null>,
   "points": [[t, cpu, cpu_wait, mem, mem_wait, seconds], ...],
   "why": {"<field>": "unreachable|no_login|none_here|error"}}},
 "test_slots": {"at": <epoch s>, "ok": <bool>, "bad": <int>, "hosts": {...}}}
```

`online` is false when ssh cannot reach the machine and null when the login is refused (`no_login`). `points` are the
last 24 hours. A version that does not look like one, or a CPU or memory figure outside 0 to 100, is left empty with
`error`. `test_slots.at` is the run's own time; with no `[test_slots]` in the config, or when they cannot be read, `ok`
is false and `hosts` is empty. `hosts` is rebuilt field by field: `{"<host>": {"total": <int>, "running": [{"session",
"label", "since"}], "waiting": [...]}}`, and a name or label that could be an address or a path is left empty. A machine
has 35 seconds in all and a put 15; the machines, then the puts, run at once, so a run ends within a minute. A host that
writes more than 64 KiB (1 MiB for the test slots) is cut. The file stays under 1 MiB: the oldest points are dropped
first. ssh's own messages, which name addresses, are not kept.

## The Machines tab

A card never leaves a version or a figure blank. With no `claude` or `sala` version it says why, from the entry's `why`
(`none_here`: none installed here; `unreachable`; `no_login`; `error`), and "no reading of this machine" when the file
has no entry for it. The same goes for CPU and memory. Versions from an old entry carry its `read_at`, and a graph whose
last sample is over 15 minutes old says that figure and its time.

The version lookup is the asked login's own: its PATH, `~/.local/bin`, `~/.claude/local`, `/usr/local/bin`, the npm, nvm,
bun and volta user folders and `~/bin`. An install under another account, or a Windows-native one beside a WSL login, is
not seen and reads `none_here`.

## A card with no CPU or memory part

Tag the machine `no-figures` in the fleet names file (`SALA_WEB_FLEET_NAMES` / `SALA_FLEET_NAMES`), in its fifth,
tab-separated column. Its card then has no graph, figure or line about them; online state and versions are unchanged.

```
<os hostname>	<fleet name>	<letter or ->	active	no-figures
```

Several tags are a comma list (`sala-fleet-host,no-figures`).

## Another host's readings

A host whose file is set answers `GET /api/machine-readings` to a peer only (a browser gets `owner only`, any query
string 403, no file 404): `schema`, `written` and per machine `read_at`, `last_seen`, `online`, `versions`, `points`,
`why`. On the server that shows the tab, `SALA_MACHINE_READINGS_PEERS` (names from the peers file, comma list) merges
those answers with its own file, the newer `read_at` of each machine winning; it needs no local file. Each peer is asked
at most once a minute and never waited for; its last good answer stays in memory and ages. An answer over 2 MiB is
refused. Unset, nothing changes.
