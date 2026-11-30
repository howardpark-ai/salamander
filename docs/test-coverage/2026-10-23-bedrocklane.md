### `tests/bedrocklane.sh`: new, 67 (the bedrock lane's launch, Fri Oct 23rd 2026)

The bedrock lane (`lib/common.sh` "lanes" and `lane_check`, `lib/lane.sh`): Claude on Amazon Bedrock through the AWS profile
`example-bedrock`, launchable like the api lane. Before this, `lane_check bedrock` refused it as not set up and
`lane_env_names` / `lane_env_prefix` knew nothing of it. What is guarded is the profile and the launch line, by the rule above.
**The profile**: `lane_check` looks for the `[example-bedrock]` header line only (a commented header, a longer profile name and
the bare word do not count; trailing blanks and a CR do), and no dummy value of the credentials file appears in any output;
each missing thing (the file, the header, an unreadable `--mcp-config` file, the claude launcher, a malformed prefix, region or
model id) is refused in a plain sentence naming it. **The administrator profile** is refused whatever the credentials file holds
(a config naming it, any name containing `admin` in any case), and the refusal does not repeat the name: a cheap test, since a
wrong profile would put an AWS administrator key behind every pane on the lane. **The launch line**: the seven variables are
compared with the brief byte for byte, each is settable in config, run by a shell the line hands the process all seven and the
test's own shell keeps none, `--mcp-config` is the api lane's own (once, only with the file), and no credential value and no
`$(cat)` is on it. **End to end** (the fake claude logs its environment; the AWS key's presence only): `sala lane bedrock`
recorded and relaunched, `proc_lane` reads bedrock, the pane's shell never held the variables, no settings file was written, the
other pane is untouched, the dummy values are in none of the output, scrollback, logs or argv; a recycle and a spawn keep the
lane, a switch back to subscription-1 clears the variables, and with the header gone the switch and the spawn are refused before anything
is recorded. **The status** is derived (active while `lane_check` passes, a config override winning) and shows in `--list`,
`--json` and the table. Existing suites changed with it: `lanes.sh`, `rescue.sh` and `lanefields.sh` asserted "not set up" (they
now assert the missing profile), and `lanefields.sh` the region (now the suite's fixture region). The fake claude gained `FAKE_BEDROCK_LOG`.
Not checked: the model ids against Bedrock itself (the Sonnet and Haiku 5.5 global ids are by pattern, see `config.example`), a real
AWS credential chain, the sala-web web page of a bedrock pane (its own `proc_lane` mirror reads such a pane as subscription-1).

**The 1-hour prompt cache (Thu Oct 29th 2026): +5, 89 in all.** Claude Code writes the 5-minute
prompt cache on Bedrock unless `ENABLE_PROMPT_CACHING_1H_BEDROCK=1` is set, so a long-lived pane that wakes after five idle minutes
rewrites its whole context. `lane_env_prefix bedrock` now ends with the switch, for a pane's launch line only: `lane_job_env` (`lane env`,
`lane exec`, `job_env_args`) asks for `lane_env_prefix <lane> job` and does not get it, since a one-shot `claude -p` never reuses a
cache entry and the 1-hour write costs more. Guarded, with the fake claude's new `FAKE_CACHE_LOG`: the pane's line (and
`lane_env_names`, the dry run) carries it; a spawn, a lane move and a recycle's `resume_cmd` start claude with it; the `job` form, `lane env`,
`lane exec` and `job_env_args` do not, and neither do subscription-1, subscription-2, api, aws-platform or a pane moved back to subscription-1. A loss here costs money,
not a session, and is silent (nothing fails), which is why the checks stay.

**The same switch for the API-billed lanes (Thu Oct 29th 2026: the aws-platform lane ran every call
on the 5-minute cache).** Claude Code 2.1.312 decides the cache lifetime in one function: the 1 hour on its own only for
a Claude subscription, else 5 minutes unless `ENABLE_PROMPT_CACHING_1H` is set (any provider) or, for the bedrock provider only,
`ENABLE_PROMPT_CACHING_1H_BEDROCK`. aws-platform's provider is `anthropicAws` (`CLAUDE_CODE_USE_ANTHROPIC_AWS`), so the _BEDROCK
variant would do nothing there: `lane_env_prefix` now ends the aws-platform and api lines with `ENABLE_PROMPT_CACHING_1H=1`, again for
a pane's line only (the `job` form leaves it off). the two subscription lanes get the 1 hour themselves; sdk's pane runs no
`claude` line. The fake claude's `FAKE_CACHE_LOG` line is now `<uuid> cache1h=<plain> cache1h_bedrock=<bedrock>`.
`aws-platform-lane.sh` +7 (names, prefix and its config overrides carry the switch; run by a shell the process gets it once and not the
_BEDROCK one; the `job` form, `lane env`, `lane exec` and `job_env_args` do not; the pane's claude has it after a lane move, a recycle
and a spawn, and not after the move back to subscription-1), `lanes.sh` +9 (the same for api: names, prefix, a shell, the `job` form, subscription-1 / subscription-2 / sdk
without; an api pane's claude has it after the move, a recycle and the sweep, a subscription-2 pane not), `bedrocklane.sh` and `lanefields.sh` only
re-aimed (the bedrock pane has the _BEDROCK switch and not the plain one; sdk and api name the same variables bar the api pane's switch).
Not checked: that the CLI really writes the 1-hour entry (that is the CLI's own code, read from its strings), or the bill.
