#!/usr/bin/env bash
# Run the end-to-end UI smoke suite.
#
# These tests launch the LinuxCNC plasma sim and the MonoKrom VCP, so they need
# a LinuxCNC install and a display. Xvfb is used when available; otherwise run
# them on a real desktop session.
set -euo pipefail

cd "$(dirname "$0")/.."

if command -v xvfb-run >/dev/null 2>&1; then
    exec xvfb-run -a python3 -m pytest -m e2e --run-e2e "$@"
else
    exec python3 -m pytest -m e2e --run-e2e "$@"
fi
