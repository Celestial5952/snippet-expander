"""Live test of clipboard-paste injection on X11.

Drives the X11 backend in paste mode with a real GTK clipboard + main loop and
verifies the replacement text is staged onto the CLIPBOARD selection (and that
the original is restored afterwards).  Ctrl+V is emitted but harmless with no
focused text field.
"""

import os
import sys
import threading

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


def read_clipboard(clipboard) -> str:
    """Synchronously read clipboard text by pumping a nested loop."""
    result = {"text": None}
    inner = GLib.MainLoop()

    def done(cb, res):
        try:
            result["text"] = cb.read_text_finish(res)
        except GLib.Error:
            result["text"] = None
        inner.quit()

    clipboard.read_text_async(None, done)
    GLib.timeout_add(1000, inner.quit)
    inner.run()
    return result["text"] or ""


def main():
    ok, msg = X11Backend.check_availability()
    if not ok:
        print("SKIP:", msg)
        return 0

    Gtk.init()
    display = Gdk.Display.get_default()
    if display is None:
        print("SKIP: no GDK display")
        return 0
    clipboard = display.get_clipboard()

    _set_clipboard_text(clipboard, "ORIGINAL-CLIP")

    saved = {"orig": ""}

    def stage(text):
        ev = threading.Event()
        saved["orig"] = read_clipboard(clipboard)

        def do():
            _set_clipboard_text(clipboard, text)
            ev.set()
            return False

        GLib.idle_add(do)
        ev.wait(1.0)

    def restore():
        def do():
            _set_clipboard_text(clipboard, saved["orig"])
            return False

        GLib.timeout_add(200, do)

    backend = X11Backend()
    backend.set_injection("paste")
    backend.set_clipboard_bridge(ClipboardBridge(stage, restore))

    outcome = {}

    def worker():
        backend.replace(backspaces=0, text="PASTED-TEXT-42", cursor_back=0)
        outcome["after_stage"] = read_clipboard(clipboard)
        # allow the 200ms restore to fire
        import time
        time.sleep(0.6)
        outcome["after_restore"] = read_clipboard(clipboard)
        loop.quit()

    loop = GLib.MainLoop()
    threading.Thread(target=worker, daemon=True).start()
    GLib.timeout_add(5000, loop.quit)
    loop.run()
    backend.stop()

    print("clipboard after stage :", repr(outcome.get("after_stage")))
    print("clipboard after restore:", repr(outcome.get("after_restore")))
    ok1 = outcome.get("after_stage") == "PASTED-TEXT-42"
    ok2 = outcome.get("after_restore") == "ORIGINAL-CLIP"
    if ok1 and ok2:
        print("PASS: paste staged the text and restored the original clipboard.")
        return 0
    print("FAIL: staging/restore mismatch.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
