"""Safety guard for tests that synthesise real keystrokes.

Injecting into a live desktop session sprays keystrokes into whatever window is
focused and can trigger a running instance of the app.  These tests must run on
an isolated Xvfb display instead (see tests/run_live.sh).
"""

import os


_LIVE_DISPLAYS = {":0", ":0.0", ":1", ":1.0"}


def ensure_safe_display() -> None:
    disp = os.environ.get("DISPLAY", "")
    if disp in _LIVE_DISPLAYS and os.environ.get("SE_INJECT_OK") != "1":
        print(
            f"REFUSING to run an injection test on live display {disp!r} — this "
            "would type into your real session.\n"
            "Run it on an isolated display instead:  tests/run_live.sh\n"
            "(or set SE_INJECT_OK=1 to override, at your own risk)."
        )
        raise SystemExit(0)
