# sala for one person in their own VM

An unattended install: one VM, one person, two agents (a chat session and a background agent). Nothing here needs `gh` or a private file, except `--home-jobs` (below).

## Before it

Whoever makes the VM installs `tmux python3 git caddy ttyd` (`/usr/bin/caddy`, `/usr/bin/ttyd`), `uv` and `claude` for an ordinary user
without administrator rights, clones this repository as that user, and places three files that user can read: the proxy key (a random
line shared with the front server), and the HTTPS certificate and its private key. With `--mcp-url`, also one stackshot agent key per
agent in `~/.local/state/salamander/agent-keys/<name>.key` (mode 600). The proxy key and the agent keys are made new for this VM and
used on no other. A key file another user owns must be closed to everyone else (mode 640, this user in its group), or the install refuses.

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

The install starts no agent and signs nobody in. The person runs `claude auth login` once, in the VM's shell. The agents are then started
with `sala spawn` (the chat session in `~/cos/front`, the background agent in `~/cos/back`). A daily timer (`update.sh`) fast-forwards the
checkout and runs the install again. It first asks the new commit's `install.sh --check` (the refusals only, nothing changed), and a
refused update fails the unit and leaves the checkout where it was.

## Two machines, one person (`--node`)

One person's sala can run on two VMs. Install each with `--node`, and exactly one of them also with `--home-jobs`:

    ~/salamander/contrib/member/install.sh --node --home-jobs --board example --email person@example.com \
        --proxy-key-file /path/proxy.key --tls-cert /path/tls.crt --tls-key /path/tls.key

The machine with `--home-jobs` (the home) names the chat session and runs the jobs that must run once: the background-agent starter,
the daily release, the timings refresh, the PR-watcher cleanup and the unit-gap check. The other machine runs none of them, names no chat
session, and refuses to install while a merge queue file there says `mode = "on"`. Without `--home-jobs` anywhere, those jobs run nowhere.

A node gets no role files and no agent keys (`--mcp-url` is refused), and its checkout is `~/salamander` on both machines. It has no
update timer: bring both checkouts to one commit and run the install again.

The release and timings jobs run on the home, so `--home-jobs` is refused unless `gh` is signed in there, `git push` to `origin` works
without asking, and `~/.config/salamander/clean-text-deny` holds the private names a release must not print (one regular expression per line).
The install asks these in a user unit with the jobs' `PATH`, so a token, an SSH agent or a `gh` that only your shell has does not count;
a GitHub token in the units' own environment is refused too.

To move the home, run the install again on the old home without `--home-jobs` (it stops the jobs there), then on the new one with it.
A run that is refused says why and stops nothing: see the old home's run end with `done` before you install on the new one.
