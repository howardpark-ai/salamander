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

4. In the operator machine's salamander config, and in the VM's: `SALA_MOVE_TRANSPORT=` the full path of `bin/sala-move-ssh` (a path without
   spaces). `move-recv` refuses on a machine whose config names no transport. In the VM it opens nothing: the VM has no move key.

## What the move key can do

Run `move-recv check`, `stage`, `finish` and `discard` in the VM, with a session name and a transfer id of the shapes `lib/move-args.sh` holds.
No shell, no other verb, no file copy, no forwarding: the caller's command line reaches the receiving script as one string that no shell reads.
`stage` takes a bundle only for a session the owner record has on its way to this machine. The bundle holds the transcripts of that session's
conversations, its own chat files and uploads, and nothing else: no `.git`, `.claude` or `.mcp.json` in any path, nothing through a link, no
change to a file there other than adding to it (chat files aside), no other session's conversation or registry id. The session is never
resumed inside a folder a move writes. A bundle may take `SALA_MOVE_MAX_MB` (4096) and always leaves 100 MB of disk free.
It can still do what a move does: whoever holds the key can install a conversation in the VM and have it resumed, so guard it as access to the
VM's account.

## A cut connection

`ssh` exits 255 and the move sees a failed step. A cut during `stage` leaves a short bundle, which the receiving side refuses, and the source
has not committed, so the move is undone. A cut during `finish` leaves the destination the owner with an unfinished install: run
`salamander move --settle NAME`, which runs `finish` again.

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
