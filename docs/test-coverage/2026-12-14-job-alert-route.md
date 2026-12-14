### A failed job's alert has a route, and a refused post is not silent (Mon Dec 14th 2026)

Before: a failed job posted its X-Project= label as it was. A board that knows only project pages answered 409 for a label such as `infra/stackshot`; the hook failed soft with one journal line, the marker stayed, and nobody was told. Now the label is checked against the project record before the post, a label that is no usable page goes to `SALA_JOB_ALERT_FALLBACK`, a refused post leaves an `unsent` marker that sala watch posts again each hour, the sessions get one notice, and `sala job check-alerts` lists the jobs with no route without posting.

**What moved**

1. `lib/jobalert.py`: `route`, `page_state`, `sent_project`, the `unsent` marker, `tell_sessions`, `cmd_check_alerts`; `lib/job.sh` (verb and export), `lib/watch.sh` (the sweep also looks for `unsent`), `config.example`, `docs/units.md`.

**Tests** (`tests/jobalert.sh`)

- A refused post leaves `unsent` with the refusal; one notice only; the next attempt names the refusal; the sweep waits an hour, then posts and leaves an ordinary marker; a success while unsent removes it and posts no job-ok.
- A page with an agent is posted as itself; a label that is no page, a page with no agent, a finished page and a note go to the fallback; no fallback or no readable record posts the label as before; a mapped label is posted as the page key.
- `check-alerts`: exit 1 with `NO ROUTE` lines and the count; exit 0 with a fallback and a map; an unusable fallback is no route; no record exits 2; an unknown flag exits 2.
