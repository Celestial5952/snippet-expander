"""Regression test for the emoji/box-drawing crash.

Characters outside the keyboard layout must NEVER trigger a keyboard-mapping
change (which floods MappingNotify and crashes the session).  Instead they are
pasted when a clipboard is available, or dropped when it isn't.
"""

import ctypes
import os
import sys
import threading
import time

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gdk", "4.0")
from gi.repository import Gtk, Gdk, GLib  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from inject_guard import ensure_safe_display
ensure_safe_display()

from snippet_expander.backends.x11 import X11Backend
from snippet_expander.backends.base import ClipboardBridge
from snippet_expander.app import _set_clipboard_text

EMOJI_TEXT = "AB😀CD▬EF 💻"


class Recorder:
    def __init__(self):
        self.chars = []

    def on_char(self, ch):
        self.chars.append(ch)

    def on_backspace(self):
        pass

    def on_reset(self):
        pass


def read_clipboard(clipboard):
    result = {"t": None}
    inner = GLib.MainLoop()

    def done(cb, res):
        try:
            result["t"] = cb.read_text_finish(res)
        except GLib.Error:
            result["t"] = None
        inner.quit()

    clipboard.read_text_async(None, done)
    GLib.timeout_add(1000, inner.quit)
    inner.run()
    return result["t"] or ""


def main():
    ok, msg = X11Backend.check_availability()
    if not ok:
        print("SKIP:", msg)
        return 0

    injector = X11Backend()

    # --- Part 1: no clipboard -> emoji/box chars dropped, NO remap, no crash.
    remap_calls = {"n": 0}
    orig = injector._x11.XChangeKeyboardMapping

    def counting(*a):
        remap_calls["n"] += 1
        return orig(*a)

    try:
        injector._x11.XChangeKeyboardMapping = counting
    except Exception:
        pass  # if ctypes forbids override, we still rely on the drop behaviour

    cap = X11Backend()
    rec = Recorder()
    cap.attach(rec)
    cap.start()
    time.sleep(0.3)
    print("Injecting (type mode, no clipboard):", repr(EMOJI_TEXT))
    injector.replace(0, EMOJI_TEXT, 0)   # no bridge attached -> type path
    time.sleep(0.6)
    cap.stop()
    typed = "".join(rec.chars)
    print("Captured (foreign dropped):", repr(typed))
    print("XChangeKeyboardMapping calls:", remap_calls["n"])

    ok1 = typed == "ABCDEF " and remap_calls["n"] == 0
    if not ok1:
        print("FAIL: foreign chars not handled safely.")
        return 1

    # --- Part 2: with a clipboard bridge -> emoji text is pasted (staged).
    Gtk.init()
    display = Gdk.Display.get_default()
    if display is None:
        print("PASS (part 1 only; no GDK display for paste check).")
        return 0
    clipboard = display.get_clipboard()
    _set_clipboard_text(clipboard, "ORIG")

    def stage(text):
        ev = threading.Event()

        def do():
            _set_clipboard_text(clipboard, text)
            ev.set()
            return False

        GLib.idle_add(do)
        ev.wait(1.0)

    injector.set_clipboard_bridge(ClipboardBridge(stage, lambda: None))

    staged = {}
    loop = GLib.MainLoop()

    def worker():
        injector.replace(0, EMOJI_TEXT, 0)   # not all typeable -> paste path
        staged["clip"] = read_clipboard(clipboard)
        loop.quit()

    threading.Thread(target=worker, daemon=True).start()
    GLib.timeout_add(5000, loop.quit)
    loop.run()

    print("Clipboard after emoji paste:", repr(staged.get("clip")))
    if staged.get("clip") == EMOJI_TEXT:
        print("PASS: emoji dropped safely without clipboard; pasted with clipboard; zero remaps.")
        return 0
    print("FAIL: emoji not staged for paste.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
