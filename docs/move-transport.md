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
has not committed, so the move is undone. A cut during `finish` leaves the destination the owner with an unfinished install.

Nobody has to do anything about it, nor after a power loss on either machine: `salamander watch` (its timer, every two minutes) runs
`salamander move --settle` on each machine for the moves that are unfinished there, and each side finishes or undoes its half by the owner record.
It writes `salamander-move.log`. A side that cannot tell yet (the owner record or the other machine does not answer) changes nothing and tries
again at a later run. While the unfinished moves on a machine stay the same, the watch starts three runs at successive ticks and then leaves longer
gaps between them, up to 30 minutes, saying so in its log; a new or changed one starts that over. One case waits for the machine that sent: a copy
that is staged while the record still has the session moving there stays until that machine is back.

## Design note: out of a VM, and from VM to VM

**`sala move` as it is cannot pull a session out of a VM without the VM connecting out.** The whole move runs on the source, and the source
calls the transport to reach the destination. With a VM as the source, that is the VM connecting to the operator machine, or asking for it
over a channel the operator machine opened. A callback over that ssh session's own input and output is still a way in: the VM would choose
what the operator machine runs and when. So this transport carries moves **into** a VM, and nothing here opens a path for the other direction.

The smallest change that does: let the machine that starts the move drive the source in steps, and let the source never call a transport.
The source-side steps already exist in the move; they need to be verbs:

| Verb on the source (`move-send`) | The part of today's move |
|---|---|
| `offer NAME DEST` | the source's own checks; prints what `check` reads |
| `pack NAME DEST` | journal, record `moving`, stop claude, pack; the bundle on stdout |
| `commit NAME TRANSFER SHA256` | when SHA256 is its bundle's: set the transcripts aside, record DEST `owned` |
| `close NAME TRANSFER` | drop the pane and rows here, keep the transcripts set aside |
| `abort NAME` | undo a move that has not committed, without calling a transport |

The starting machine then runs `offer`, `check`, `pack`, `stage`, `commit`, `finish`, `close`, pulling from the source with `move-send` and
pushing to the destination with `move-recv` (locally, when it is the destination). The owner record and the journal stay where they are, so
every stop still ends in the same two cases: before `commit` it is undone, after it only carried forward.

The source then needs its own forced command that accepts the `move-send` verbs, on a separate key, so the receiving key stays as narrow as
above. What a VM hands back is data from a less trusted machine: the receiving side must keep checking every name and path in a bundle.

**VM to VM** is the same drive from a relay host outside both VMs (the operator machine will do), which reaches each through its host. The
bundle passes through the relay and is deleted there afterwards. The VMs never connect to each other.
