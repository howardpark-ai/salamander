# The move, stopped at every step, on two virtual machines

`salamander move` has to leave one owner and one running session wherever it stops. `tests/move.sh` shows that on two made-up
hosts on one box. `rehearse.sh` shows it on two throwaway VMs, where a lost machine loses what it had not written to disk.

## What it needs

- Two libvirt VMs made with stackshot's `vm/create.py` (`--account sala`), running, with no sala installed. No login, key or token
  of a person goes into them. The script refuses when either `sala` account already has `~/salamander`, `~/.config/salamander`,
  stackshot settings or a token, an `authorized_keys` with content, or a `claude`.
- Each `VM=ADDRESS` pair has to be one machine: the guest's product UUID is compared with the domain's before anything is done.
- To run on the VM host itself, by a user with passwordless `sudo virsh`, and the maintenance key the VMs were made with.
- `--server`: an address and free port of that host, the one the VMs' firewalls allow (`create.py --server`). The stand-in owner
  server binds it for the length of the run.
- The host and the VMs reach GitHub.

```bash
contrib/move-rehearsal/rehearse.sh --key MAINT_KEY --a vm-a=ADDRESS --b vm-b=ADDRESS --server IP:PORT [--ref origin/main]
```

It installs the packages and sala as a node on both, with the test suite's fake `claude`, and makes the move's key inside VM A.
The VMs cannot reach each other, so A reaches B's sshd through a forward the script holds open from the host.

## A case

A new session on A is moved to B and the run is stopped at one point (`SALA_MOVE_STOP_AT`, eight on the source and six on the
destination). Then no machine, A, B or both lose power (`virsh destroy`). The watch's move tick runs on both until the move is
settled; its timer is off so that nothing settles a case before the power goes. Nobody runs `move --settle`.

A case passes when the record names the expected machine and `owned`, exactly one claude runs on the conversation, on that
machine, its transcript and subagent file there are the bytes it had before the move, the other machine has no transcript it
could resume, and no journal or staged copy is left.

`--only 'after-commit:lose-a dest-mid-install:lose-b'` runs chosen cases (modes: `kill`, `lose-a`, `lose-b`, `lose-both`).
A case also fails when a machine gives no answer to a check, or when any check sees two live copies, counted by conversation and
by session name. An unknown point or mode, or an empty selection, is refused before anything runs.

`--reuse` runs again on VMs the script has set up, and refuses one without its mark (`~/.move-rehearsal`). It keeps what is
installed there; with `--ref` it checks that ref out (a branch name means the branch on origin) and installs it on both
again. If that fails, the mark is gone and the VMs have to be made again. `--out DIR` holds
`results.tsv` and one log per case. All cases take about an hour. The exit code is 1 unless every case asked for passed; a failed
case's session is left as it is. Remove the VMs afterwards.

## What it does not show

- The stand-in is not the real server: its token check is its own, and only the owner record is served.
- The fake `claude` holds no conversation and writes no transcript, so nothing here tests a resume's content.
- Every move is from A to B, of an awake session. Moving back and sleeping sessions are `tests/move.sh`'s.
- The forward stands in for the network between two machines; a cut connection by itself is not a case.
- The power cut comes seconds after the stop, so writes the system had time to flush on its own are not put at risk.
- A power cut is `virsh destroy`. Disk encryption and its unlock at start are not covered.
