# The transport of `sala move`

`salamander move` runs `$SALA_MOVE_TRANSPORT MACHINE VERB ARGS...`, which has to run `salamander move-recv VERB ARGS...` on MACHINE with the
caller's stdin and stdout. This is that command over ssh:

| File | Runs on | What it does |
|---|---|---|
| `bin/sala-move-ssh` | the machine that sends | checks the arguments, then `ssh` to the host `sala-move-MACHINE` |
| `bin/sala-move-recv` | the machine that receives | the forced command of the move key: runs `salamander move-recv` and nothing else |

## Who may start a connection

- A move that involves the operator machine is started from the operator machine, in both directions. A VM gets no way into the operator
  machine: no key for it, no forwarded agent, no reverse or local forwarding, and no open channel on which it can ask for something.
- There is no VM-to-VM link.
- So only the operator machine (or a relay host outside the VMs) holds a move key, and only VMs authorize one. Never add a move key to the
  operator machine's `authorized_keys`.

## Setting it up (into a VM)

Reach the VM with a jump through its host. The port the host forwards to a VM of `vm/create.py` (stackshot) leads to the VM's HTTPS listener
and answers the server's address alone, so ssh does not go that way. The host itself reaches the guest's port 22 on the guest's address.

1. On the operator machine, make a key that is used for nothing else and has no passphrase (no agent is consulted):

   ```
   ssh-keygen -t ed25519 -N '' -f ~/.ssh/sala-move
   ```

2. In the VM, in the account that runs sala, add one line to `~/.ssh/authorized_keys` (the VM's maintenance account does this):

   ```
   restrict,command="~/salamander/bin/sala-move-recv" ssh-ed25519 AAAA... sala move
   ```

   `restrict` turns off the terminal, every forwarding and `~/.ssh/rc`. The same key must not be authorized anywhere without both options.

3. On the operator machine, `~/.config/salamander/move-ssh` (`SALA_MOVE_SSH_CONFIG` names another file). MACHINE is the VM's name on the
   owner record:

   ```
   Host vm-host
       HostName host.example.test
       User operator
       IdentityFile ~/.ssh/id_ed25519
       UserKnownHostsFile ~/.ssh/known_hosts

   Host sala-move-MACHINE
       HostName GUEST_ADDRESS
       User member
       ProxyJump vm-host
       IdentityFile ~/.ssh/sala-move
       UserKnownHostsFile ~/.ssh/known_hosts.sala-move
       HostKeyAlias sala-move-MACHINE
   ```

   GUEST_ADDRESS is the address `vm/create.py` gave the guest. Put the VM's host key in that known-hosts file from the VM itself (`/etc/ssh/ssh_host_ed25519_key.pub`), under the name `sala-move-MACHINE`;
   an unknown or changed key is refused. A rebuilt VM has a new host key.

   `sala-move-ssh` puts its own settings above this file's, for MACHINE and for the jump host: no agent, no forwarding, no shared connection, only
   the key named here, only a known host key, never a question. ssh hands a jump host this file and none of the command line's options, so the
   settings go in as the head of the file ssh is given, `~/.local/state/salamander/move-ssh.used`, which each run writes again. So the jump
   host's key has to be in a known-hosts file and its `IdentityFile` named here, as above.

4. In the operator machine's salamander config, and in the VM's: `SALA_MOVE_TRANSPORT=` the full path of `bin/sala-move-ssh` (a path without
   spaces). `move-recv` refuses on a machine whose config names no transport. In the VM it opens nothing: the VM has no move key.

## What the move key can do

Run `move-recv check`, `stage`, `finish` and `discard` in the VM, with a session name and a transfer id of the shapes `lib/move-args.sh` holds.
No shell, no other verb, no file copy, no forwarding: the caller's command line reaches the receiving script as one string that no shell reads.
All four refuse unless the VM's own config names a transport and has `SALA_OWNER_GATE=on`.

The VM decides what it accepts from its own files and from the owner record, never from what the bundle says about itself:

- **Only a session that is on its way.** `stage` takes a bundle while the owner record has that session moving on another machine, and writes down
  which transfer it took, the bundle's sha256 and the record's epoch (`moves-in/.arrivals/NAME`). `finish` installs those bytes and no others, and
  only when the record then went to this machine at the very next epoch. A name this machine owns already is no way in, whatever its state here.
- **Only a name it starts.** A name on the VM's never-start list, off its only-these list, in `SALA_NO_RELAUNCH`, or that of its Remote Control
  server or web shell is refused: the session would have an owner there and never run.
- **Nothing of another session.** The conversation, the registry id, the chat files, the uploads and the name have to be the session's own or new
  here. A registry id that is here in any state, live or retired, is refused unless this machine itself marked that row as one that moved away
  from here. Aliases and earlier conversations that another session has are left out of the row. The row is built again from the fields a move
  carries, so a bundle cannot add one.
- **Plain files in the session's own places.** A member that is not a regular file (a link of either kind, a device) is refused, and so is a path
  with `.git`, `.claude` or `.mcp.json`, anything through a link, an upload folder another session uses, and a change to a file that is here other
  than adding to it (the session's own chat files aside). The session is never resumed inside a folder a move writes.
- **A bounded size.** A bundle may take `SALA_MOVE_MAX_MB` (4096), packed and unpacked, its headers counted, and 100 MB of disk stays free.

What is left to it: whoever holds the key can send the bundle of a session that is really on its way there before the machine it leaves does. That
move then fails and is undone, because the machine it leaves compares the sha256 before it gives the session up. So guard the key all the same.

## A cut connection

`ssh` exits 255 and the move sees a failed step. A cut during `stage` leaves a short bundle, which the receiving side refuses, and the source
has not committed, so the move is undone. The receiving side may not be told that the connection went: it gives up after 120 seconds in which
nothing arrived, removes what it had, and frees the session for the next run. A cut during `finish` leaves the destination the owner with an
unfinished install.

Nobody has to do anything about it, nor after a power loss on either machine: `salamander watch` (its timer, every two minutes) runs
`salamander move --settle` on each machine for the moves that are unfinished there, and each side finishes or undoes its half by the owner record.
It writes `salamander-move.log`. A side that cannot tell yet (the owner record or the other machine does not answer) changes nothing and tries
again at a later run. While the unfinished moves on a machine stay the same, the watch starts three runs at successive ticks and then leaves longer
gaps between them, up to 30 minutes, saying so in its log; a new or changed one starts that over. One case waits for the machine that sent: a copy
that is staged while the record still has the session moving there stays until that machine is back.

## Out of a VM, and from VM to VM

`move NAME --to MACHINE` runs on the source, which calls the transport to reach the destination. With a VM as the source that would be the VM
connecting out, so for that direction the move is **driven** from the operator machine instead:

```
salamander move NAME --source MACHINE --to MACHINE [--dry-run]
```

The operator machine opens every connection, to the source with `move-send` and to the destination with `move-recv`. Neither VM connects anywhere,
and neither gets a key, a route or an address that leads to the operator machine or to the other VM. It is also how a session goes from VM to VM:
the bundle passes through the operator machine, in a file that has no name there, so it is gone when the run ends, also when the run is killed. (`lib/move-drive.sh`)

| Verb on the source (`move-send`) | What it does |
|---|---|
| `status NAME` | how far a move of NAME is: `none`, `gone MACHINE` when it is not there and the record names another, or `moving` or `committed` with its transfer id and destination |
| `offer NAME DEST` | the source's own checks; prints what `check` reads |
| `pack NAME DEST TRANSFER` | refuses a DEST the owner record does not know; journal, record `moving`, stop claude, pack; the bundle on stdout (the same bytes when asked again). A reader that reads nothing for `SALA_MOVE_IDLE` seconds (120) ends it |
| `renew NAME TRANSFER` | the run is still at work on it: the lease starts again |
| `commit NAME TRANSFER SHA256` | when SHA256 is its bundle's: set the transcripts aside, record the destination `owned` |
| `close NAME TRANSFER` | drop the pane and rows there; the transcripts stay set aside |
| `abort NAME TRANSFER` | undo that move when it has not committed; exit 3 when it already has, 4 when the unfinished move there is another transfer |

The owner record and the journal are where they are in any move, so every stop ends in the same two cases: before `commit` the move is undone,
after it only carried forward.

### Setting it up (out of a VM)

The sending side has its own forced command and its own key, so the receiving key stays as narrow as above.

1. On the operator machine: `ssh-keygen -t ed25519 -N '' -f ~/.ssh/sala-move-send`
2. In each VM, a second line in `~/.ssh/authorized_keys`:

   ```
   restrict,command="~/salamander/bin/sala-move-send" ssh-ed25519 AAAA... sala move send
   ```

3. In `~/.config/salamander/move-ssh`, a second entry for the VM, the same as `sala-move-MACHINE` but for its name and key:

   ```
   Host sala-move-send-MACHINE
       HostName GUEST_ADDRESS
       User member
       ProxyJump vm-host
       IdentityFile ~/.ssh/sala-move-send
       UserKnownHostsFile ~/.ssh/known_hosts.sala-move
       HostKeyAlias sala-move-MACHINE
   ```

4. `SALA_MOVE_TRANSPORT` as above, on the operator machine and in both VMs' configs.

Whoever holds this key can read the conversation and chat record of any session of the VM that may move, and stop or hand over that session. It is
worth more than the receiving key: keep it on the operator machine only. What a VM sends back is data from a less trusted machine; the receiving
VM checks every name and path in it, and the operator machine only stores and forwards it (up to `SALA_MOVE_MAX_MB`).

### A cut link, on a driven move

Either link may go at any step. Run the same command again once it is back; it takes the move up where it stands.

- **Before `commit`.** The run tries to `abort` on the source. If the source cannot be reached, its own watch undoes the move once no step has been
  driven for `SALA_MOVE_LEASE` seconds (900). Until then `--settle` leaves it alone, so that it is not undone under a run that is still working.
  The lease starts again while the bundle leaves the source, and the run renews it while the destination takes it, so a long transfer is not undone.
  The session is stopped for that long at most, plus the watch's next tick.
- **After `commit`.** The destination owns the session and finishes the install by itself (its watch). The source keeps a stopped pane, which the
  next run of the same command closes. The source cannot close it alone: it cannot ask the destination anything.
- A source that commits late is safe: its watch's undo took the owner record to a later epoch, so the commit is refused.
