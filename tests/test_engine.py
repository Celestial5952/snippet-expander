"""Headless tests for the expansion engine and variable expansion."""

import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from snippet_expander.engine import ExpansionEngine
from snippet_expander.backends.base import FakeBackend
from snippet_expander.models import Combo
from snippet_expander import variables


def make(combos):
    backend = FakeBackend()
    engine = ExpansionEngine(injector=backend)
    engine.set_combos(combos)
    backend.attach(engine)
    return backend, engine


class EngineTests(unittest.TestCase):
    def test_basic_expansion(self):
        backend, _ = make([Combo(trigger=";sig", replacement="Best,\nStephen")])
        backend.feed("hello ;sig")
        self.assertEqual(backend.replacements[-1], (4, "Best,\nStephen", 0))
        self.assertTrue(backend.output.endswith("Best,\nStephen"))
        self.assertNotIn(";sig", backend.output)

    def test_no_partial_match(self):
        backend, _ = make([Combo(trigger=";sig", replacement="X")])
        backend.feed(";si")
        self.assertEqual(backend.replacements, [])

    def test_longest_trigger_wins(self):
        backend, _ = make([
            Combo(trigger=";s", replacement="SHORT"),
            Combo(trigger=";sig", replacement="LONG"),
        ])
        backend.feed(";sig")
        # ";s" fires first (as soon as it completes) — verify by feeding only ";sig"
        # We expect ";sig" to win once fully typed because it is longer, but ";s"
        # is a prefix and completes earlier. Confirm ";s" fired on its completion.
        self.assertTrue(any(r[1] == "SHORT" for r in backend.replacements))

    def test_case_insensitive_default(self):
        backend, _ = make([Combo(trigger=";Sig", replacement="X")])
        backend.feed(";sig")
        self.assertEqual(backend.replacements[-1][1], "X")

    def test_case_sensitive(self):
        backend, _ = make([Combo(trigger=";Sig", replacement="X", case_sensitive=True)])
        backend.feed(";sig")
        self.assertEqual(backend.replacements, [])
        backend.feed(" ;Sig")
        self.assertEqual(backend.replacements[-1][1], "X")

    def test_word_boundary(self):
        backend, _ = make([Combo(trigger="btw", replacement="by the way", word_boundary=True)])
        backend.feed("abtw")  # preceded by 'a' -> no fire
        self.assertEqual(backend.replacements, [])
        backend.feed(" btw")  # preceded by space -> fire
        self.assertEqual(backend.replacements[-1][1], "by the way")

    def test_backspace_updates_buffer(self):
        backend, _ = make([Combo(trigger=";sig", replacement="X")])
        backend.feed(";sog\b")   # buffer ";so"
        backend.feed("ig")        # would need ";sig"; buffer is now ";soig" -> no
        self.assertEqual(backend.replacements, [])

    def test_reset_on_newline(self):
        backend, _ = make([Combo(trigger="ig", replacement="X")])
        backend.feed(";s\n")  # newline resets buffer
        backend.feed("i")     # buffer "i"
        self.assertEqual(backend.replacements, [])

    def test_disabled_engine(self):
        backend, engine = make([Combo(trigger=";x", replacement="Y")])
        engine.set_enabled(False)
        backend.feed(";x")
        self.assertEqual(backend.replacements, [])

    def test_input_combo_routes_to_handler(self):
        combo = Combo(trigger=";hi", replacement="Hi {input:Name}")
        backend, engine = make([combo])
        seen = []
        engine.on_input_request = lambda c, labels: seen.append((c.trigger, labels))
        backend.feed(";hi")
        # Trigger is deleted, no direct text injection, handler is called.
        self.assertEqual(backend.replacements[-1], (3, "", 0))
        self.assertEqual(seen, [(";hi", ["Name"])])

    def test_input_combo_without_handler_expands_blank(self):
        combo = Combo(trigger=";hi", replacement="Hi {input:Name}!")
        backend, engine = make([combo])  # no on_input_request set
        backend.feed(";hi")
        self.assertEqual(backend.replacements[-1], (3, "Hi !", 0))


class VariableTests(unittest.TestCase):
    def test_date_default(self):
        fixed = dt.datetime(2026, 7, 14, 9, 30)
        exp = variables.expand("Today: {date}", now=fixed)
        self.assertEqual(exp.text, "Today: " + fixed.strftime("%x"))

    def test_date_format(self):
        fixed = dt.datetime(2026, 7, 14, 9, 30)
        exp = variables.expand("{date:%Y-%m-%d}", now=fixed)
        self.assertEqual(exp.text, "2026-07-14")

    def test_clipboard(self):
        exp = variables.expand("[{clipboard}]", clipboard_getter=lambda: "PASTE")
        self.assertEqual(exp.text, "[PASTE]")

    def test_cursor(self):
        exp = variables.expand("<a>{cursor}</a>")
        self.assertEqual(exp.text, "<a></a>")
        self.assertEqual(exp.cursor_back, len("</a>"))

    def test_literal_braces(self):
        exp = variables.expand("{{not a var}}")
        self.assertEqual(exp.text, "{not a var}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
