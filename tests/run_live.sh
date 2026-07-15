#!/usr/bin/env bash
# Run the live injection self-tests on an ISOLATED Xvfb display, never the real
# session.  Requires Xvfb (apt install xvfb).
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
PROJ="$(dirname "$HERE")"
export PYTHONPATH="$PROJ"

if ! command -v Xvfb >/dev/null 2>&1; then
    echo "Xvfb not installed — run: sudo apt install xvfb"
    exit 1
fi

DISP=":99"
Xvfb "$DISP" -screen 0 1280x800x24 >/dev/null 2>&1 &
XVFB_PID=$!
trap 'kill $XVFB_PID 2>/dev/null' EXIT
sleep 2

export DISPLAY="$DISP" SE_INJECT_OK=1
rc=0
for t in selftest_x11_type selftest_x11_emoji selftest_x11_capture \
         selftest_x11_e2e selftest_paste_x11; do
    printf '%-24s ' "$t:"
    if ! python3 "$HERE/$t.py" 2>&1 | grep -E "PASS|FAIL|SKIP" | tail -1; then
        rc=1
    fi
done
exit $rc
