#!/usr/bin/env bash
# No job of a VM builder's pull request (head branch under vm/), nor of a merge-queue entry holding one, runs on a self-hosted runner
# (docs/ci.md, "A VM builder's branches"). The checks are tests/vm_runner_scenario.py, which reads every workflow; it needs PyYAML.
# It makes its own temporary folders and removes them, and signals no process.
set -u
ROOT=$(cd "$(dirname "$0")/.." && pwd)
exec uv run --no-project --with pyyaml==6.0.2 python "$ROOT/tests/vm_runner_scenario.py"
