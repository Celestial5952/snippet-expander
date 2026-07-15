"""Headless tests for the clipboard-paste orchestration (no GTK / no X)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from snippet_expander.backends.base import InputBackend, ClipboardBridge


class _PasteProbe(InputBackend):
    name = "probe"

    def __init__(self):
        super().__init__()
        self.events = []

    def start(self):
        pass

    def stop(self):
        pass

    def replace(self, backspaces, text, cursor_back):
        pass

    def _send_paste(self):
        self.events.append("paste")


class PasteOrchestrationTests(unittest.TestCase):
    def test_stage_paste_restore_order(self):
        p = _PasteProbe()
        p.set_clipboard_bridge(ClipboardBridge(
            stage=lambda t: p.events.append(("stage", t)),
            restore=lambda: p.events.append("restore"),
        ))
        self.assertTrue(p._paste_text("hello"))
        self.assertEqual(p.events, [("stage", "hello"), "paste", "restore"])

    def test_no_bridge_returns_false(self):
        p = _PasteProbe()
        self.assertFalse(p._paste_text("x"))
        self.assertEqual(p.events, [])

    def test_injection_mode_default(self):
        p = _PasteProbe()
        self.assertEqual(p.injection, "type")
        p.set_injection("paste")
        self.assertEqual(p.injection, "paste")
        p.set_injection("bogus")
        self.assertEqual(p.injection, "type")


if __name__ == "__main__":
    unittest.main(verbosity=2)
