### `tests/aws-platform-lane.sh`: new, 100 (the aws-platform lane, Fri Oct 23rd 2026); 108 since the rename

The aws-platform lane (`lib/common.sh` "lanes" and `lane_check`, `lib/lane.sh`): the Claude API signed with
the AWS profile `example-bedrock` (SigV4), beside the bedrock lane, modelled on
`tests/bedrocklane.sh`. What is guarded is the workspace id, the profile and the launch line. **The workspace id** is not known
yet, so the lane must refuse while the knob is empty and say which knob: `lane_check` is asked with a good profile and an empty
id, then with ten malformed ids (`abc`, `wrkspc_`, a hyphen, upper case, a space, a semicolon, a `$(…)`, a dot, a prefix, a
leading blank), the refusal never repeating the value; `wrkspc_01EXAMPLE_def` is accepted. **The profile and the rest** are the
bedrock suite's checks again for this lane (header line only, a comment or a longer name does not count, an unreadable
`--mcp-config`, no launcher, a malformed region or model id, an administrator profile refused without repeating its name). **The
launch line** is compared with the brief byte for byte and runs through a shell: `env -u CLAUDE_CODE_USE_BEDROCK -u
CLAUDE_CODE_USE_FOUNDRY -u ANTHROPIC_AWS_API_KEY`, then profile, `CLAUDE_CODE_USE_ANTHROPIC_AWS=1`, workspace, region and the
three plain API model ids; the line never sets the Bedrock or Foundry flag, and a shell that holds all three passes none of
them on, counted. **End to end**: the fake claude logs its environment (`FAKE_AWSP_LOG`, new): recorded and relaunched through
the direct sweep with exactly the lane's variables, `proc_lane` reads aws-platform, the pane's shell never held them, no
settings file, no credential value anywhere; a recycle and a spawn keep it, a switch back to subscription-1 clears it; **a pane whose shell
holds the Bedrock flag, the Foundry flag and a workspace key** (made with the tmux session's `-e`) comes back on the lane with
none of the three in its claude. `proc_lane` is also read from real processes' environments (bedrock before aws-platform, only
the exact value 1, an SDK entrypoint before both, a key beside the flag does not make it api). Existing suites changed with it:
`lanefields.sh` (five lanes, the aws-platform fields, its refusal), `lanedormant.sh` (the picker lists), `rescue.sh` and
`lanes.sh` (one assertion each). Web (`web/tests/`): `test_sessions.py` reads both AWS lanes in sala-web's own `proc_lane`
(bedrock first, an SDK entrypoint before both), `test_lane_dormant.py` and `test_new_session.py` the New session form's lane
list (bedrock and aws-platform offered; a dormant one hidden), `test_lane_details.py` the aws-platform record and its page. Not
checked, because nothing here can reach AWS: the real endpoint, the SigV4 signing, whether
the provider accepts the pinned Sonnet 5.5 and Haiku 5.5 ids (by pattern; the installed CLI's own built-ins for this
provider are Sonnet 4.6 and Haiku 4.5; see `config.example`), the workspace id's real shape beyond the doc's example, a real
credential chain.

Renamed Mon Oct 26th 2026 (the lane name `awsplatform` read badly): the file was
`tests/awsplatformlane.sh`, the lane `awsplatform`. +8 checks in a closing section, "the old name": the old word typed to
`sala lane` still records and relaunches the lane (as aws-platform, with a note on stderr), a `lanes.tsv` row written before the
rename revives the pane on the lane and is rewritten by the next write, and `sala lane --migrate` leaves the file as new. The
`proc_lane` loop waits for the process's environment instead of a fixed 0.3 s (a fixed wait could lose that race on a busy machine). The rename's
own guard is `tests/lane-rename.sh`, below; the rename of the two login lanes is `tests/lane-subscription-codes.sh`.
