#!/usr/bin/env bash
# tests/releaseapp.sh — contrib/release-app: registering the release App, the gate on where it is installed, and the switched-off install.
set -eu
ROOT=$(cd "$(dirname "$0")/.." && pwd)
export PYTHONDONTWRITEBYTECODE=1
exec python3 -m unittest discover -s "$ROOT/contrib/release-app"
