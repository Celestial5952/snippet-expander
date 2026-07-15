"""Backend abstraction plus a factory that selects X11 vs. evdev at runtime."""

from __future__ import annotations

import os
from abc import ABC, abstractmethod
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..engine import ExpansionEngine


class ClipboardBridge:
    """Thread-safe clipboard access for the paste-injection path.

    ``stage(text)`` saves the current clipboard and puts ``text`` on it (blocking
    until done on the GTK main thread); ``restore()`` puts the saved value back
    after a short delay.  Provided by the application, which owns the GTK loop.
    """

    def __init__(self, stage, restore):
        self.stage = stage
        self.restore = restore


class InputBackend(ABC):
    """Captures global keystrokes (feeding an engine) and injects text.

    A backend is also the engine's *injector*: it implements :meth:`replace`.
    """

    name = "base"

    def __init__(self) -> None:
        self.engine: "ExpansionEngine | None" = None
        self.paused = False
        self.injection = "type"  # "type" | "paste"
        self.clipboard_bridge: ClipboardBridge | None = None

    def attach(self, engine: "ExpansionEngine") -> None:
        self.engine = engine

    def set_paused(self, paused: bool) -> None:
        self.paused = paused

    def set_injection(self, mode: str) -> None:
        self.injection = mode if mode in ("type", "paste") else "type"

    def set_clipboard_bridge(self, bridge: "ClipboardBridge | None") -> None:
        self.clipboard_bridge = bridge

    def _paste_available(self) -> bool:
        return self.clipboard_bridge is not None

    def _paste_text(self, text: str) -> bool:
        """Stage the text on the clipboard, send the paste shortcut, restore."""
        bridge = self.clipboard_bridge
        if bridge is None:
            return False
        bridge.stage(text)
        self._send_paste()
        bridge.restore()
        return True

    def _send_paste(self) -> None:
        """Synthesise the paste shortcut (Ctrl+V). Overridden per backend."""
        raise NotImplementedError

    @abstractmethod
    def start(self) -> None:
        ...

    @abstractmethod
    def stop(self) -> None:
        ...

    @abstractmethod
    def replace(self, backspaces: int, text: str, cursor_back: int) -> None:
        ...

    # Backends may override to report why they cannot run (missing perms, etc.).
    @staticmethod
    def check_availability() -> tuple[bool, str]:
        return True, ""


class FakeBackend(InputBackend):
    """A headless backend for tests: no real capture or injection.

    ``feed(text)`` simulates typing; recorded ``replace`` calls and the running
    ``output`` string let tests assert on expansion behaviour.
    """

    name = "fake"

    def __init__(self) -> None:
        super().__init__()
        self.replacements: list[tuple[int, str, int]] = []
        self.output: str = ""

    def start(self) -> None:  # pragma: no cover - nothing to start
        pass

    def stop(self) -> None:  # pragma: no cover - nothing to stop
        pass

    def feed(self, text: str) -> None:
        assert self.engine is not None
        for ch in text:
            if ch == "\n":
                self.engine.on_reset()
                self.output += ch
            elif ch == "\b":
                self.engine.on_backspace()
                self.output = self.output[:-1]
            else:
                self.output += ch
                self.engine.on_char(ch)

    def replace(self, backspaces: int, text: str, cursor_back: int) -> None:
        self.replacements.append((backspaces, text, cursor_back))
        if backspaces:
            self.output = self.output[:-backspaces]
        self.output += text


def available_backends() -> list[str]:
    backends = []
    try:
        from .x11 import X11Backend  # noqa: F401

        backends.append("x11")
    except Exception:
        pass
    try:
        from .evdev import EvdevBackend  # noqa: F401

        backends.append("evdev")
    except Exception:
        pass
    return backends


def create_backend(preferred: str = "auto") -> InputBackend:
    """Create the best available backend.

    ``preferred`` may be ``"auto"``, ``"x11"``, ``"evdev"`` or ``"fake"``.
    """
    session = (os.environ.get("XDG_SESSION_TYPE") or "").lower()

    order: list[str]
    if preferred == "x11":
        order = ["x11"]
    elif preferred == "evdev":
        order = ["evdev"]
    elif preferred == "fake":
        order = ["fake"]
    elif session == "wayland":
        order = ["evdev", "x11"]
    else:  # x11 or unknown
        order = ["x11", "evdev"]

    errors = []
    for name in order:
        try:
            if name == "x11":
                from .x11 import X11Backend

                return X11Backend()
            if name == "evdev":
                from .evdev import EvdevBackend

                return EvdevBackend()
            if name == "fake":
                return FakeBackend()
        except Exception as exc:  # pragma: no cover - platform dependent
            errors.append(f"{name}: {exc}")
    raise RuntimeError("No usable input backend. Tried -> " + "; ".join(errors))
