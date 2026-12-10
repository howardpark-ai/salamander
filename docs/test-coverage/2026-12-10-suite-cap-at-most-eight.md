### One `suites-shard` job runs at most 8 suites at once (Thu Dec 10th 2026)

CI change only. The `suites-shard` step of `.github/workflows/tests.yml` passed `tests/run.sh -j` two per CPU. On a host with 21 CPUs that runs several runners, each job started up to 42 suites; six jobs started together took the one-minute load from 3 to 280, and the jobs ran far past their usual time. It now passes two per CPU, at most 8. A 4-CPU hosted runner gets 8 as before.

**Estimate.** From `tests/timings.json`, dealt to two shards, longest first over 8 slots: each shard ends at about 790 s (13 min), under the job's `timeout-minutes: 90`. On an idle 21-CPU host with one job this is slower than `-j 42` (about 497 s and 416 s).

**Checked.** `tests/ci.sh` runs the workflow's own `-j` line with a stand-in `nproc`: 2 CPUs give 4, 4 give 8, 21 give 8.
