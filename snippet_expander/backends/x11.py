"""X11 input backend using ctypes bindings to libX11 (XRecord) and libXtst (XTEST).

Capture: an XRecord data connection streams global KeyPress/ButtonPress events
into the engine.  Injection: XTEST synthesises key events; arbitrary Unicode is
typed by temporarily remapping a spare keycode to the desired keysym (the same
technique espanso uses), so it works regardless of the active keyboard layout.

No third-party Python packages are required — only the system X11 shared libs.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import threading
from ctypes import (
    CFUNCTYPE,
    POINTER,
    Structure,
    byref,
    c_int,
    c_ubyte,
    c_ulong,
    c_void_p,
)

from .base import InputBackend

# -- X protocol constants ---------------------------------------------------
KeyPress = 2
KeyRelease = 3
ButtonPress = 4

ShiftMask = 1
LockMask = 2
ControlMask = 4
Mod1Mask = 8  # Alt
Mod4Mask = 64  # Super

XK_BackSpace = 0xFF08
XK_Tab = 0xFF09
XK_Return = 0xFF0D
XK_Escape = 0xFF1B
XK_Left = 0xFF51
XK_Control_L = 0xFFE3
XK_Shift_L = 0xFFE1
XK_ISO_Level3_Shift = 0xFE03
XK_v = 0x76

# Core-protocol keyboard-mapping levels -> (shift, altgr) modifier state.
_LEVELS = [(0, False, False), (1, True, False), (2, False, True), (3, True, True)]

XRecordFromServer = 0
XRecordAllClients = 3

# Keysyms that should reset the typed buffer (navigation / editing keys).
_RESET_KEYSYMS = {
    XK_Return, XK_Tab, XK_Escape,
    0xFF08 + 0,  # placeholder, BackSpace handled separately
    0xFF50, 0xFF51, 0xFF52, 0xFF53, 0xFF54, 0xFF55, 0xFF56, 0xFF57,  # Home..End
    0xFF63, 0xFFFF,  # Insert, Delete
    0xFF95, 0xFF9C, 0xFF9E, 0xFF9F,  # KP Home/End/Insert/Delete
}


# -- XRecord structures -----------------------------------------------------
class XRecordRange8(Structure):
    _fields_ = [("first", c_ubyte), ("last", c_ubyte)]


class XRecordRange16(Structure):
    _fields_ = [("first", ctypes.c_ushort), ("last", ctypes.c_ushort)]


class XRecordExtRange(Structure):
    _fields_ = [("ext_major", XRecordRange8), ("ext_minor", XRecordRange16)]


class XRecordRange(Structure):
    _fields_ = [
        ("core_requests", XRecordRange8),
        ("core_replies", XRecordRange8),
        ("ext_requests", XRecordExtRange),
        ("ext_replies", XRecordExtRange),
        ("delivered_events", XRecordRange8),
        ("device_events", XRecordRange8),
        ("errors", XRecordRange8),
        ("client_started", c_int),
        ("client_died", c_int),
    ]


class XRecordInterceptData(Structure):
    _fields_ = [
        ("id", c_ulong),
        ("server_time", c_ulong),
        ("client_seq", c_ulong),
        ("category", c_int),
        ("client_swapped", c_int),
        ("data", POINTER(c_ubyte)),
        ("data_len", c_ulong),  # in 4-byte units
    ]


_RECORD_PROC = CFUNCTYPE(None, c_void_p, POINTER(XRecordInterceptData))

# A no-op X error handler so a stray protocol error (e.g. focusing a window that
# just closed) can never escalate.  Kept at module scope so it is not GC'd.
_XERROR_PROC = CFUNCTYPE(c_int, c_void_p, c_void_p)
_ERROR_HANDLER = _XERROR_PROC(lambda _dpy, _ev: 0)


def _load_libs():
    x11_name = ctypes.util.find_library("X11") or "libX11.so.6"
    xtst_name = ctypes.util.find_library("Xtst") or "libXtst.so.6"
    x11 = ctypes.CDLL(x11_name)
    xtst = ctypes.CDLL(xtst_name)

    x11.XInitThreads()

    x11.XOpenDisplay.restype = c_void_p
    x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
    x11.XCloseDisplay.argtypes = [c_void_p]
    x11.XFlush.argtypes = [c_void_p]
    x11.XSync.argtypes = [c_void_p, c_int]
    x11.XFree.argtypes = [c_void_p]
    x11.XDisplayKeycodes.argtypes = [c_void_p, POINTER(c_int), POINTER(c_int)]
    x11.XGetKeyboardMapping.restype = POINTER(c_ulong)
    x11.XGetKeyboardMapping.argtypes = [c_void_p, c_ubyte, c_int, POINTER(c_int)]
    x11.XChangeKeyboardMapping.argtypes = [c_void_p, c_int, c_int, POINTER(c_ulong), c_int]
    x11.XKeysymToKeycode.restype = c_ubyte
    x11.XKeysymToKeycode.argtypes = [c_void_p, c_ulong]
    x11.XGetInputFocus.argtypes = [c_void_p, POINTER(c_ulong), POINTER(c_int)]
    x11.XSetInputFocus.argtypes = [c_void_p, c_ulong, c_int, c_ulong]
    x11.XSetErrorHandler.restype = c_void_p
    x11.XSetErrorHandler.argtypes = [c_void_p]
    x11.XSetErrorHandler(_ERROR_HANDLER)

    # XRecord lives in libXtst
    xtst.XRecordAllocRange.restype = POINTER(XRecordRange)
    xtst.XRecordCreateContext.restype = c_ulong
    xtst.XRecordCreateContext.argtypes = [
        c_void_p, c_int, POINTER(c_ulong), c_int, POINTER(POINTER(XRecordRange)), c_int,
    ]
    xtst.XRecordEnableContext.argtypes = [c_void_p, c_ulong, _RECORD_PROC, c_void_p]
    xtst.XRecordDisableContext.argtypes = [c_void_p, c_ulong]
    xtst.XRecordFreeContext.argtypes = [c_void_p, c_ulong]
    xtst.XRecordFreeData.argtypes = [POINTER(XRecordInterceptData)]
    xtst.XTestFakeKeyEvent.argtypes = [c_void_p, c_ubyte, c_int, c_ulong]

    return x11, xtst


def keysym_to_char(ks: int) -> str | None:
    """Best-effort keysym -> printable character."""
    if ks == 0:
        return None
    if 0x20 <= ks <= 0x7E or 0xA0 <= ks <= 0xFF:
        return chr(ks)
    if (ks & 0xFF000000) == 0x01000000:  # direct Unicode keysym
        return chr(ks & 0x00FFFFFF)
    return None


def char_to_keysym(ch: str) -> int:
    cp = ord(ch)
    if 0x20 <= cp <= 0x7E or 0xA0 <= cp <= 0xFF:
        return cp
    return 0x01000000 | cp


class X11Backend(InputBackend):
    name = "x11"

    def __init__(self) -> None:
        super().__init__()
        self._x11, self._xtst = _load_libs()
        self._dpy_ctl = self._x11.XOpenDisplay(None)  # injection + context mgmt
        self._dpy_rec = self._x11.XOpenDisplay(None)  # blocking record connection
        if not self._dpy_ctl or not self._dpy_rec:
            raise RuntimeError("cannot open X display")

        self._context = 0
        self._thread: threading.Thread | None = None
        self._proc = _RECORD_PROC(self._on_record)  # keep a ref (avoid GC)
        self._skip_presses = 0  # events we injected and must ignore on capture

        self._keymap: dict[int, list[int]] = {}
        self._char_to_key: dict[str, tuple[int, bool, bool]] = {}
        self._kpk = 0
        self._scratch_kc = 0
        self._build_keymap()

        ks2kc = self._x11.XKeysymToKeycode
        self._bs_kc = ks2kc(self._dpy_ctl, XK_BackSpace)
        self._left_kc = ks2kc(self._dpy_ctl, XK_Left)
        self._ctrl_kc = ks2kc(self._dpy_ctl, XK_Control_L)
        self._v_kc = ks2kc(self._dpy_ctl, XK_v)
        self._enter_kc = ks2kc(self._dpy_ctl, XK_Return)
        self._tab_kc = ks2kc(self._dpy_ctl, XK_Tab)
        self._shift_kc = ks2kc(self._dpy_ctl, XK_Shift_L)
        self._altgr_kc = ks2kc(self._dpy_ctl, XK_ISO_Level3_Shift)

    # -- availability -------------------------------------------------------
    @staticmethod
    def check_availability() -> tuple[bool, str]:
        try:
            x11 = ctypes.CDLL(ctypes.util.find_library("X11") or "libX11.so.6")
            x11.XOpenDisplay.restype = c_void_p
            x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
            d = x11.XOpenDisplay(None)
            if not d:
                return False, "No X display reachable (DISPLAY not set?)."
            x11.XCloseDisplay(c_void_p(d))
            return True, ""
        except OSError as exc:
            return False, f"X11 libraries unavailable: {exc}"

    # -- keymap -------------------------------------------------------------
    def _build_keymap(self) -> None:
        min_kc, max_kc = c_int(), c_int()
        self._x11.XDisplayKeycodes(self._dpy_ctl, byref(min_kc), byref(max_kc))
        count = max_kc.value - min_kc.value + 1
        kpk = c_int()
        ptr = self._x11.XGetKeyboardMapping(self._dpy_ctl, min_kc.value, count, byref(kpk))
        n = kpk.value
        self._kpk = n
        arr = ctypes.cast(ptr, POINTER(c_ulong))
        for i in range(count):
            kc = min_kc.value + i
            self._keymap[kc] = [arr[i * n + j] for j in range(n)]
        self._x11.XFree(ptr)
        # A spare keycode (all NoSymbol) used as a scratch key for the rare
        # character that isn't present in the active layout.
        for kc in range(max_kc.value, min_kc.value - 1, -1):
            if all(s == 0 for s in self._keymap[kc]):
                self._scratch_kc = kc
                break
        if not self._scratch_kc:  # fall back to the highest keycode
            self._scratch_kc = max_kc.value

        # Reverse map: character -> (keycode, shift, altgr) using the CURRENT
        # layout, so typing needs no keyboard-mapping changes (which broadcast
        # MappingNotify to every client and can destabilise the session).
        for level, shift, altgr in _LEVELS:
            for kc, syms in self._keymap.items():
                if level < len(syms) and syms[level]:
                    ch = keysym_to_char(syms[level])
                    if ch and ch not in self._char_to_key:
                        self._char_to_key[ch] = (kc, shift, altgr)

    def _keycode_to_keysym(self, keycode: int, state: int) -> int:
        syms = self._keymap.get(keycode)
        if not syms:
            return 0
        shift = bool(state & ShiftMask)
        caps = bool(state & LockMask)
        level = 1 if shift else 0
        ks = syms[level] if level < len(syms) and syms[level] else syms[0]
        # Approximate Caps Lock: swap case for single letters.
        if caps and not shift:
            ch = keysym_to_char(ks)
            if ch and ch.isalpha():
                alt = syms[1] if len(syms) > 1 and syms[1] else ks
                ks = alt
        return ks

    # -- lifecycle ----------------------------------------------------------
    def start(self) -> None:
        rng = self._xtst.XRecordAllocRange()
        if not rng:
            raise RuntimeError("XRecordAllocRange failed")
        rng.contents.device_events.first = KeyPress
        rng.contents.device_events.last = ButtonPress
        clients = c_ulong(XRecordAllClients)
        ranges = (POINTER(XRecordRange) * 1)(rng)
        self._context = self._xtst.XRecordCreateContext(
            self._dpy_ctl, 0, byref(clients), 1, ranges, 1
        )
        if not self._context:
            raise RuntimeError("XRecordCreateContext failed")
        self._x11.XFree(rng)
        self._x11.XSync(self._dpy_ctl, False)

        self._thread = threading.Thread(target=self._run, name="x11-record", daemon=True)
        self._thread.start()

    def _run(self) -> None:
        # Blocks, delivering events to _on_record until the context is disabled.
        self._xtst.XRecordEnableContext(self._dpy_rec, self._context, self._proc, None)

    def stop(self) -> None:
        if self._context:
            # Disable via the control connection (record thread is blocked on _dpy_rec).
            self._xtst.XRecordDisableContext(self._dpy_ctl, self._context)
            self._x11.XFlush(self._dpy_ctl)
            if self._thread:
                self._thread.join(timeout=1.0)
            self._xtst.XRecordFreeContext(self._dpy_ctl, self._context)
            self._context = 0

    # -- capture callback (runs in the record thread) -----------------------
    def _on_record(self, closure, data_ptr) -> None:
        rec = data_ptr.contents
        try:
            if rec.category != XRecordFromServer or rec.data_len == 0:
                return
            data = rec.data
            etype = data[0] & 0x7F
            keycode = data[1]
            state = data[28] | (data[29] << 8)

            if etype == ButtonPress:
                if self.engine:
                    self.engine.on_reset()
                return
            if etype != KeyPress:
                return

            # Ignore events we injected ourselves.
            if self._skip_presses > 0:
                self._skip_presses -= 1
                return

            if self.paused or not self.engine:
                return

            # Shortcuts (Ctrl/Alt/Super held) are not text — reset the buffer.
            if state & (ControlMask | Mod1Mask | Mod4Mask):
                self.engine.on_reset()
                return

            ks = self._keycode_to_keysym(keycode, state)
            if ks == XK_BackSpace:
                self.engine.on_backspace()
                return
            if ks in _RESET_KEYSYMS:
                self.engine.on_reset()
                return
            ch = keysym_to_char(ks)
            if ch is not None:
                self.engine.on_char(ch)
        finally:
            self._xtst.XRecordFreeData(data_ptr)

    # -- injection (Injector protocol) --------------------------------------
    def _all_typeable(self, text: str) -> bool:
        """True if every character can be typed with the current layout."""
        for ch in text:
            if ch in ("\n", "\t"):
                continue
            if ch not in self._char_to_key:
                return False
        return True

    def replace(self, backspaces: int, text: str, cursor_back: int) -> None:
        # Paste when explicitly configured, or when the text contains characters
        # the layout can't type (emoji, box-drawing, …).  Pasting handles any
        # Unicode with NO keyboard-mapping changes — remapping per character
        # floods MappingNotify and can crash the session.
        use_paste = bool(text) and (
            self.injection == "paste" or not self._all_typeable(text)
        ) and self._paste_available()

        if use_paste:
            # backspaces + cursor-lefts + (Ctrl press, V press) = pre-counted skips.
            self._skip_presses += backspaces + cursor_back + 2
            for _ in range(backspaces):
                self._tap(self._bs_kc)
            self._paste_text(text)
            for _ in range(cursor_back):
                self._tap(self._left_kc)
            self._x11.XFlush(self._dpy_ctl)
            return

        # Type via the existing layout only.  Characters not in the layout are
        # dropped here (they are only reached when no clipboard is available).
        plan = self._plan_text(text)
        presses = backspaces + cursor_back
        for _kc, mods in plan:
            presses += 1 + len(mods)
        self._skip_presses += presses

        for _ in range(backspaces):
            self._tap(self._bs_kc)
        for kc, mods in plan:
            self._tap_mods(kc, mods)
        for _ in range(cursor_back):
            self._tap(self._left_kc)
        self._x11.XFlush(self._dpy_ctl)

    def _plan_text(self, text: str):
        """Return a list of (keycode, mods) taps for the typeable characters.

        Characters absent from the active layout are skipped (never remapped).
        """
        plan = []
        for ch in text:
            if ch == "\n":
                plan.append((self._enter_kc, []))
            elif ch == "\t":
                plan.append((self._tab_kc, []))
            else:
                info = self._char_to_key.get(ch)
                if info is None:
                    continue  # not typeable and no clipboard — drop it
                kc, shift, altgr = info
                mods = []
                if shift:
                    mods.append(self._shift_kc)
                if altgr:
                    mods.append(self._altgr_kc)
                plan.append((kc, mods))
        return plan

    def _tap_mods(self, keycode: int, mods: list[int]) -> None:
        for m in mods:
            self._xtst.XTestFakeKeyEvent(self._dpy_ctl, m, True, 0)
        self._xtst.XTestFakeKeyEvent(self._dpy_ctl, keycode, True, 0)
        self._xtst.XTestFakeKeyEvent(self._dpy_ctl, keycode, False, 0)
        for m in reversed(mods):
            self._xtst.XTestFakeKeyEvent(self._dpy_ctl, m, False, 0)

    # -- focus save/restore (for interactive input prompts) -----------------
    def get_focus(self):
        win = c_ulong()
        revert = c_int()
        self._x11.XGetInputFocus(self._dpy_ctl, byref(win), byref(revert))
        return (win.value, revert.value)

    def set_focus(self, target) -> None:
        win, revert = target
        if win in (0, 1):  # None / PointerRoot — nothing to restore to
            return
        self._x11.XSetInputFocus(self._dpy_ctl, win, revert, 0)
        self._x11.XSync(self._dpy_ctl, False)

    def _send_paste(self) -> None:
        self._xtst.XTestFakeKeyEvent(self._dpy_ctl, self._ctrl_kc, True, 0)
        self._xtst.XTestFakeKeyEvent(self._dpy_ctl, self._v_kc, True, 0)
        self._xtst.XTestFakeKeyEvent(self._dpy_ctl, self._v_kc, False, 0)
        self._xtst.XTestFakeKeyEvent(self._dpy_ctl, self._ctrl_kc, False, 0)
        self._x11.XFlush(self._dpy_ctl)

    def _tap(self, keycode: int) -> None:
        self._xtst.XTestFakeKeyEvent(self._dpy_ctl, keycode, True, 0)
        self._xtst.XTestFakeKeyEvent(self._dpy_ctl, keycode, False, 0)

