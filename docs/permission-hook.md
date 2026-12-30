# The permission hook: approve first, leave a person's prompts alone

Auto-approve comes first; asking a person is the fallback. A pane that stops on a permission dialog waits for
a person, so sala answers the routine ones itself, at once, and keeps its alert for the ones that are a person's.

## What it does

`salamander hook permission-request` is a Claude Code `PermissionRequest` hook (lib/hook.sh; the logic is lib/permissions.py, stdlib
python, one start per prompt). The CLI runs it the moment a dialog is about to show, with the tool and its input on stdin.

- **Approve:** it prints `{"hookSpecificOutput":{"hookEventName":"PermissionRequest","decision":{"behavior":"allow"}}}` and exits 0. The
  dialog never shows.
- **Leave:** it prints nothing and exits 0. The CLI shows its normal dialog. A PermissionRequest hook can only allow or deny, never defer
  (docs/stuck-question-recovery.md), and a deny would answer for the person, so silence is the only "not mine".
- **Deny, in one case:** a subagent's delete (below). Nobody answers a subagent's dialog, so it gets the reason
  and takes another way.
- **A left prompt is picked up by the existing instant alert D.** About 6 s after the dialog shows, the Notification hook
  (`salamander hook notify`, lib/stuck.sh `sq_instant`) posts it to Slack once, and the stuck watch's 90 s post stays the fallback. Nothing in
  this hook posts anything. A prompt it leaves is exactly a prompt that would have waited before.
- **Never an error to the turn:** exit 0 on every path, nothing on stdout but the allow or deny line, an error is a leave.
- **Off switch:** `SALA_PERMISSION_APPROVE=off` (also `0`, `no`, `false`) leaves every prompt. Removing the hook from settings.json has the
  same effect.
- **Log:** one line per decision in `~/.claude/salamander-permission.log` (`$SALA_LOG_DIR`): time, `allowed`, `left` or `denied`, tool, reason, the
  session's first 8 characters, the agent (the payload's `agent_type`, else `SALA_SESSION_ID`), and the first 80 characters of the input
  with anything that looks like a secret masked (the same scrub as the stuck watch's posts). Cut to its last 2000 lines past 512 KB.

## What is never approved

The table is at the top of `lib/permissions.py`, one regex and one comment per rule, so a rule is changed in one place. Paths are
resolved before matching (`~`, `$HOME`, `/./`, `x/../`, a path relative to the payload's cwd, and the real path behind a symlink), and a
command is also matched with its quotes and backslashes taken out.

| # | case | what it matches | why |
|---|---|---|---|
| 1 | a question to a person | tool `AskUserQuestion`, `ExitPlanMode`, `EnterPlanMode`; a tool name with `ask_user`, `elicit`, `request_input`, `request_approval`, `human_input`; an MCP `confirm` | The answer is the user's. Approving the call would answer it for them. |
| 2 | the permission and instruction surface | `.claude/settings*.json`, `settings.json`, `settings.local.json`, `~/.claude.json`, `CLAUDE.md`, `.mcp.json`, `managed-settings`, `/etc/claude-code`, a `hooks/` directory; for Edit, Write, MultiEdit and NotebookEdit also a hook script that the settings wire | What decides what a session may do and what it is told. A session that could change these through an auto-approved call could grant itself anything. |
| 3 | credentials | `~/.ssh`, `.aws`, `.gnupg`, `.env` files, token files of the owner's tools, `id_rsa` and its kin, `.pem` / `.p12` / `.key` (a `.key(` right before an opening parenthesis is a call in code, not a file), file names with token / secret / credential / password and a data extension, dotfiles with token / secret / credential, `.netrc`, `.npmrc`, `~/.config/gh`, `.kube/config`, `/etc/shadow` | A call that reads or writes them is for a person to see. |
| 4 | plan mode | `permission_mode` = `plan` | A person reads a plan before anything runs. |
| 5 | input it cannot read | stdin that is empty, not JSON, not an object, or has no string `tool_name` | Without the tool there is nothing to judge: a leave. |
| 6 | the switch | `SALA_PERMISSION_APPROVE=off` | The owner or an operator turning it off. |
| 7 | a command that holds a delete (Bash, PowerShell, Monitor) | see *Deletes* | A delete cannot be taken back, and the CLI's own "Dangerous rm operation" dialog is one of the prompts this hook would answer. |

**What is scanned, per tool:** a file tool (Read, Edit, Write, MultiEdit, NotebookEdit, Glob, Grep, LS) its path fields only, because the
content of an Edit is the work and not the target (an Edit that writes the word CLAUDE.md into a notes file is approved); a shell tool
(Bash) the command text; an Agent, WebFetch, WebSearch, Skill or similar tool nothing, its input is a prompt or a query; any other tool, an
MCP server's included, every string in its input.

## Deletes

This hook approves no delete, however plain it looks: the session's own guard decides. A command that holds one is left to the dialog in a
main session. In a subagent it is denied, and the reason says that the hook approves no delete, and to leave it to the session's own guard or
to remove fixed paths another allowed way. The check runs before every other rule, so nothing approves past it.

**What counts as a delete** is read by word, and too wide on purpose: `rm`, `rmdir`, `unlink`, `shred`, `Remove-Item`, `find -delete`,
`git rm`, and the words `git` and `clean`, or `rsync` and `--delete…`, anywhere in one command; for the PowerShell tool, or beside `pwsh`,
`powershell` or `cmd`, also `ri`, `rd`, `del` and `erase`. It is looked for in the text and in copies with the quotes, backslashes and
expansions taken out, so `r''m` and `r${x}m` are found, and so is a mere mention (a search, a commit message).

**A command with no delete word** counts as a delete only when the question is Claude Code's own about a dangerous delete; on any other
question the hook answers as if this section did not exist. The hook knows that question by `decision_reason_code` = `wide_removal`, or a
`decision_reason` that speaks of a dangerous rm or removal. Those are the names Claude Code (2.1.358) uses when it tells an SDK host why it
asks. The documented input of a `PermissionRequest` hook has neither field, so today the hook cannot tell which question is asked and this half
does not act. A delete never depends on it: a command that holds one is refused whatever the question is, or when none is named.

**What is still not caught:**

- **The known gap: an unreadable command that hides a delete.** `$a$b -rf x`, or `… | base64 -d | bash`, has no delete word, and the hook is not
  told that Claude Code asks about a delete, so it is approved like any other command. A check before the call is the place for it, not this hook.
- A delete inside something the command runs: a script, a make or package target, a git hook, a shell function or alias.
- A delete in another language or tool that uses none of the words above: `shutil.rmtree`, `os.remove`, `docker … prune`,
  `git worktree remove`, `git branch -D`, an API call.
- A loss that is no delete: `>` over a file, `mv`, `truncate`, `dd`, `git reset --hard`, `git checkout`.
- A command given to an MCP server's tool.

## What it does not do

- It is a net for the prompts that mean something to a person, not a sandbox. A command text is matched as text: a path built by a
  variable, a glob, a computed string, or a script that is not named in the command is not seen. Everything not in the table is approved,
  `sudo`, a force-push and a command with `dangerouslyDisableSandbox` included. Those are the tools' own permission rules'
  business (settings.json), and an operator's call whether the table should grow.
- The over-matches are on purpose: a command that mentions CLAUDE.md, a jq `.token`, a `process.env` or a file called `tokenizer_config.json`
  is left to the dialog. The cost is an alert for a harmless prompt; the other side of the error is worse.
- A hook script that the settings wire is protected from Edit and Write only under the path the settings spell. An edit of the file
  behind a symlink (`~/.local/bin/salamander` is one, into the repo) by its real path is not matched; sala's own hook code is therefore
  reviewed in a PR, not guarded here.

## Install

The hook has to be in the settings of the pane's CLI, next to the others (the machine's provisioning registers them, not
`install.sh`):

```json
"PermissionRequest": [{"matcher": "*", "hooks": [{"type": "command", "command": "~/.local/bin/salamander hook permission-request"}]}]
```

Tests: `bash tests/permissions.sh` (docs/test-coverage.md).
