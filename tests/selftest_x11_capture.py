"""Verify the X11 capture path decodes REAL keystrokes back to text.

Types characters by tapping their real keycodes (via XKeysymToKeycode) so the
cached keymap can decode them — mirroring how a physical keyboard is captured.
"""

import ctypes
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from inject_guard import ensure_safe_display
ensure_safe_display()

from snippet_expander.backends.x11 import X11Backend


class Recorder:
    def __init__(self):
        self.chars = []

    def on_char(self, ch):
        self.chars.append(ch)

    def on_backspace(self):
        self.chars.append("\b")

    def on_reset(self):
        pass


def main():
    ok, msg = X11Backend.check_availability()
    if not ok:
        print("SKIP:", msg)
        return 0

    backend = X11Backend()
    rec = Recorder()
    backend.attach(rec)
    backend.start()
    time.sleep(0.3)

    # Unshifted characters that exist on a standard layout.
    sample = "abc 123 ;,.-="
    print("Typing  :", repr(sample))
    x11 = backend._x11
    dpy = backend._dpy_ctl
    for ch in sample:
        kc = x11.XKeysymToKeycode(dpy, ctypes.c_ulong(ord(ch)))
        if kc == 0:
            continue
        backend._xtst.XTestFakeKeyEvent(dpy, kc, True, 0)
        backend._xtst.XTestFakeKeyEvent(dpy, kc, False, 0)
        x11.XFlush(dpy)
        time.sleep(0.01)
    time.sleep(0.5)
    backend.stop()

    captured = "".join(rec.chars)
    print("Captured:", repr(captured))
    if captured == sample:
        print("PASS: capture decoded every real keystroke correctly.")
        return 0
    print("FAIL: mismatch")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
