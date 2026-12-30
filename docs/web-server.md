# A web server that follows releases

A machine that only serves the web page and holds its secrets. Nobody signs in to it. It takes releases by itself, and another
machine watches it. This page says what the code does and what has to be set up around it: none of the units, accounts or
rules below is made by `install.sh`, `deploy.sh` or `release.sh`. Operating-system patches are not part of this.

## Following releases

`lib/server_follow.py`, run by a timer on the server, takes the branch `released` and nothing else. Merged `main` is never
taken. Each run:

1. Fetches `released` and `main` over `https://`, with no credential, no user or system git config and no prompt.
2. Stops there if `released` is where the server already is.
3. Refuses if the branch is missing (`ref-missing`), its commit is not in the history of the `main` just fetched
   (`ref-not-on-main`), or it does not contain the running commit (`ref-older`): the server never takes an older one. The
   running commit is read from the checkout, so a lost or damaged status file changes nothing.
4. Checks the commit out, runs `uv sync --frozen --no-build --no-install-project --no-dev`, restarts the units, and waits for
   the web app to answer 200 with every unit active.
5. On a failed step (`checkout-failed`, `sync-failed`, `restart-failed`, `probe-failed`) puts the previous commit back the same
   way. This is the only way the server goes back. When it fails too the result is `rollback-failed`.

A commit that failed three times is left alone until `released` moves. A run that is cut off is finished by the next one.
To undo a release, revert it on `main` and release the revert. Logs stay in the server's journal.

| setting | what it is |
|---|---|
| `SALA_FOLLOW_URL` | the repository, `https://`, with no user or password |
| `SALA_FOLLOW_CHECKOUT` | the checkout the follow account owns (made on the first run) |
| `SALA_FOLLOW_UNITS` | the units to restart, space separated |
| `SALA_FOLLOW_PROBE_URL` | an `http://` address of the web app that answers 200, such as `http://localhost/manifest.webmanifest` |
| `SALA_FOLLOW_PROBE_SOCKET` | the app's unix socket, when it listens on one |
| `SALA_FOLLOW_PROBE_SECONDS` | how long to wait for that answer (default 60) |
| `SALA_STATUS_FILE` | the status file |

`uv`'s own variables (`UV_PYTHON_INSTALL_DIR`, `UV_CACHE_DIR`, `UV_PYTHON` and the rest) come from the unit's environment.
Exit: 0 healthy, 1 failed (the status says which step), 2 a setting is wrong.

## The status read

With `SALA_STATUS_KEY_FILE` set in sala-web's environment (or sala's config file), `GET /api/server-status` with the key in the
header `X-Sala-Status-Key` answers the status file named by `SALA_STATUS_FILE`. A missing or wrong key is a bare 401, and so is
every request while the key file is empty. Unset, there is no such route. The key is the whole gate: no sign-in is asked.

The answer holds the deployed commit, the last result, the time of the last run (epoch seconds), the names of failed systemd
units and two failure counts (`total`, `in_a_row`). It is built field by field: no log line, path, setting value or address
is passed on. A unit's instance is dropped (`job@.service`), and a unit whose name spells a path keeps its kind alone
(`*.mount`).

On the screen server ([web-proxy.md](web-proxy.md#screens-on-one-machine-sessions-on-another)) the proxy configuration passes
this one path to the server's own sala-web without the proxy key, when the setting is in the environment the configuration is
made in.

## The watch

`lib/server_probe.py`, run by a timer on **another** machine, reads the address twice: with no key it must answer 401, and with
the key the status must be fresh and healthy. A problem, or silence, is looked at three times and then raised with
`sala alert` (`SALA_NOTIFY_CMD`). The same problem is raised once; it can be raised again after the server has been healthy.
A deploy in progress counts as neither.

| setting | what it is |
|---|---|
| `SALA_PROBE_URL` | the status address, `https://` (`http://` for the same machine only) |
| `SALA_PROBE_KEY_FILE` | a file holding the read key |
| `SALA_PROBE_STATE` | where the last raised problem is kept (default `~/.local/state/salamander/server-probe.json`) |
| `SALA_PROBE_MAX_AGE` | seconds after which a status is stale (default 900) |
| `SALA_PROBE_TIMEOUT` | seconds for one whole request (default 30) |
| `SALA_PROBE_WAIT` | seconds between the three looks (default 15) |

The certificate is checked against the system's trust store; `SSL_CERT_FILE` names a private authority.

The updater trusts nothing in the checkout's git setup: before each git call it writes the whole config itself, drops
what would pull in other config or history, and ignores every `GIT_*` variable. Each run first removes the links, the refs
and the lock files under `.git`, so nothing else may run git in that checkout. What to take comes from the remote's own
answer; the running commit is kept in `.git/sala-running`.

A `main` that was rewritten no longer contains the running commit, so every run answers `ref-older`. Someone with access to
the machine has to remove the checkout; the next run makes it again.

## To set up on the server

- **Root-owned tools.** `uv`, `git` and `python3` are root-owned and not writable by either account.
- **Two accounts.** The *follow* account owns the checkout, the environment, uv's cache and Python, and the status file's
  folder, and holds no credential. The *web* account runs sala-web and only reads them.
- **The updater's own copy.** Install `lib/server_follow.py` as a root-owned file outside the checkout, and run that copy with
  `python3 -I`, so a released commit cannot change what updates the server. A newer updater is installed by the same step.
- **A oneshot service and its timer**, as the follow account, with the settings above, `UMask=0022` and `TimeoutStartSec=2400`
  (a slow failed deploy and its way back). Every 5 minutes fits the probe's default age. Harden it as
  `web/contrib/sala-screen-update.service` is.
- **A polkit rule** that lets the follow account `restart` the units of `SALA_FOLLOW_UNITS`, and no other verb or unit. Nothing
  else needs root: the updater asks `systemctl` with `--no-ask-password`, with no sudo.
- **Reach to the app's socket.** The follow account must be able to connect to it for the probe. The screen server's web unit
  keeps its runtime directory to its own account (`RuntimeDirectoryMode=0700`), so this needs a group on the directory and the
  socket, or a loopback listener.
- **The web unit's environment**: `SALA_STATUS_KEY_FILE`, `SALA_STATUS_FILE`. The proxy's unit needs `SALA_STATUS_KEY_FILE` too.
- **The key file**: a random secret, owned by root and readable by the web account's group only (`0640`).
- **The network**: the watching machine must reach the status address. A firewall or a proxy in front with a sign-in of its own
  has to pass this one path.
- **The first run**: `released` must exist before the server can take anything.

## To set up on the watching machine

A checkout of this repository, a oneshot service and timer (every 5 minutes) running `python3 -I <checkout>/lib/server_probe.py`
with the settings above, a `0600` copy of the read key, and `SALA_NOTIFY_CMD` in sala's config. The alert only goes out while
this timer runs, so it belongs on a machine whose own failed units are watched.

## To set up for releases

**The release step moves the branch**, after the change is merged and released:

```sh
git push origin <released commit of main>:refs/heads/released
```

It needs a credential with write access to the repository's contents.

**Only that step may move it.** In the repository's settings, a *branch ruleset* targeting `released` with **Restrict
creations**, **Restrict updates** and **Restrict deletions**, whose bypass list holds only the identity the release step pushes
with (a GitHub App installed with *Contents: write*, or a deploy key with write access). Leave people, roles and other apps off
the list. Create the branch before turning the rule on, or with the release identity. The server's own checks
hold whatever the rule says, so a mistake here can release an unreleased commit of `main`, never one from outside it or one
older than what runs.
