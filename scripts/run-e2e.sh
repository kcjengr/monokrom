#!/usr/bin/env bash
# Run the end-to-end UI smoke suite.
#
# These tests launch the LinuxCNC plasma sim and the MonoKrom VCP, so they need
# a LinuxCNC install and a display. If no display is set, Xvfb is started for
# the duration of the run.
#
# Without arguments each test file runs in its own pytest process with a
# timeout. A long-lived VCP session can intermittently deadlock on the HAL
# mutex between QtPyVCP's HAL poller thread and the main thread, so sessions
# are kept short and a timed-out file is retried once.
set -uo pipefail

cd "$(dirname "$0")/.."

PYTEST=(python3 -m pytest -m e2e --run-e2e)
XVFB_PID=""

if [ -z "${DISPLAY:-}" ] && command -v Xvfb >/dev/null 2>&1; then
    display_num=99
    while [ -e "/tmp/.X${display_num}-lock" ]; do
        display_num=$((display_num + 1))
    done
    Xvfb ":${display_num}" -screen 0 1600x1000x24 >/dev/null 2>&1 &
    XVFB_PID=$!
    export DISPLAY=":${display_num}"
    sleep 1
fi

cleanup() {
    if [ -n "$XVFB_PID" ]; then
        kill "$XVFB_PID" 2>/dev/null
    fi
}
trap cleanup EXIT

# A timed-out pytest can leave LinuxCNC's realtime process behind, which makes
# every later session fail with "hal.error: Invalid argument". Clear it only
# when no LinuxCNC session is actually running.
cleanup_stale_session() {
    if [ -e /tmp/linuxcnc.lock ] && ! pgrep -f "/usr/bin/linuxcnc" >/dev/null; then
        pkill -9 -x rtapi_app 2>/dev/null
        rm -f /tmp/linuxcnc.lock
    fi
}

if [ "$#" -gt 0 ]; then
    exec "${PYTEST[@]}" "$@"
fi

status=0
while IFS= read -r file; do
    echo "=== $file"
    cleanup_stale_session
    if ! timeout -k 10 180 "${PYTEST[@]}" -q "$file"; then
        echo "=== retrying $file"
        cleanup_stale_session
        timeout -k 10 180 "${PYTEST[@]}" -q "$file" || status=1
    fi
done < <(find tests/e2e -maxdepth 2 -name 'test_*.py' | sort)
exit "$status"
