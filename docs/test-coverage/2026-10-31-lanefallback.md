### `tests/lanefallback.sh`: new (Sat Oct 31st 2026)
The automatic lane fallback (docs/lanes.md, *The lane fallback*). Fakes only: the compiled fake claude on
`sala-test-*` panes in a private tmux server (`tmux -L sala-lanefallback-<pid> -f /dev/null`, isolated HOME, locked and removed
on exit), `systemd-run` and `systemctl` stubs, Slack a file, a stub `claude auth status` for the sign-in watch. Covered: the
map (defaults, the sdk and awsplatform names, `none`, a configured map, a dormant or unready fallback gives rc 1 and a plain
reason, one hop each way); the plan (`lane fallback --dry-run` names the dead lane, the fallback, each session, a model change for a session whose model the fallback lacks, the master last, the default and the jobs, and changes no lane row, default, home or model, relaunches
nothing and queues nothing; a lane that is not dormant is refused); the triggers (a lane's refused usage answer through `watch
--signin` and `lane dormant` by hand each queue ONE operation from sala-watch with the fallback's standing words as the words;
`--no-fallback` and `SALA_LANE_FALLBACK_AUTO=off` queue none; with no usable fallback nothing is queued and the one post carries
"not moved automatically: …"); the move end to end through the queue (rows, relaunches by `proc_lane`, that session on opus with its home model kept, the default and its home, the master through the rescue, a session of another lane untouched, ONE
Slack post naming the lane, the fallback, each session and "model-x → opus", no inbox line to sala-watch); stay (`lane active`
moves nothing, the HOME column and the way back, `lane <home> <session>` and `lane default <home>` clear the home rows, moving
back restores no model); jobs (`lane exec` on a dormant lane runs on bedrock with one stderr line; none when the switch is off;
the "no usable fallback" line); a queued move whose fallback went dormant meanwhile ends stuck (exit 4) with no `claude -p`
helper; queue-time refusals (no usable fallback, unknown lane, extra words). Not covered: a real Bedrock launch, a real
`systemd-run` unit, a real Slack post, the live `claude auth status` of a lane with no subscription.
