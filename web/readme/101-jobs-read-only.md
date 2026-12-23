### Jobs the page only reads

The Jobs page also lists jobs that no `sala job` command holds: Windows scheduled tasks, and the units and crontab of a second user on the other machine. Both are off until their setting is made (the environment, else `~/.config/salamander/config`, on the machine that serves the page), and the page stores no list of its own.

| Setting | Value | What is listed |
|---|---|---|
| `SALA_JOBS_WINDOWS_HOSTS` | ssh aliases, separated by spaces | the scheduled tasks outside `\Microsoft\` whose name `job-boards.tsv` holds, read with `ssh <host> powershell` (the command only reads). The name in the table is the task's name, spaces and capitals included |
| `SALA_JOBS_STATUS_FILE` | an absolute path on the `SALA_JOBS_PEER` machine | the jobs in that file |

**The status file** is what a second user of the other machine leaves to be read, since the login user cannot ask for that user's units. The second user writes it from a checkout of their own, on a timer:

```
cd <checkout>/web/src && SALA_TZ=<the page's zone> python3 -m sala_web.jobs --status <path>
```

The command replaces the file in one step and leaves it mode 0640: the writer, the file's group and no one else. Make its folder one that the writer owns, whose group the login user is in, with the set-group-ID bit (mode 2750), so the file takes that group and only the writer can change what is in the folder. What looks like a secret is starred first: a `NAME=value` whose name says token, secret, password, API key or credential, an `Authorization`, `Bearer` or key header, the value of a `--token`, `--password`, `--secret` or `--key` flag, and the user and password inside an address. Other forms (`-u user:password`, a bare value as an argument) are not recognized, so keep secrets out of commands. It holds `{"format": 1, "written": <epoch>, "machine", "user", "jobs": [...]}`, the jobs in the shape `python3 -m sala_web.jobs` prints (the writer's user units and crontab; a job needs `name` and `state`, `on` or `off`). The page takes nothing in the file as it stands: a value of the wrong type or size is left out, a job whose name cannot be shown is dropped, and a file over 4 MB, or one that is not a plain file, cannot be read. A file written more than 15 minutes ago is shown as not current, so write it every 5 minutes or so.

**What the rows say.** They are *View only*: no switch, no run button (the page reads the status file and has no way to act as that user), no run list, the same Status, Job, Schedule, Machine, Latest result and board. A second user's job is named `machine (user)` and is a row of its own even when the login user has a job of that name. A task name that two machines hold is one row, as a job of two machines is: it lists both, and a failed result on either shows. A disabled task has no next run. A running task's record keeps nothing of the run before, so it reads *running now*; a task whose last run was ended from outside (`0x00041306`) reads *stopped*, not *failed*.

**When a source does not answer.** The page never waits for one: it reads each behind the page and keeps the answer 60 seconds. A machine that cannot be read, or a file that is old, keeps its last rows, the result column reads *not reached* (a failure stays *failed*, with *not reached* under it on a phone) and a note names the machine. One that has never answered has no rows, only the note. The other machine's own rows, read over ssh, are kept the same way.
