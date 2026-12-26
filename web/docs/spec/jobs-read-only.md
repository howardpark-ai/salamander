### Jobs the page only reads

Status: moved from the README as it was; not re-checked against the code.
Tests: `test_jobs_sources.py`, `test_jobs_sources_ui.py`, `test_jobs_second_user.py`

The Jobs page also lists jobs that no `sala job` command holds: Windows scheduled tasks, and the units and crontab of a second user on the other machine. Both are off until their setting is made (the environment, else `~/.config/salamander/config`, on the machine that serves the page), and the page stores no list of its own.

| Setting | Value | What is listed |
|---|---|---|
| `SALA_JOBS_WINDOWS_HOSTS` | ssh aliases, separated by spaces | the scheduled tasks outside `\Microsoft\` whose name `job-boards.tsv` holds, read with `ssh <host> powershell` (the command only reads). The name in the table is the task's name, spaces and capitals included |
| `SALA_JOBS_STATUS_FILE` | an absolute path on the `SALA_JOBS_PEER` machine | the jobs in that file |
| `SALA_JOBS_STATUS_USER` | the user who writes that file | nothing more; that user's timers get a switch and *Run now* (below) |

**The status file** is what a second user of the other machine leaves to be read, since the login user cannot ask for that user's units. The second user writes it from a checkout of their own, on a timer:

```
cd <checkout>/web/src && SALA_TZ=<the page's zone> python3 -m sala_web.jobs --status <path>
```

The command replaces the file in one step and leaves it mode 0640: the writer, the file's group and no one else. Make its folder one that the writer owns, whose group the login user is in, with the set-group-ID bit (mode 2750), so the file takes that group and only the writer can change what is in the folder. What looks like a secret is starred first: a `NAME=value` whose name says token, secret, password, API key or credential, an `Authorization`, `Bearer` or key header, the value of a `--token`, `--password`, `--secret` or `--key` flag, and the user and password inside an address. Other forms (`-u user:password`, a bare value as an argument) are not recognized, so keep secrets out of commands. It holds `{"format": 1, "written": <epoch>, "machine", "user", "jobs": [...]}`, the jobs in the shape `python3 -m sala_web.jobs` prints (the writer's user units and crontab; a job needs `name` and `state`, `on` or `off`). The page takes nothing in the file as it stands: a value of the wrong type or size is left out, a job whose name cannot be shown is dropped, and a file over 4 MB, or one that is not a plain file, cannot be read. A file written more than 15 minutes ago is shown as not current, so write it every 5 minutes or so.

**What the rows say.** They are *View only* (a second user's timers get a switch and a *Run now* button only as *Jobs of a second user* sets up): no switch, no run button, no run list, the same Status, Job, Schedule, Machine, Latest result and board. A second user's job is named `machine (user)` and is a row of its own even when the login user has a job of that name. A task name that two machines hold is one row, as a job of two machines is: it lists both, and a failed result on either shows. A disabled task has no next run. A running task's record keeps nothing of the run before, so it reads *running now*; a task whose last run was ended from outside (`0x00041306`) reads *stopped*, not *failed*.

**Jobs of a second user.** The page can switch and run that user's timers through one command, `sala-job-door` (`web/src/sala_web/job_door.py`). It takes exactly `on|off|run NAME --by WHO` and refuses everything else: no shell, no other verb, no path, no setting from the caller's environment, and it does not run as root. It runs `sala job` from that user's `~/salamander`, so NAME must be in that user's own job list and the line of who and when goes to that user's `job-switch.log`, with `caller`, the account that asked, beside the WHO it claims. Each switch or run writes two lines, `"result": "started"` before the job is touched and `"done"` or `"failed"` after, so one cut off by a signal still leaves the first. The door sets its own umask and refuses to act under a file-size limit, so neither stops the log being written. A switch shows on the page at once, before the status file is next written. That user's run lists are not read.

**Install**, on the peer machine, once, by an administrator: a root-owned copy of the command, taken from the merged commit, and the socket that reaches it. Then on the machine that serves the page set `SALA_JOBS_STATUS_USER=<second-user>` and restart sala-web.

```
d=$(mktemp -d)
git -C <checkout> show <merged-commit>:web/src/sala_web/job_door.py > "$d/door"
for u in sala-job-door.socket sala-job-door@.service; do
  git -C <checkout> show "<merged-commit>:web/contrib/$u" | sed 's/@LOGIN_USER@/<login-user>/; s/@SECOND_USER@/<second-user>/' > "$d/$u"
done
sudo install -D -o root -g root -m 0755 "$d/door" /usr/local/libexec/sala-job-door
sudo install -o root -g root -m 0644 "$d/sala-job-door.socket" "$d/sala-job-door@.service" /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now sala-job-door.socket
rm "$d/door" "$d/sala-job-door.socket" "$d/sala-job-door@.service" && rmdir "$d"
```

Then, as `<login-user>`, ask for a job that does not exist. The answer is JSON with `"rc": 1` and words saying there is no such job, and nothing is changed:

```
python3 -I ~/salamander/web/src/sala_web/job_door.py send run no-such-job --by check
```

`<login-user>` is the account the page reaches the machine as; only it can open the socket, and both its `~/salamander` checkout and the installed copy need to hold the socket code. The second user needs a `~/salamander` checkout or link and lingering (`loginctl enable-linger`). The door runs the code of that checkout, so update it to the release that holds this door: an older one writes no `caller` and only one line, after the switch. A refused request is told to the journal of `sala-job-door@`, not to the caller.

**The sudo rule** is the older way in, which the page still takes where `/run/sala-job-door.sock` is not there: `<login-user> ALL=(<second-user>) NOPASSWD: /usr/local/libexec/sala-job-door` in `/etc/sudoers.d/sala-job-door`. With the socket answering, remove that file.

**What the socket or the rule trusts.** Only the door and the two units are root-owned copies. What it loads at run time is the second user's own: the code in their `~/salamander` (`web/src`, `bin/`, `lib/`), their `~/.config/salamander/config`, their user units and the scripts those run, and Python's user packages in `~/.local`. This setup assumes that `<login-user>` may already act as `<second-user>`, as an account with full sudo can; either one then gives it nothing new. If it is meant to be the limit, `<login-user>` must have no sudo but the rule (none at all with the socket), and it must be able to write none of those files and no folder or link on the way to one.

A changed `job_door.py` or unit is installed again the same way, followed by `sudo systemctl restart sala-job-door.socket`.

**When a source does not answer.** The page never waits for one: it reads each behind the page and keeps the answer 60 seconds. A machine that cannot be read, or a file that is old, keeps its last rows, the result column reads *not reached* (a failure stays *failed*, with *not reached* under it on a phone) and a note names the machine. One that has never answered has no rows, only the note. The other machine's own rows, read over ssh, are kept the same way.
