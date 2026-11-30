### A front agent is one by its role or by SALA_CHAT_SESSION, never by its name alone: `tests/sleepverbs.sh` +6, `tests/sleepasked.sh` +3, `tests/op.sh` +12, `tests/briefing/sdk.sh` +7 (Sat Nov 28th 2026)

Sleep by name: a back agent and a session with no role named `*-main` may sleep; one with role front and the session `SALA_CHAT_SESSION` names may not. The reply for a gone
pane, with `[for <owner>]` first: with the setting set it goes to a live `<name>-main` whose role is front, else (no such session, not live,
role back or unknown) to nobody, a live setting's session included; unset, to `<name>-main` unless that session's role is back. A from that
is no session (`sala-watch`, `sala-web`, a plain shell) tells nobody, and sala's own Shell session, a tmux session with no claude, ends in
the failure line. The release
watcher's relay: the `[for <owner>]` line by role, else the setting, and with it unset and no role, by the `*-main` name. A `*-main` front agent in `tests/sleepverbs.sh`
is now tagged with its role.
