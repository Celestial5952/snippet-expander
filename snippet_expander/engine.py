"""The backend-agnostic expansion engine.

The engine maintains a rolling buffer of recently typed characters and, on each
new character, checks whether the buffer now ends with a known trigger.  When it
does, it asks the injector to delete the trigger and type the replacement.

Input backends feed the engine via :meth:`on_char`, :meth:`on_backspace` and
:meth:`on_reset`.  The engine calls back into an *injector* to perform the
actual text replacement, keeping it independent of X11/Wayland specifics.
"""

from __future__ import annotations

from typing import Callable, Protocol

from .models import Combo
from . import variables

MAX_BUFFER = 128


class Injector(Protocol):
    def replace(self, backspaces: int, text: str, cursor_back: int) -> None:
        """Delete ``backspaces`` chars, type ``text``, then move the caret
        ``cursor_back`` characters to the left."""


def _is_word_char(ch: str) -> bool:
    return ch.isalnum() or ch == "_"


class ExpansionEngine:
    def __init__(
        self,
        injector: Injector,
        clipboard_getter: Callable[[], str] | None = None,
    ):
        self._injector = injector
        self._clipboard_getter = clipboard_getter
        self._buffer: str = ""
        self._combos: list[Combo] = []
        self.enabled: bool = True
        # Callback fired (from the input thread) after a successful expansion,
        # with the combo that fired.  Used by the UI for feedback/statistics.
        self.on_expanded: Callable[[Combo], None] | None = None
        # Callback fired (from the input thread) when a combo needs interactive
        # input: on_input_request(combo, labels).  The trigger has already been
        # deleted; the handler prompts the user and injects the result itself.
        self.on_input_request: Callable[[Combo, list[str]], None] | None = None

    # -- configuration ------------------------------------------------------
    def set_combos(self, combos: list[Combo]) -> None:
        # Longest triggers first so the most specific match wins.
        self._combos = sorted(combos, key=lambda c: len(c.trigger), reverse=True)

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = enabled
        if not enabled:
            self._buffer = ""

    def reset_buffer(self) -> None:
        self._buffer = ""

    # -- input events -------------------------------------------------------
    def on_char(self, ch: str) -> None:
        if not self.enabled or not ch:
            return
        self._buffer = (self._buffer + ch)[-MAX_BUFFER:]
        self._try_match()

    def on_backspace(self) -> None:
        self._buffer = self._buffer[:-1]

    def on_reset(self) -> None:
        """A navigation / word-break key (Enter, Tab, arrows, Esc, …)."""
        self._buffer = ""

    # -- matching -----------------------------------------------------------
    def _try_match(self) -> None:
        buf = self._buffer
        buf_lower = buf.lower()
        for combo in self._combos:
            trig = combo.trigger
            if not trig:
                continue
            hay = buf if combo.case_sensitive else buf_lower
            needle = trig if combo.case_sensitive else trig.lower()
            if not hay.endswith(needle):
                continue
            if combo.word_boundary:
                before_idx = len(buf) - len(trig) - 1
                if before_idx >= 0 and _is_word_char(buf[before_idx]):
                    continue
            self._fire(combo)
            return

    def _fire(self, combo: Combo) -> None:
        self._buffer = ""
        labels = variables.find_inputs(combo.replacement)
        if labels and self.on_input_request is not None:
            # Delete the trigger now (target still focused), then hand off to the
            # UI to prompt for input and inject the result.
            self._injector.replace(backspaces=len(combo.trigger), text="", cursor_back=0)
            self.on_input_request(combo, labels)
            return
        expansion = variables.expand(combo.replacement, self._clipboard_getter)
        self._injector.replace(
            backspaces=len(combo.trigger),
            text=expansion.text,
            cursor_back=expansion.cursor_back,
        )
        if self.on_expanded:
            self.on_expanded(combo)
