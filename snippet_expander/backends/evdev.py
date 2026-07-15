"""Wayland / console input backend using evdev + uinput.

Capture: passively read all keyboard devices under /dev/input (without grabbing,
so keystrokes still reach applications), decoding keycodes via libxkbcommon.
Injection: a uinput virtual keyboard synthesises key events; characters are
mapped back to keycodes through the same keymap.

We never read our own virtual device, so injected keystrokes are not captured —
no feedback loop and no skip-counter needed (unlike the X11 backend).

Requires membership in the ``input`` group (read /dev/input/event*) and write
access to /dev/uinput (see scripts/setup-permissions.sh).
"""

from __future__ import annotations

import glob
import os
import selectors
import threading

import evdev
from evdev import InputDevice, UInput, ecodes

from .base import InputBackend
from .xkb import Keymap, XKB_KEY_BackSpace

UINPUT_NAME = "snippet-expander-virtual-kbd"

# evdev codes for modifier/edit keys we synthesise or watch.
KEY_BACKSPACE = ecodes.KEY_BACKSPACE
KEY_TAB = ecodes.KEY_TAB
KEY_ENTER = ecodes.KEY_ENTER
KEY_LEFT = ecodes.KEY_LEFT
KEY_LEFTSHIFT = ecodes.KEY_LEFTSHIFT
KEY_RIGHTALT = ecodes.KEY_RIGHTALT  # AltGr / level3

# Held-modifier codes that mean "this is a shortcut, not text".
_SHORTCUT_MODS = {
    ecodes.KEY_LEFTCTRL, ecodes.KEY_RIGHTCTRL,
    ecodes.KEY_LEFTALT,
    ecodes.KEY_LEFTMETA, ecodes.KEY_RIGHTMETA,
}


class EvdevBackend(InputBackend):
    name = "evdev"

    def __init__(self) -> None:
        super().__init__()
        self._keymap = Keymap()
        self._uinput = UInput(
            {ecodes.EV_KEY: list(range(1, 249))}, name=UINPUT_NAME
        )
        self._devices: list[InputDevice] = []
        self._selector: selectors.BaseSelector | None = None
        self._thread: threading.Thread | None = None
        self._running = False
        self._held_mods: set[int] = set()
        self._unsupported: set[str] = set()

    # -- availability -------------------------------------------------------
    @staticmethod
    def check_availability() -> tuple[bool, str]:
        if not os.access("/dev/uinput", os.W_OK):
            return False, (
                "No write access to /dev/uinput. Run scripts/setup-permissions.sh "
                "and log back in."
            )
        readable = [p for p in glob.glob("/dev/input/event*") if os.access(p, os.R_OK)]
        if not readable:
            return False, (
                "Cannot read /dev/input/event*. Add yourself to the 'input' group "
                "(scripts/setup-permissions.sh) and log back in."
            )
        return True, ""

    # -- device discovery ---------------------------------------------------
    def _find_keyboards(self) -> list[InputDevice]:
        found = []
        for path in evdev.list_devices():
            try:
                dev = InputDevice(path)
            except OSError:
                continue
            if dev.name == UINPUT_NAME:  # never read our own virtual keyboard
                dev.close()
                continue
            keys = dev.capabilities().get(ecodes.EV_KEY, [])
            if ecodes.KEY_A in keys and ecodes.KEY_Z in keys:
                found.append(dev)
            else:
                dev.close()
        return found

    # -- lifecycle ----------------------------------------------------------
    def start(self) -> None:
        self._devices = self._find_keyboards()
        if not self._devices:
            raise RuntimeError("no readable keyboard devices found in /dev/input")
        self._selector = selectors.DefaultSelector()
        for dev in self._devices:
            self._selector.register(dev, selectors.EVENT_READ)
        self._running = True
        self._thread = threading.Thread(target=self._run, name="evdev-read", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        while self._running:
            for key, _ in self._selector.select(timeout=0.2):
                try:
                    for event in key.fileobj.read():
                        if event.type == ecodes.EV_KEY:
                            self._on_key(event)
                except OSError:
                    pass

    def stop(self) -> None:
        self._running = False
        if self._thread:
            self._thread.join(timeout=1.0)
        for dev in self._devices:
            try:
                dev.close()
            except OSError:
                pass
        self._devices = []
        if self._selector:
            self._selector.close()
            self._selector = None
        try:
            self._uinput.close()
        except Exception:
            pass

    # -- capture ------------------------------------------------------------
    def _on_key(self, event) -> None:
        code, value = event.code, event.value  # value: 0 up, 1 down, 2 repeat
        # Track held shortcut modifiers.
        if code in _SHORTCUT_MODS:
            if value == 1:
                self._held_mods.add(code)
            elif value == 0:
                self._held_mods.discard(code)

        # Decode using current modifier state, then advance the xkb state.
        sym = self._keymap.key_sym(code)
        text = self._keymap.key_utf8(code)
        if value in (0, 1):
            self._keymap.update(code, value == 1)

        if value == 0 or self.paused or not self.engine:
            return  # act on press/repeat only
        if self._held_mods:  # Ctrl/Alt/Super shortcut -> not text
            self.engine.on_reset()
            return
        if sym == XKB_KEY_BackSpace:
            self.engine.on_backspace()
            return
        if Keymap.is_reset_sym(sym):
            self.engine.on_reset()
            return
        if text and text >= " ":
            self.engine.on_char(text)

    # -- injection ----------------------------------------------------------
    def replace(self, backspaces: int, text: str, cursor_back: int) -> None:
        # Paste when explicitly configured, or when the text contains characters
        # this layout can't type (e.g. emoji) and a clipboard bridge is available.
        use_paste = bool(text) and (
            self.injection == "paste" or not self._all_typeable(text)
        ) and self._paste_available()

        for _ in range(backspaces):
            self._tap(KEY_BACKSPACE)
        if use_paste:
            if not self._paste_text(text):
                self._type_text(text)
        else:
            self._type_text(text)
        for _ in range(cursor_back):
            self._tap(KEY_LEFT)

    def _type_text(self, text: str) -> None:
        for ch in text:
            if ch == "\n":
                self._tap(KEY_ENTER)
            elif ch == "\t":
                self._tap(KEY_TAB)
            else:
                stroke = self._keymap.stroke_for(ch)
                if stroke is None:
                    self._unsupported.add(ch)  # dropped: not in layout, no clipboard
                    continue
                self._tap_stroke(stroke)

    def _all_typeable(self, text: str) -> bool:
        for ch in text:
            if ch in ("\n", "\t"):
                continue
            if self._keymap.stroke_for(ch) is None:
                return False
        return True

    def _send_paste(self) -> None:
        self._uinput.write(ecodes.EV_KEY, ecodes.KEY_LEFTCTRL, 1)
        self._uinput.write(ecodes.EV_KEY, ecodes.KEY_V, 1)
        self._uinput.write(ecodes.EV_KEY, ecodes.KEY_V, 0)
        self._uinput.write(ecodes.EV_KEY, ecodes.KEY_LEFTCTRL, 0)
        self._uinput.syn()

    def _tap(self, code: int) -> None:
        self._uinput.write(ecodes.EV_KEY, code, 1)
        self._uinput.write(ecodes.EV_KEY, code, 0)
        self._uinput.syn()

    def _tap_stroke(self, stroke) -> None:
        mods = []
        if stroke.shift:
            mods.append(KEY_LEFTSHIFT)
        if stroke.level3:
            mods.append(KEY_RIGHTALT)
        for m in mods:
            self._uinput.write(ecodes.EV_KEY, m, 1)
        self._uinput.write(ecodes.EV_KEY, stroke.code, 1)
        self._uinput.write(ecodes.EV_KEY, stroke.code, 0)
        for m in reversed(mods):
            self._uinput.write(ecodes.EV_KEY, m, 0)
        self._uinput.syn()
