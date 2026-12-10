### The `suites-shard` jobs on one machine take turns, and that is tested: `tests/ci.sh`, 2026-12-10

The cause: the `-j` cap limits the suites of one job, but nothing limited the jobs on one machine. Five shard jobs ran together on a 21-CPU host with several runners, its load near 65, and all five failed on time limits (one suite hit the 1200 s per-suite timeout, others failed timing checks). With two jobs, load near 32, they passed.

Changed:
  - `.github/scripts/suite-slot.sh` runs a command while holding one of the machine's slots: one per 10 CPUs, at least one, each a `flock` on a file under `HOME`. With no free slot it waits, and after 45 minutes runs anyway. `tests.yml` runs `tests/run.sh` through it.
  - `tests/ci.sh` gains a `suite-slot.sh` section with a stand-in `nproc` and a slot folder in its own temporary `HOME`, never the machine's.

What the checks prove: for 4, 6, 19, 20, 21 and 40 CPUs, two more jobs than slots start and exactly 1, 1, 1, 2, 2 and 4 run, the rest say they wait, run later and say how long they waited; 8 jobs for 2 slots all run and never more than 2 at once; the command's exit status is the script's; past the wait limit a job runs while the slot is still held, and says so; a holder killed with SIGKILL frees its slot while the command it started still runs; a process the command leaves in the background does not keep the slot; both lines of `tests.yml` that run the suites go through the script.
