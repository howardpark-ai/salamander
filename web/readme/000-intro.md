# sala (web/)

**The app is called sala**, at
whatever address it is served on, e.g. https://sala.example.com ([*Hosts*](docs/spec/hosts.md)). Only what a user
sees carries the name: the directory `web/`, the package `sala_web`, the command `sala-web`, the units
`sala-web.service` and `sala-web.socket` and the socket path are named sala-web ([*Renamed units*](docs/renamed-units.md)), the settings are named `SALA_WEB_*`, and this document says sala-web wherever it
means one of those.

A claude.ai-like web UI for the Claude Code sessions running in tmux on this machine: every session in one table (the
Overview's Agents tab, shown with the Advanced switch on, which can group them by project), each session's transcript rendered as a chat, its tmux pane in a Terminal tab (the existing ttyd at
<sala's address>/tty/), and a composer that types a message (with pasted images and files) into the session's pane.

It lives under `web/` of the salamander repo (`~/salamander/web` on the machine) and is changed and deployed the way
sala is, [*Deploying*](docs/deploying.md).

