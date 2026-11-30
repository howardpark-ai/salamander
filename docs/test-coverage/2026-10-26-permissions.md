### `tests/permissions.sh`: new, 72 (Mon Oct 26th 2026)

Auto-approve comes first; asking a person is the fallback. The PermissionRequest hook (`salamander hook permission-request`,
`lib/permissions.py`, `docs/permission-hook.md`) approves a permission prompt at once and leaves the dialog alone for the cases in its
table. A wrong answer here is either a prompt that should have been the owner's approved without them (a settings file, CLAUDE.md, the
a hook, a credential, a question) or a harmless prompt left to wait for them. The suite feeds payloads in the CLI's shape to the
real verb and checks stdout and the exit status each time, in an isolated HOME; no tmux, no claude.
Kept: approved with exactly the one allow line, parsed as JSON: Bash `ls`, Read, Edit of an ordinary repo file, a relative path under the
cwd, WebFetch, an MCP tool, acceptEdits mode; not approved by mistake the other way: an Edit whose content names CLAUDE.md (only the target
counts), an Agent prompt that names a settings file, the words "tokenizer" and "hook" in a command, a Grep for "token", a Python call `_steps.key(1)` (a `.key(` is code, not a key file), `x.key.bak`, a `.aws` inside a
hostname. Left (empty stdout, exit 0, the log line naming the reason): AskUserQuestion, ExitPlanMode, a tool named like one that asks,
Edit and Write of `~/.claude/settings.json` (absolute and `~`), a repo's `.claude/settings.local.json`, `~/.claude.json`, CLAUDE.md,
`.mcp.json`, a hooks directory, `sed -i` on settings, `>> CLAUDE.md`, managed settings, `cd ~/.claude && cat
settings.json`, `..` traversal into settings (an absolute path, a path relative to the payload's cwd, and a command), `$HOME` and quotes
inside a path, an MCP input naming settings, a symlink to settings (realpath), an Edit of a hook script that the settings wire (and an Edit
of one that is not wired, and a Read of the wired one, are approved), `cat ~/.ssh/id_ed25519`, `.aws`, `.gnupg`, an API token file, `.env`,
`.env.local`, a token json, a `.pem`, a `.key` (read and in a command, also before a closing paren or a space and paren, `.pem` before a paren, `.p12`), a stackshot token file, an MCP input naming `~/.ssh`; plan mode; garbage, a JSON
list and empty stdin; a payload with no (or a non-string) tool_name; `SALA_PERMISSION_APPROVE=off|0|no|false|OFF`. The switch unset or `on`
approves again. The log: one line per decision (the count equals the runs, empty and garbage input included), time, allowed or left, tool,
reason, the session's first 8 characters, agent (payload `agent_type`, else `SALA_SESSION_ID`), the input cut to 80 characters; a bearer
value and a `token=` value never reach it; a newline in the input stays on one line; past 512 KB it is cut to its last 2000 lines with
the new line kept. A terminal run says what the verb reads and exits 2, as the other hook verbs do.
Not checked: Claude Code actually honouring the allow line (docs/stuck-question-recovery.md, finding 1, shows the payload; the answer
shape is the documented one) and the hook wired into a real settings.json (a provisioning step, not this repo's). The table is a
net for the prompts that mean something to a person, not a sandbox: a path built by a shell trick (a variable, a glob, a computed
string) is not seen, and the suite does not claim otherwise.
