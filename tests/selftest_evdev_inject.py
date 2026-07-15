"""Live evdev injection test (needs /dev/uinput write access).

Injects text through the evdev backend's uinput virtual keyboard and captures it
with the X11 XRecord backend — validating uinput injection + the xkb reverse
keymap end to end.  Real-device *capture* via evdev needs the 'input' group and
cannot be tested here, but injection can.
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
    def __init__(self):
        self.chars = []

    def on_char(self, ch):
        self.chars.append(ch)

    def on_backspace(self):
        self.chars.append("\b")

    def on_reset(self):
        pass


def main():
    if not os.access("/dev/uinput", os.W_OK):
        print("SKIP: no write access to /dev/uinput")
        return 0
    ok, msg = X11Backend.check_availability()
    if not ok:
        print("SKIP:", msg)
        return 0

    from snippet_expander.backends.evdev import EvdevBackend

    # Capture side: X11 XRecord.
    cap = X11Backend()
    rec = Recorder()
    cap.attach(rec)
    cap.start()

    # Injection side: evdev uinput virtual keyboard.
    inj = EvdevBackend()
    time.sleep(1.2)  # let the X server hot-plug the new virtual keyboard

    sample = "hi ;test A!"
    print("Injecting via uinput:", repr(sample))
    inj.replace(backspaces=0, text=sample, cursor_back=0)
    time.sleep(0.8)

    inj.stop()
    cap.stop()

    captured = "".join(rec.chars)
    print("Captured via XRecord:", repr(captured))
    if captured == sample:
        print("PASS: uinput injection + xkb reverse map produce correct text.")
        return 0
    print("FAIL: mismatch (layout diff or hotplug timing).")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
