"""Verify the X11 type path uses the existing layout (no keymap remapping).

The old implementation remapped a scratch keycode once per character, flooding
MappingNotify and destabilising the session on long snippets.  This checks that:

  1. Typing real text needs zero remap actions (no XChangeKeyboardMapping).
  2. Injected text (with shift/punctuation) is captured back correctly.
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


LONG_SAMPLE = (
    "Hi Client First Name,\n\nI just called about this as I want to get this "
    "task completed for you. Thank you in advance.\n\nStephen Thatcher "
    "sthatcher@milesit.com O: 856-439-0999 ext. 915"
)


def main():
    ok, msg = X11Backend.check_availability()
    if not ok:
        print("SKIP:", msg)
        return 0

    # 1. A realistic long snippet must not require any remap actions.
    injector = X11Backend()
    plan = injector._plan_text(LONG_SAMPLE)
    remaps = [p for p in plan if p[0] == "remap"]
    print(f"plan actions: {len(plan)}, remap actions: {len(remaps)}")
    if remaps:
        print("FAIL: unexpected remap actions for plain text:", remaps[:5])
        return 1

    # 2. Capture-verify a shifted/punctuated sample through the type path.
    cap = X11Backend()
    rec = Recorder()
    cap.attach(rec)
    cap.start()
    time.sleep(0.3)

    sample = "Hi Bob! (Test 123)"   # single line: uppercase, punctuation, digits
    print("Injecting via type path:", repr(sample))
    injector.replace(backspaces=0, text=sample, cursor_back=0)
    time.sleep(0.6)
    cap.stop()

    captured = "".join(rec.chars)
    print("Captured:", repr(captured))
    if captured == sample:
        print("PASS: real-keycode typing, correct output, zero keymap remaps.")
        return 0
    print("FAIL: capture mismatch.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
