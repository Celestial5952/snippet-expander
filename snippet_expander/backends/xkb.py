"""Minimal ctypes binding to libxkbcommon for evdev keycode <-> character.

Used by the evdev (Wayland/console) backend, where the kernel delivers raw
Linux keycodes with no character information.  libxkbcommon turns a keycode +
modifier state into the Unicode string it produces under the active layout, and
(in reverse) lets us find which keycode+modifiers type a given character.

Note: XKB keycodes are Linux evdev codes + 8.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import os
from dataclasses import dataclass

XKB_KEY_UP = 0
XKB_KEY_DOWN = 1

EVDEV_OFFSET = 8

# Keysyms for keys that should reset or edit the buffer rather than add text.
XKB_KEY_BackSpace = 0xFF08
XKB_KEY_Return = 0xFF0D
XKB_KEY_KP_Enter = 0xFF8D
XKB_KEY_Tab = 0xFF09
XKB_KEY_Escape = 0xFF1B
_RESET_SYMS = {
    XKB_KEY_Return, XKB_KEY_KP_Enter, XKB_KEY_Tab, XKB_KEY_Escape,
    0xFF50, 0xFF51, 0xFF52, 0xFF53, 0xFF54, 0xFF55, 0xFF56, 0xFF57,  # arrows/Home/End
    0xFF63, 0xFFFF,  # Insert, Delete
}


class _xkb_rule_names(ctypes.Structure):
    _fields_ = [
        ("rules", ctypes.c_char_p),
        ("model", ctypes.c_char_p),
        ("layout", ctypes.c_char_p),
        ("variant", ctypes.c_char_p),
        ("options", ctypes.c_char_p),
    ]


def _load():
    name = ctypes.util.find_library("xkbcommon") or "libxkbcommon.so.0"
    lib = ctypes.CDLL(name)
    vp = ctypes.c_void_p
    lib.xkb_context_new.restype = vp
    lib.xkb_context_new.argtypes = [ctypes.c_int]
    lib.xkb_keymap_new_from_names.restype = vp
    lib.xkb_keymap_new_from_names.argtypes = [vp, ctypes.POINTER(_xkb_rule_names), ctypes.c_int]
    lib.xkb_state_new.restype = vp
    lib.xkb_state_new.argtypes = [vp]
    lib.xkb_state_key_get_utf8.restype = ctypes.c_int
    lib.xkb_state_key_get_utf8.argtypes = [vp, ctypes.c_uint32, ctypes.c_char_p, ctypes.c_size_t]
    lib.xkb_state_key_get_one_sym.restype = ctypes.c_uint32
    lib.xkb_state_key_get_one_sym.argtypes = [vp, ctypes.c_uint32]
    lib.xkb_state_update_key.restype = ctypes.c_int
    lib.xkb_state_update_key.argtypes = [vp, ctypes.c_uint32, ctypes.c_int]
    lib.xkb_state_update_mask.restype = ctypes.c_int
    lib.xkb_state_update_mask.argtypes = [vp] + [ctypes.c_uint32] * 6
    lib.xkb_keymap_mod_get_index.restype = ctypes.c_uint32
    lib.xkb_keymap_mod_get_index.argtypes = [vp, ctypes.c_char_p]
    lib.xkb_keymap_min_keycode.restype = ctypes.c_uint32
    lib.xkb_keymap_min_keycode.argtypes = [vp]
    lib.xkb_keymap_max_keycode.restype = ctypes.c_uint32
    lib.xkb_keymap_max_keycode.argtypes = [vp]
    lib.xkb_state_unref.argtypes = [vp]
    lib.xkb_keymap_unref.argtypes = [vp]
    lib.xkb_context_unref.argtypes = [vp]
    return lib


@dataclass
class KeyStroke:
    code: int          # evdev keycode
    shift: bool = False
    level3: bool = False  # AltGr / ISO_Level3_Shift


class Keymap:
    """Owns an xkb keymap + a live state for decoding, plus a reverse map."""

    def __init__(self):
        self._lib = _load()
        self._ctx = self._lib.xkb_context_new(0)
        if not self._ctx:
            raise RuntimeError("xkb_context_new failed")

        names = _xkb_rule_names(
            rules=(os.environ.get("XKB_DEFAULT_RULES") or "evdev").encode(),
            model=(os.environ.get("XKB_DEFAULT_MODEL") or "pc105").encode(),
            layout=(os.environ.get("XKB_DEFAULT_LAYOUT") or "us").encode(),
            variant=(os.environ.get("XKB_DEFAULT_VARIANT") or "").encode() or None,
            options=(os.environ.get("XKB_DEFAULT_OPTIONS") or "").encode() or None,
        )
        self._keymap = self._lib.xkb_keymap_new_from_names(self._ctx, ctypes.byref(names), 0)
        if not self._keymap:
            raise RuntimeError("xkb_keymap_new_from_names failed")
        self._state = self._lib.xkb_state_new(self._keymap)

        self._shift_idx = self._lib.xkb_keymap_mod_get_index(self._keymap, b"Shift")
        self._mod5_idx = self._lib.xkb_keymap_mod_get_index(self._keymap, b"Mod5")
        self._char_map: dict[str, KeyStroke] = {}
        self._build_reverse_map()

    # -- capture (decode) ---------------------------------------------------
    def key_utf8(self, evdev_code: int) -> str:
        key = evdev_code + EVDEV_OFFSET
        buf = ctypes.create_string_buffer(32)
        n = self._lib.xkb_state_key_get_utf8(self._state, key, buf, len(buf))
        return buf.value.decode("utf-8", "replace") if n > 0 else ""

    def key_sym(self, evdev_code: int) -> int:
        return self._lib.xkb_state_key_get_one_sym(self._state, evdev_code + EVDEV_OFFSET)

    def update(self, evdev_code: int, pressed: bool) -> None:
        self._lib.xkb_state_update_key(
            self._state, evdev_code + EVDEV_OFFSET, XKB_KEY_DOWN if pressed else XKB_KEY_UP
        )

    @staticmethod
    def is_reset_sym(sym: int) -> bool:
        return sym in _RESET_SYMS

    # -- injection (reverse map) -------------------------------------------
    def _build_reverse_map(self) -> None:
        lib = self._lib
        km = self._keymap
        state = lib.xkb_state_new(km)  # scratch state we drive with explicit masks
        shift_mask = (1 << self._shift_idx) if self._shift_idx != 0xFFFFFFFF else 0
        mod5_mask = (1 << self._mod5_idx) if self._mod5_idx != 0xFFFFFFFF else 0
        combos = [
            (0, False, False),
            (shift_mask, True, False),
            (mod5_mask, False, True),
            (shift_mask | mod5_mask, True, True),
        ]
        lo = lib.xkb_keymap_min_keycode(km)
        hi = lib.xkb_keymap_max_keycode(km)
        buf = ctypes.create_string_buffer(32)
        for mask, shift, level3 in combos:
            lib.xkb_state_update_mask(state, mask, 0, 0, 0, 0, 0)
            for key in range(lo, hi + 1):
                n = lib.xkb_state_key_get_utf8(state, key, buf, len(buf))
                if n <= 0:
                    continue
                ch = buf.value.decode("utf-8", "replace")
                if len(ch) != 1 or ch < " ":
                    continue
                if ch not in self._char_map:  # first (simplest) combo wins
                    self._char_map[ch] = KeyStroke(key - EVDEV_OFFSET, shift, level3)
        lib.xkb_state_unref(state)

    def stroke_for(self, ch: str) -> KeyStroke | None:
        return self._char_map.get(ch)

    def __del__(self):
        try:
            self._lib.xkb_state_unref(self._state)
            self._lib.xkb_keymap_unref(self._keymap)
            self._lib.xkb_context_unref(self._ctx)
        except Exception:
            pass
