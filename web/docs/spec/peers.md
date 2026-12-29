# Other machines' sessions

Status: built and tested against a second copy on one machine; not tried against a real second machine.
Tests: `test_peers.py`, `test_peers_ui.py`, `test_peer_key.py`, `test_send.py`

One machine shows the sessions of others: their rows in the Agents table and each conversation on its own page. Off unless `SALA_PEERS_FILE` is set
there; the file is read at each request, so unsetting the setting or emptying the file switches all of it off.

## On each other machine

A second key that opens the reads and nothing else (`docs/web-proxy.md`, *The peer key*; `contrib/member/install.sh --peer-key-file`).

## On the collecting machine

`SALA_PEERS_FILE` names a JSON file:

    {"peers": [{"name": "vm-a", "url": "https://vm-a.example.test:8443", "key_file": "/path/vm-a.key", "cert_file": "/path/vm-a.crt"}]}

`name` is shown on the page (lowercase letters, digits, dashes). `cert_file` holds that listener's certificate: the connection is accepted only when
the certificate is exactly that one, and the key is sent only after that. Eight peers at most.

Where the listeners are reachable only through a jump host, add to each peer `"forward": "<its address>:8443"`, give it a url of
`https://127.0.0.1:<local port>`, and add `"forward": {"jump": "user@host", "key": "/path/forward.key"}` beside `peers`.
`contrib/peer-forward.py` runs the one ssh connection (`contrib/sala-peer-forward.service`; neither is installed by any script).

### The jump host

The forwarding key gets an account of its own, never a person's: no option on a key line stops it from listening on a unix socket there (`-R`), the
account's sshd settings do. Put the same `peers.json` through `contrib/peer-forward.py` and, as root on the jump host:

    useradd --system --no-create-home --shell /usr/sbin/nologin sala-peer && usermod -p '*' sala-peer
    peer-forward.py peers.json --sshd-config sala-peer      # into /etc/ssh/sshd_config.d/sala-peer-forward.conf
    peer-forward.py peers.json --authorized-key key.pub     # into /etc/ssh/sala-peer-forward.keys, mode 644
    sshd -t && systemctl reload ssh

Read the block before installing it: it allows a forward to the peers' listeners and refuses a shell, a command, sftp, any other address, unix
sockets and every listener on the jump host. Check what sshd will apply with `sshd -T -C user=sala-peer,host=x,addr=192.0.2.1`. Where the jump
host's `sshd_config` has `AllowUsers` or `AllowGroups`, the account has to be in it. The forward's `"jump"` is then `sala-peer@<jump host>`.
`tests/test_peer_forward_sshd.py` tries each of these against an sshd of its own.

Moving the collecting to another machine is these settings there, with direct urls and no forward. On a machine that only draws the screens
(`SALA_WEB_ROLE=screen`) the setting also places the routes there: make its proxy configuration again (`python -m sala_web.split`).

## Who sees them

The three routes (`/api/peers`, `/api/peers/<peer>:<session id>/transcript` and `.../send`) are admin routes: the owner, and where a board server is
named only its admin. Everyone else is refused and sees no row. With neither an owner list nor a board server deciding, all three are\nrefused to everyone. A peer key never reaches them.

## What is taken from another machine

Nothing it sends is trusted. Answers are limited in size and time and read as JSON; only these are copied out, each checked: a row's session id, name,
status, lane, sleeping time and process number; a message's role, time and its text, thinking, command, notice, tool call and tool result blocks.
Pictures, files, links, cards and every other field are dropped. The page draws the words as plain text: no markdown, no HTML.

## Typing

Off unless `SALA_PEER_SEND=on` is set on both machines; either one alone refuses. A peer's text goes only to a live session, only at an empty
prompt: never as the answer to a permission or question dialog, never into shell mode, no line that starts with `!`, `/`, `#` or `&`, no lone `exit`,
`quit`, `:q` or `:wq` (with or without `!`), no line that starts with `<`, no text that starts with `[`, none of the program's own tags (`<system-reminder>` and the like,
anywhere in the text), no text that is only digits, no control characters or variation selectors U+E0100 to U+E01EF. A refused and an
accepted send are both logged on the receiving machine, never with the text. Words typed to a session are instructions it may act on with everything that session may do.
They arrive as the owner's own words, with nothing that says where they came from. Switching typing on makes every copy of the read key a typing key:
set a fresh peer key at that moment.

Pictures and files go with the words, at most 8 a message, under the same setting and key (`POST /api/upload` there). A png, jpeg, gif or webp is
judged by its bytes, has the image upload's size limit and a random name. Any other file is 64 MB at most, sent in one request (the chunked routes
stay closed to the key), and stored not executable in a random folder of the uploads folder under its own name made safe. The disk floor applies,
no path goes back and the key reads no upload. The session gets the stored path, as with a file attached on its own machine.

## Not there

A conversation is read, not streamed (again every 10 seconds while it is open). No unread marks, notifications, board column or model for these
rows. They are in the Agents table only, not in search.
