### Every runner caps the suites at two per CPU (Thu Dec 10th 2026)

CI change only, no change to the product or to a suite. In `.github/workflows/tests.yml`, the `suites-shard` step passed `-j $(( $(nproc) * 2 ))` to `tests/run.sh` on a hosted runner only; a self-hosted runner got no `-j`, so `run.sh` started every suite of the shard at once (66 per shard). It now passes the same `-j` on every runner, one expression, `nproc` being the CPU count the job sees. A hosted runner behaves as before.

**Why.** Three merge-queue runs in one day failed five or six timing suites each (`limitwatch`, `flags`, `pause`, `sleepasked`, `backlane`, `rename`, and once `modelinplace`). In all three, both shards ran on one shared self-hosted host, so 132 suites ran at once on a host of about 6 CPUs. Each shard's suites took 3.2 to 3.7 times their recorded medians in `tests/timings.json` (the median of the suites of 60 s or more; shard wall time 906 to 1088 s). In the other runs the same median was 0.5 to 1.7 and the shard wall time 331 to 675 s. The failing suites are the ones that wait on clocks, so they fail when the host is starved, not for a fault of their own.

**What moved**

1. `.github/workflows/tests.yml`: the step's `j=(...)` line no longer tests `RUNNER_ENVIRONMENT`; it prints `at most N suites at once` on every runner. The job's header comment and the shard comment say so.
2. `CONTRIBUTING.md`, *CI*: a runner, hosted or self-hosted, runs two suites per CPU at once.
3. Not changed: runner routing (`QUEUE_RUNNER`), the number of shards, any suite.

**Estimate.** Dealing `tests/*.sh` to two shards (`.github/scripts/deal.py`) gives 66 suites and about 6274 s of recorded suite time per shard, the longest suite 497 s. On a 21-CPU host the cap is `-j 42`. A list schedule of the recorded times, longest first, over 42 slots ends at 497 s, the same as with no cap: only the 24 shortest suites wait for a slot, and they are short. The recorded time divided by 21 CPUs is 299 s, under the longest suite, so the host is not the limit at 42 either. Expected cost of the cap on a big host: none to a few percent of the shard's wall time. On a 6-CPU shared host (`-j 12` per shard) the shard is bounded by its CPUs, so it takes longer than the recorded wall but is no longer starved.

**Checked**

`tests/run.sh -j 4` over two fast suites ran them and exited 0; `tests/suitemap.sh --check` and `tests/deal.sh` passed.

**Not covered.** The workflow itself runs only in CI. Whether a shared self-hosted host with two shards at `-j nproc * 2` each (24 suites on 6 CPUs) is still too loaded is for the first merge-queue run on such a host to show.
