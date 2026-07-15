"""Headless tests for the libxkbcommon binding (decode + reverse map).

Uses the default 'us' layout, so these assert US-keyboard behaviour.
"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# evdev key codes
KEY_A, KEY_1, KEY_SEMI, KEY_SPACE, KEY_LEFTSHIFT = 30, 2, 39, 57, 42


def _keymap():
    from snippet_expander.backends.xkb import Keymap
    return Keymap()


class XkbDecodeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.km = _keymap()
        except Exception as exc:  # pragma: no cover
            raise unittest.SkipTest(f"libxkbcommon unavailable: {exc}")

    def test_plain_letters(self):
        self.assertEqual(self.km.key_utf8(KEY_A), "a")
        self.assertEqual(self.km.key_utf8(KEY_1), "1")
        self.assertEqual(self.km.key_utf8(KEY_SEMI), ";")
        self.assertEqual(self.km.key_utf8(KEY_SPACE), " ")

    def test_shift_modifier_tracking(self):
        self.km.update(KEY_LEFTSHIFT, True)
        self.assertEqual(self.km.key_utf8(KEY_A), "A")
        self.assertEqual(self.km.key_utf8(KEY_1), "!")
        self.km.update(KEY_LEFTSHIFT, False)
        self.assertEqual(self.km.key_utf8(KEY_A), "a")

    def test_reverse_map(self):
        for ch, code, shift in [("a", KEY_A, False), ("A", KEY_A, True),
                                 ("1", KEY_1, False), ("!", KEY_1, True),
                                 (";", KEY_SEMI, False)]:
            ks = self.km.stroke_for(ch)
            self.assertIsNotNone(ks, f"no stroke for {ch!r}")
            self.assertEqual(ks.code, code)
            self.assertEqual(ks.shift, shift)

    def test_backspace_is_special(self):
        from snippet_expander.backends.xkb import XKB_KEY_BackSpace
        self.assertEqual(self.km.key_sym(14), XKB_KEY_BackSpace)  # KEY_BACKSPACE=14


if __name__ == "__main__":
    unittest.main(verbosity=2)
