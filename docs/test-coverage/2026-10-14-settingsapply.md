### `tests/settingsapply.sh`: new, 40 (Wed Oct 14th 2026)

The settings-apply service (`lib/settings-apply.sh`; `watch`'s `settings_tick`; `provision --quiet` and
`SALA_PROVISION_RESULT_DIR` in `lib/provision.sh`): a Claude Code settings change that lands in the config repo, applied by sala on a machine and its peers and never by a session. It writes `~/.claude/settings.json` on every box unattended, so every
check guards a box from a wrong or lost write: the kill switch reading and writing nothing; the first tick recording the
fingerprint and the commit and launching one `sala-auto-settings` unit for the boxes behind it (an asleep box left out
until the heartbeat store says it answers, then its own launch), each box's first look dry — "would apply" in the step's
words, recorded, no apply run, no backup, the file untouched; an unchanged spec launching nothing; a spec change → the
check, the backup beside settings.json here and over ssh (`settings.json.bak-sala-settings-<stamp>`, the step's own
`.bak-provision-*` too), the apply only where a settings step drifts, provision's check after it, the applied line in the
step's words and one diff line per key changed (`model: "sonnet" → "opus"`), the steps script sent exactly the
settings-class steps with `repo` first, nothing posted; repo-only drift applying nothing; a failing step: one post with
the step's own words (`fold_check` now keeps an apply's own failed line instead of replacing it with "still off"), the
box retried after `SALA_SETTINGS_RETRY` for itself alone with no second post, then fixed with the fail cleared; the
hourly retry gate held only for a box whose last try failed (a box that succeeded on an older spec is due at once); a
settings.json that no longer parses after the apply put back from the backup, the box a failure posted once; a step name
no script lists refused by provision before any box, logged and posted once per fingerprint, every box applied once the
steps are back; two runs at once (the second exits 75 with the lock line, the first ends on its own); the unit still
active → no launch, said once over two ticks; an offline box recorded as offline (not failed), the stale post once per
fingerprint naming it, the box applied once it answers; `--check` printing the verdict (in step, or what it would apply)
and writing nothing; `--status`; `provision --quiet` alone refused. Not checked: a real systemd unit (the stub runs the
unit's command at once, so `wd_launch`'s `--fixed` refusal by systemd is not exercised), a real ssh (the stub switches HOME
to the host's folder), the real provision step scripts and their spec items, a real
Slack post, the 5-minute offline backoff (reset by hand), a run from a Claude pane (provision's master guard).

Changed on Thu Oct 15th 2026 (no master): the suite calls `as_op_unit` right after it sets its HOME
(`tests/lib.sh`, header 5). Its `systemd-run` stub runs the `sala-auto-settings` unit's command in the suite's own shell,
so the apply leg's `provision` (the check leg passes on `--check` alone) reaches the guard from under the Claude session
that runs the suite, which with no master is refused and pointed to `sala op`; the real unit runs in its own systemd
cgroup with no Claude session above it, and the cgroup file stands for that. The counts are unchanged.
