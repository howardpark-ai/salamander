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
`contrib/peer-forward.py` runs the one ssh connection (`contrib/sala-peer-forward.service`; neither is installed by any script), and
`peer-forward.py --authorized-key <public key file>` prints the line for the jump host: `permitopen` for those addresses alone, no command, no
listener. OpenSSH's `permitopen` does not cover unix sockets, so give that key an account of its own on the jump host, or set
`AllowStreamLocalForwarding no` for the account there.

Moving the collecting to another machine is these settings there, with direct urls and no forward. On a machine that only draws the screens
(`SALA_WEB_ROLE=screen`) the setting also places the routes there: make its proxy configuration again (`python -m sala_web.split`).

## Who sees them

The three routes (`/api/peers`, `/api/peers/<peer>:<session id>/transcript` and `.../send`) are admin routes: the owner, and where a board server is
named only its admin. Everyone else is refused and sees no row. A peer key never reaches them.

## What is taken from another machine

Nothing it sends is trusted. Answers are limited in size and time and read as JSON; only these are copied out, each checked: a row's session id, name,
status, lane, sleeping time and process number; a message's role, time and its text, thinking, command, notice, tool call and tool result blocks.
Pictures, files, links, cards and every other field are dropped. The page draws the words as plain text: no markdown, no HTML.

## Typing

Off unless `SALA_PEER_SEND=on` is set on both machines; either one alone refuses. A peer's text goes only to a live session, only at an empty
prompt: never as the answer to a permission or question dialog, never into shell mode, no line that starts with `!`, `/`, `#` or `&`, no control
characters, no files. Words typed to a session are instructions it may act on with everything that session may do.

## Not there

A conversation is read, not streamed (again every 10 seconds while it is open). No unread marks, notifications, board column or model for these
rows. They are in the Agents table only, not in search.
