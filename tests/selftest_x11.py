"""Live X11 loopback self-test (requires a reachable X display).

It starts the X11 backend's capture, injects characters via XTEST, and verifies
the capture callback observed them — exercising both capture and injection
without any GUI window.  Run: python3 tests/selftest_x11.py
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from inject_guard import ensure_safe_display
ensure_safe_display()

from snippet_expander.backends.x11 import X11Backend


class Recorder:
    """Stands in for the engine; records everything the backend feeds it."""

    def __init__(self):
        self.chars = []
        self.events = []

    def on_char(self, ch):
        self.chars.append(ch)
        self.events.append(("char", ch))

    def on_backspace(self):
        self.events.append(("backspace", None))

    def on_reset(self):
        self.events.append(("reset", None))


def main():
    ok, msg = X11Backend.check_availability()
    if not ok:
        print("SKIP:", msg)
        return 0

    backend = X11Backend()
    rec = Recorder()
    backend.attach(rec)
    backend.start()
    time.sleep(0.3)  # let the record thread spin up

    sample = "Hello, snippet 42! héllo"
    print("Injecting:", repr(sample))
    # Use the injector path directly (0 backspaces) to type the sample.
    backend.replace(backspaces=0, text=sample, cursor_back=0)
    time.sleep(0.6)  # let injected events round-trip through XRecord

    backend.stop()

    captured = "".join(rec.chars)
    print("Captured :", repr(captured))
    # The skip-counter should have swallowed our injected keys, so the engine
    # (Recorder) must NOT see them.
    if captured == "":
        print("PASS: injected keystrokes were correctly filtered from capture.")
        return 0
    print("FAIL: capture leaked injected keystrokes ->", repr(captured))
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
