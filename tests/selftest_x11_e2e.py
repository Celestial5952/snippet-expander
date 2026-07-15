"""Full end-to-end X11 test: type a trigger with real keys, expansion fires.

Wires a real ExpansionEngine to the X11 backend, injects a trigger by tapping
real keycodes (as a physical keyboard would), and asserts that the engine
matched the combo and issued the replacement — and that the injected
replacement keystrokes were filtered back out of capture (skip-counter works).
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
from snippet_expander.engine import ExpansionEngine
from snippet_expander.models import Combo


def tap_char(backend, ch):
    kc = backend._x11.XKeysymToKeycode(backend._dpy_ctl, ctypes.c_ulong(ord(ch)))
    backend._xtst.XTestFakeKeyEvent(backend._dpy_ctl, kc, True, 0)
    backend._xtst.XTestFakeKeyEvent(backend._dpy_ctl, kc, False, 0)
    backend._x11.XFlush(backend._dpy_ctl)


def main():
    ok, msg = X11Backend.check_availability()
    if not ok:
        print("SKIP:", msg)
        return 0

    backend = X11Backend()
    engine = ExpansionEngine(injector=backend)
    engine.set_combos([Combo(trigger=";sig", replacement="Hello")])
    backend.attach(engine)

    fired = []
    engine.on_expanded = lambda combo: fired.append(combo.trigger)

    # Record every char the engine sees, to confirm the replacement is filtered.
    seen = []
    orig_on_char = engine.on_char
    engine.on_char = lambda ch: (seen.append(ch), orig_on_char(ch))[1]

    backend.start()
    time.sleep(0.3)

    print("Typing trigger ';sig' with real keycodes...")
    for ch in ";sig":
        tap_char(backend, ch)
        time.sleep(0.02)
    time.sleep(0.6)
    backend.stop()

    print("Engine saw chars:", "".join(seen))
    print("Expansions fired:", fired)

    problems = []
    if fired != [";sig"]:
        problems.append(f"expected one ';sig' expansion, got {fired}")
    # After firing, the replacement 'Hello' must NOT have been fed back in.
    if "".join(seen) != ";sig":
        problems.append(f"capture leaked replacement text: engine saw {seen!r}")

    if problems:
        print("FAIL:", "; ".join(problems))
        return 1
    print("PASS: trigger captured, expansion fired, replacement filtered.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
