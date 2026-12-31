#!/bin/bash
# Defunct Address Unsubscribe Queue: the unread mail under the Gmail label BRIEFING_FORWARD_LABEL (a former address that still
# forwards here), classified, read only (sala-briefing-defunct.timer). No label set: no digest.
# Lives in salamander contrib/briefing/.
. "$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")" && pwd)/lib.sh"   # sets BRIEFING_DIR
BRIEFING_CHANNEL="${BRIEFING_CHANNEL:-reports}"   # this job posts as the `reports` channel key (BRIEFING_BOT_APP_REPORTS); BRIEFING_CHANNEL in the unit environment names another (README.md, Slack channels)
BRIEFING_JOB="${BRIEFING_JOB:-defunct}"   # the name a machine with no Slack key posts under (lib.sh, _job_dm)
briefing_need_connector defunct || exit 0
briefing_need_label defunct || exit 0
PROMPT="$(briefing_prompt "$BRIEFING_DIR/defunct.prompt.md")

Current local time: $(now_local)."
run_claude_retry defunct "$PROMPT"
deliver defunct "Defunct Address Queue"
