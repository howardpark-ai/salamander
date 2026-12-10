### The release engine's last five behaviors, and the after-release command (Thu Dec 10th 2026)

`release.sh` runs stackshot's release engine. The engine now has the retry after failed queue checks, the mend of a conflict in generated files, a command it runs after a deploy, `--merged`, a grace for a head with no checks and a quiet report for a release that changed nothing. `release.toml` turns them on, and `.github/scripts/after-release.sh` is the after-deploy command: the live guard and the generated-files pull request.

**What moved**

1. `tests/release.sh`: the checks that recorded these as missing now check the behavior, against the real engine at the commit in `tests/release-engine.ref`: queued again once and only once, not queued again when the reason or the head says no, a generated-file conflict mended and a hand-written one refused, the after-deploy unit started with the PR, the commit and what changed, nothing run when the deploy changed nothing, `--merged` for a merged and for an open PR, a head with no workflow, and the wrapper's own two commands.
2. `tests/afterrelease.sh`, new: the after-release script against a fake `gh`, `curl`, `git` and board client. The live guard's cases are the ones `tests/release-legacy.sh` holds for the old script's copy, plus a deploy that carried two merges, a pull request GitHub cannot be asked about, and the command by hand.
3. `tests/release-legacy.sh` keeps the old script's own checks.

**Not covered.** No release ran against GitHub, and the detached unit the engine starts for the after-deploy command is a fake `systemd-run`: the suite checks what it is given, not that systemd runs it.
