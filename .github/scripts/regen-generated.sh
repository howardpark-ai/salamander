#!/usr/bin/env bash
# regen-generated.sh: write every generated file from what makes it (CONTRIBUTING.md, *Generated files*). The one command a
# pull request runs after it adds or edits a part file, and the one the single-writer check (single-writer.sh) runs on the pull request's tree:
#   docs/subcommands.md   from docs/subcommands/*.md          (.github/scripts/combine_parts.py)
#   web/README.md         from web/readme/*.md                (.github/scripts/combine_parts.py)
#   tests/help-snapshot.txt and tests/help-snapshots/*.txt    from sala's own help (tests/help-snapshot.sh --update)
# Usage: bash .github/scripts/regen-generated.sh      from anywhere; it works on the checkout it sits in.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/../.." && pwd)
cd "$ROOT"
python3 -I .github/scripts/combine_parts.py
bash tests/help-snapshot.sh --update >/dev/null
echo "regen-generated: done"
