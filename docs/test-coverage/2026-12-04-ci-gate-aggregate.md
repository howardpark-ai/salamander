### The `gate` job is the one required check, and its decision is tested: `tests/ci.sh`

The cause: the branch rule named `changes`, `suites` and `web` one by one, so a job added to or renamed in `tests.yml` needed an edit of the rule, and `gate` (which the sala merge queue reads) looked only at three of the five jobs and let any skip pass, including a skip caused by an upstream failure.

Changed:
  - `.github/scripts/gate.sh` decides from the result of each job (`changes`, `suites-shard`, `suites`, `web-shard`, `web`) and the `sala` and `web` outputs of `changes`: `changes` must be `success`; a job whose `if:` holds must be `success`; a job whose `if:` does not hold must be `skipped`; an unset, empty or unknown result fails.
  - `tests/ci.sh` gains a `gate.sh` section: 24 cases over result mixes, run through the script with only the environment variables it reads.

What the cases prove, each as strict as the workflow's own conditions: all success; suites skipped with `sala=false`; web skipped with `web=false`; a docs-only run (everything but `changes` skipped, both outputs false) passes. Fail: suites skipped, or only the `suites` gate skipped, with `sala=true`; web skipped with `web=true`; a failure in each of the four downstream jobs and in `changes`; a cancel in `suites`, in `web-shard` and in `changes`; `changes` failed with suites and web skipped (outputs empty or false); `changes` skipped; a job that ran though its condition was false; a job missing from the inputs (`suites`, `web`, `changes`); an unknown result; no input at all.

Not covered, and why: the GitHub run of the job itself (the checkout, the `needs` list and the env mapping in `tests.yml`) is proved by CI on the pull request; `needs` listing every job of the workflow is kept by hand, and a job added to the workflow without a line in `gate.sh` is not caught by a test.

Fri Dec 4th 2026
