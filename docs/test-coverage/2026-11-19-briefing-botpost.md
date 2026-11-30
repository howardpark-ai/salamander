### `tests/briefing/botpost.sh` new, 60 (Thu Nov 19th 2026; no webhook since Fri Nov 20th); `tests/suites.map`, `tests/briefing/reply.sh` and the other briefing suites that listened for a webhook changed

Every briefing post is a Slack app's direct message (`contrib/briefing/lib.sh`, `_bot_post` and `post_slack`; `contrib/briefing/README.md`, *Slack
channels*): the channel's app (`BRIEFING_BOT_APP_<NAME>`, its DM `BRIEFING_BOT_CHANNEL_<NAME>`) posts with its bot token through `chat.postMessage`; a failure a
second try could change is retried once; then the sala-admin app's DM gets the post under a first line naming what failed; a post naming no channel goes to
the sala-admin app. There is no webhook. Kept because a wrong answer here is a post lost (a briefing or a thread reply that reaches no one because a token file
is gone or Slack said no), a post sent twice or into the wrong DM or thread, a failure that looks like a success (or the reverse), or a bot token in a place
others read (a process's arguments or environment, an output, a log) or sent anywhere but the API.
One listener on 127.0.0.1 plays the Slack API and records each request's path, Authorization header and body; its answer is set per case or per call (a
sequence), and a request to any path outside the API marks the run red at the end (where a webhook would be); every token and URL is a made-up value in a
temporary folder that is locked while the test runs and removed pass or fail.
Checked: the app's post (the Bearer header, the DM, the text, the two unfurl flags, `ok` printed, one request, no log line); a post with `BRIEFING_THREAD_TS`
is a reply in that thread of the DM (`thread_ts` in the same `chat.postMessage`), an empty one is no thread, and a ts that is not `digits.digits` is refused
without a request; `BRIEFING_BOT_CHANNEL_<NAME>` as the DM, `SALA_NOTIFY_CHANNEL` naming the channel, the environment over the config line; the text formatted
for Slack in both the app's post and the sala-admin copy; a channel with no app, a name outside `[a-z0-9-]+`, or no channel at all: the sala-admin DM under
`[post for channel <name> had no app mapped]` (a bad name shown as `-`), or, with sala-admin unmapped, nothing delivered; the sala-admin mapping does not leak
onto a named channel. The order of tries, each with its request count and `bot-post.log` lines: (a) a first failure then success is two calls to the app's DM and
`ok`; (b) two failures then the sala-admin DM with `[post for app <app> could not be delivered: <reason>]` on the first line; (c) every DM failing is exit 1,
no output, no other request, one log line per attempt; (d) a missing or loose token file is a local refusal and is not retried (the loose file's token is never
sent); (e) sala-admin itself failing is one retry then exit 1, no self-loop; (f) sala-admin unmapped is the app twice then exit 1; (g) a failing thread reply
carries its `thread_ts` on both tries and the sala-admin copy carries none. The local refusals (token file missing, a folder in its place, mode 644 and 660,
empty or blank, an app name that is not a plain name, a channel setting that is not a channel; mode 400 is accepted) and the remote ones (Slack's `ok:false` with
its code logged and a text that is not a code logged as `unknown_error`, HTTP 500 with `ok:true` in the body, 429, an answer that is not JSON, `ok` that is not
`true`, a refused connection, a redirect that is not followed, so the token goes nowhere else); `BRIEFING_NO_POST` sends nothing and does not touch the token
file; `reply.sh` as the reports app's DM with its thread, and exit 1 with no output without the token; `SALA_DM_TOKEN_DIR` and `SALA_DM_API_BASE` read from the
sala config; a copy of `contrib/briefing` alone (no `lib/dm.sh`); and the token's absence from every output and log of the suite and from every process's
argument list and environment, sampled while a post is in flight (the listener holds the answer 1.5 s; the same sample shows the post was in flight).
Changed: `tests/briefing/reply.sh` runs in a temporary HOME with `SALA_CONFIG` at a file the test writes (it ran in the caller's own config, so on a machine with a
Slack app mapped there it could post for real), its listener now plays the API and it holds a no-token case; `tests/briefing/channel.sh`, `links.sh`, `guard.sh`
and `lean.sh` listen as the Slack API (a made-up sala-admin app and token) where they listened as a webhook, and `migrate.sh`, `readguard.sh` and
`tests/neutral-defaults.sh` no longer check the removed webhook-file setting or default; `tests/suites.map`'s `briefing` line lists `lib/dm.sh` (which `lib.sh` sources) and the new file.
Not covered, and why: the real Slack API (no network in the suites; the request shape is Slack's documented one and `sala dm` already posts it);
a post Slack took whose answer was lost (it comes out twice by design; nothing to assert); retrying only on a transient failure (every non-local failure is retried
once, which covers the transient ones and a Slack error code a second try cannot change, at the cost of one extra call).
