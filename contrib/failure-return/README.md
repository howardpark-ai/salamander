# Failure and return, on two virtual machines

With one machine destroyed the other keeps working, and a machine that returns (or comes back from an old disk) does not start
a session that moved away. `rehearse.sh` shows it on two throwaway VMs and prints one line per case.

## What it needs

- Two libvirt VMs made with stackshot's `vm/create.py` (`--account sala`), with `tmux python3 git caddy ttyd gcc` installed,
  `caddy` and `ttyd` disabled, linger on for `sala`, and no sala installed. No login, key or token of a person goes into them.
  The script refuses, before its first snapshot, when either VM has `~/salamander` or `~/.config/salamander`.
- Their firewall must allow one server, the address given as `--server`.
- A VM host that this shell reaches by ssh with passwordless `sudo virsh`, and a server host that reaches `raw.githubusercontent.com`.
  The server address is the server host's own, reachable from the VMs.

```bash
contrib/failure-return/rehearse.sh --host VMHOST --key MAINT_KEY --a vm-a=ADDRESS --b vm-b=ADDRESS \
    --server-host SERVERHOST --server IP:PORT [--ref origin/main]
```

The script snapshots both VMs, installs sala as a node on each with the test suite's fake `claude`, starts the stand-in owner
server (`standin_owner.py`, over the owner record code from stackshot's `main`), runs the cases, then puts both VMs back and stops
the server. It deletes only the snapshots it made. It takes about 15 minutes.

## Reading the result

`PASS` and `FAIL` judge what sala does. `GAP` is a known hole that the run showed, not a pass. The exit code is 1 when a case fails.

## What it does not show

- The stand-in is not the real server: its token check is its own, and only the owner record is served.
- The fake `claude` holds no conversation, so nothing here tests a resume's content.
- The move is one write of the record, the one `salamander move` commits with. No conversation is carried between machines.
- A power cut is `virsh destroy`. Disk encryption and its unlock at start are not covered.
