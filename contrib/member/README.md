# sala for one person in their own VM

An unattended install: one VM, one person, two agents (a chat session and a background agent). Nothing here needs `gh` or a private file, except `--home-jobs` (below).

## Before it

Whoever makes the VM installs `tmux python3 git caddy ttyd` (`/usr/bin/caddy`, `/usr/bin/ttyd`), `uv` and `claude` for an ordinary user
without administrator rights, clones this repository as that user, and places three files that user can read: the proxy key (a random
line shared with the front server), and the HTTPS certificate and its private key. With `--mcp-url`, also one stackshot agent key per
agent in `~/.local/state/salamander/agent-keys/<name>.key` (mode 600). The proxy key and the agent keys are made new for this VM and
used on no other. A key file another user owns must be closed to everyone else (mode 640, this user in its group), or the install refuses.
The install turns lingering on for the user. Where the user may not, it refuses, as `--check` does: an administrator runs `sudo loginctl enable-linger <user>` first.

## Install

    contrib/member/install.sh --board example --email person@example.com --proxy-key-file /path/proxy.key \
        --tls-cert /path/tls.crt --tls-key /path/tls.key --mcp-url https://board.example.com/mcp

`--board NAME` names the two agents `NAME-cos` (the chat session) and `NAME-cos-back` (the background agent); `--front` and `--back`
name them instead, and without `--board` both are needed. `--listen` and `--port` place the HTTPS listener (default
`0.0.0.0:8443`); `--origin https://host` is the address the browser uses, when the front server rewrites `Host`.

## Who gets in

The listener answers a request only when it carries `X-Stackshot-Proxy-Key` with the key file's line and `X-Auth-Request-Email` with
the person's address; anything else gets 403, the terminal included. The front server adds both headers and removes any the browser sent.
Keep the port closed to everyone but that server.

## After it

The install watches the HTTPS listener for a few seconds after starting it. If it does not stay up, the install prints the unit's
log and fails.

The install starts no agent and signs nobody in. The person runs `claude auth login` once, in the VM's shell. The two agents are on no
project: `spawn` takes them from the board's own record, so this account needs stackshot's client, with a stackshot checkout at
`~/stackshot` and `~/stackshot/bin/stackshot client install --url URL --token-file FILE`. The board's record has to name them as its
front and back. Then start them, for the board `example`:

    sala spawn example-cos          # the chat session, in ~/cos/front
    sala spawn example-cos-back     # the background agent, in ~/cos/back

When the record cannot be read, the spawn is refused. A `--node` install has no such pair. A daily timer (`update.sh`) fast-forwards the
checkout and runs the install again. It first asks the new commit's `install.sh --check` (the refusals only, nothing changed), and a
refused update fails the unit and leaves the checkout where it was.

## Two machines, one person (`--node`)

One person's sala can run on two VMs. Install each with `--node`, and exactly one of them also with `--home-jobs`:

    ~/salamander/contrib/member/install.sh --node --home-jobs --board example --email person@example.com \
        --proxy-key-file /path/proxy.key --tls-cert /path/tls.crt --tls-key /path/tls.key

The machine with `--home-jobs` (the home) names the chat session and runs the jobs that must run once: the background-agent starter,
the daily release, the timings refresh, the PR-watcher cleanup and the unit-gap check. The other machine runs none of them, names no chat
session, and refuses to install while a merge queue file there says `mode = "on"`. Without `--home-jobs` anywhere, those jobs run nowhere.

A node gets no role files, and its checkout is `~/salamander` on both machines. It has no
update timer: bring both checkouts to one commit and run the install again.

Nobody has to sit at a node's first sessions: the install marks Claude Code's onboarding done in `~/.claude.json`, makes `~/sala-work`
and marks that one folder trusted, and sets `SALA_SPAWN_CWD` to it, so `sala spawn` starts there unless `--cwd` or a role's own folder says
otherwise. A spawn in a folder Claude Code has not been told to trust, `$HOME` included, fails and shows the question it is stopped at.

A node runs its tmux server from `tmux.service`, so a session can be moved to it right after the install or a reboot. A
`tmux.service` already written in `~/.config/systemd/user` is left as it is, and enabling it is then yours.
After a restart `sala-restore.service` runs `sala restore --missing` once, so every session in the pane map comes back and
resumes its conversation; retire a session you do not want back.

A node has no agents of fixed names, so name each session whose stackshot key is placed there, with `--mcp-url URL --agent NAME`
(repeat `--agent`). Whoever makes the VM puts the key, made new for it, at `~/.local/state/salamander/agent-keys/NAME.key`
(mode 600). A session of another name starts with no key.

The release and timings jobs run on the home, so `--home-jobs` is refused unless `gh` is signed in there, `git push` to `origin` works
without asking, and `~/.config/salamander/clean-text-deny` holds the private names a release must not print (one regular expression per line).
The install asks these in a user unit with the jobs' `PATH`, so a token, an SSH agent or a `gh` that only your shell has does not count;
a GitHub token in the units' own environment is refused too.

To move the home, run the install again on the old home without `--home-jobs` (it stops the jobs there), then on the new one with it.
A run that is refused says why and stops nothing: see the old home's run end with `done` before you install on the new one.

## Reporting each session's state

`--session-state LETTER` (with `--mcp-url`) is off unless given. The heartbeat then posts each session's mode, activity, since,
window kind, and number of running subagents with the board item ids they name, with one of the placed agent keys, at most once a minute on a change and every five minutes, and posts neither
`agent-state.json` nor `machines.json`. LETTER names this machine's folder in the heartbeat's store. It needs a checkout whose
heartbeat has the report and a stackshot `client.py` with `post session-state`. It also sets `SALA_HEARTBEAT_GIT=off`. To turn it
off, run the install again without it; a heartbeat timer you had enabled before stays on. An update whose install refuses, or does
not know the option, turns the report off until a later update installs it again.

## A key that only reads

`--peer-key-file /path/peer.key` adds a second key for another machine of the same person: the session list and chats, nothing else
(`docs/web-proxy.md`, *The peer key*). Make it different from the proxy key. Without the option there is no such key. Emptying the file
switches it off with no restart; to remove it, run the install again without the option.

## A VM for builder sessions

A node without `--home-jobs` can run background sessions that are started fresh there. Nothing is carried over from another machine,
and no sign-in of a person's is copied in.

The VM itself comes from stackshot's VM recipe, `vm/create.py` (if stackshot's `main` has none yet, it is on
howardpark-ai/stackshot pull request 1867). Create it with `--account NAME`, the account whose home and clone paths the sessions
expect (the default is `member`). On top of it, whoever makes the VM installs the programs under "Before it" and clones this repository to `~/salamander`.
Once stackshot is cloned too (below), an administrator runs the builder tools script as root, from a checkout the sessions' user cannot write,
and restarts the VM:

    sudo /path/to/checkout/contrib/member/builder-tools.sh NAME

It installs a C compiler, node and npm, database clients, `gh` (nobody signed in) and Chromium, caps each tmux pane at 8 GB, turns the
repositories' commit hooks on in the user's clones, and sets `SALA_TEST_BROWSER=required`. With stackshot cloned it also downloads, for
that user, Playwright's Chromium for stackshot's page checks, at the version stackshot's `uv.lock` pins (the user needs `uv`). Run it
again after that pin moves.

First, before that script, put stackshot on the VM, which the recipe does not place, and join it with a token minted for this VM. For
`--github-app-slug` below, the checkout must include the `vm-github-tokens` command (howardpark-ai/stackshot pull request 1932,
merged).

    git clone https://github.com/howardpark-ai/stackshot ~/stackshot
    ~/stackshot/bin/stackshot client install --url https://board.example.com --token-file FILE

`salamander retire` asks stackshot through `~/stackshot` what a session still moves, and refuses when it cannot ask.

Then run the install. The recipe's guest already holds the three files it asks for:

    ~/salamander/contrib/member/install.sh --node --board example --email person@example.com \
        --proxy-key-file /etc/stackshot-vm/relay.key --tls-cert /etc/stackshot-vm/tls.crt --tls-key /etc/stackshot-vm/tls.key \
        --mcp-url https://board.example.com/mcp --agent example-builder \
        --github-app-slug example-app --github-app-dir "$HOME/.config/example-app"

- **Model access** is the VM's own AWS key, made for this VM, in `~/.aws/credentials`. Outside the member block of
  `~/.config/salamander/config` set `SALA_LANE_BEDROCK_PROFILE` and `SALA_LANE_BEDROCK_REGION`, then run
  `salamander lane default bedrock`. A second install keeps both.
- **GitHub tokens.** `--github-app-slug SLUG` (the App's slug) with `--github-app-dir DIR` (where your git and
  `gh` tooling reads the App's `app.json`) makes the VM fetch its own short-lived tokens with `stackshot` (on
  `PATH` at install time, else the checkout above) and places no private key. The fetch uses this VM's machine token,
  and the server's `[vm_github] machine` setting must name that token. The install writes `DIR/app.json`
  (`tokens_file` and `slug`) and enables `sala-github-tokens.timer`, which runs `stackshot client vm-github-tokens` at boot and every
  30 minutes into `DIR/github-tokens.json`; a token lasts one hour. A failed fetch keeps the old file and leaves
  `sala-github-tokens.service` failed (`systemctl --user --failed`; `journalctl --user -u sala-github-tokens`). An `app.json` that holds
  anything else, such as a key, is left untouched and the install refuses. A later install without the two flags leaves an
  enabled timer running; `systemctl --user disable --now sala-github-tokens.timer` stops it. Clone with `https` remotes.
- **A daily spend stop.** See below; give the install its two flags.
- **Git and `gh`** use whatever the machine side placed there. The install sets up neither.
- **Tests run in the VM.** Its firewall refuses the private networks, so do not install a test launcher or a hook there that sends
  test or build commands to another machine. A session runs the tests its change touches and leaves the full run to CI. A web page test
  with no browser fails there rather than skipping.
- **One name, one machine.** Before a session starts in the VM, list its name on the first machine: `contrib/member/never-start.sh
  add NAME` there (it needs `SALA_NEVER_START_FILE` set in that machine's config). You type the name; nothing is read from the VM.
- **A throwaway in the VM** is retired over ssh with no words: `salamander op retire NAME --from WHO`, as the VM's user. The node
  install turns this on (`SALA_OP_SHELL_THROWAWAY`); it opens nothing for a session that is not a throwaway.
- **The way back** is to push, `salamander retire NAME` in the VM, `contrib/member/never-start.sh remove NAME` on the first machine,
  and start a new session there. `way-back-test.sh` tries the retire and the start with a throwaway session.

## A daily spend stop

The stop is a guard against a session that runs away with the VM's model key. Either kind of install, with `--node` or without,
takes the two flags. It is off until the install is given both, and neither has a default:

    ~/salamander/contrib/member/install.sh ... --daily-model-usd 40 --model-day-start 00:00+09:00

`--daily-model-usd` is the limit in US dollars a day, counted at list price. `--model-day-start` is when the day begins, a time
of day and its offset from UTC. The install adds hooks to `~/.claude/settings.json`; sessions started after it have them.

At the limit, a prompt, a tool call and a compaction are refused, and a running turn ends before its next model call. The reason shown
names the spend, the limit and when the day ends, and each refusal is a line in `~/.local/state/salamander/model-spend-stop.log`. The
next day starts at zero. When the spend cannot be counted (a transcript that cannot be read, a usage line that does not parse) model use
is refused too, and the reason says what failed. An unreadable file is tried again each time; a bad line refuses until the day ends.

To change the limit, run the install again with both flags. A later install without them leaves the stop as it is;
`--daily-model-usd off` takes it out. To work on past the limit, change it from the VM's shell.

It is not a wall, and the AWS account's own budget is still the bill's last word:

- A session with administrator rights in the VM, or one that edits the settings or the files the count is read from, gets around it.
- Usage that leaves no transcript is not counted: `claude -p --no-session-persistence`, Claude Code's own side calls, and anything
  that calls the model another way.
- The count is an estimate at list price. Regional and fast-mode premiums are not added, and a model with no price is counted at the
  dearest one.
- A reply already under way is finished, so the day can end somewhat past the limit.

## Paid through Amazon Bedrock

On an install without `--node` the key goes in `~/.aws/credentials`, as under "Model access" above. Outside the member block of
`~/.config/salamander/config` set `SALA_LANE_BEDROCK_PROFILE` and `SALA_LANE_BEDROCK_REGION`, then run `salamander lane default bedrock`
before the agents start, and give the install the two flags of "A daily spend stop".
