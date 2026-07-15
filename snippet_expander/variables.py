"""Expand placeholder variables inside a replacement string.

Supported placeholders:
  {date}            current date (locale short form)
  {date:%Y-%m-%d}   current date with a custom strftime format
  {time}            current time (locale short form)
  {time:%H:%M}      current time with a custom strftime format
  {clipboard}       current clipboard contents (provided by the caller)
  {cursor}          final caret position after expansion
  {input:Label}     prompt the user for a value when the combo fires
  {{ }}             literal braces

The result is an ``Expansion`` describing the text to inject and, if a
``{cursor}`` marker was present, how many characters the caret should move
back from the end of the injected text.
"""

from __future__ import annotations

import datetime as _dt
import re
from dataclasses import dataclass, field
from typing import Callable

_TOKEN = re.compile(r"\{\{|\}\}|\{([a-zA-Z_]+)(?::([^}]*))?\}")

CURSOR_SENTINEL = "\x00CURSOR\x00"


@dataclass
class Expansion:
    text: str
    cursor_back: int = 0  # how many chars to move the caret left, from the end
    inputs: list[str] = field(default_factory=list)  # labels prompted for


def find_inputs(template: str) -> list[str]:
    """Return the ordered, de-duplicated list of {input:Label} labels."""
    labels: list[str] = []
    for m in _TOKEN.finditer(template):
        if (m.group(1) or "").lower() == "input":
            label = (m.group(2) or "").strip()
            if label and label not in labels:
                labels.append(label)
    return labels


def expand(
    template: str,
    clipboard_getter: Callable[[], str] | None = None,
    now: _dt.datetime | None = None,
    inputs: dict[str, str] | None = None,
) -> Expansion:
    now = now or _dt.datetime.now()
    inputs = inputs or {}
    used_inputs: list[str] = []

    def repl(m: re.Match) -> str:
        tok = m.group(0)
        if tok == "{{":
            return "{"
        if tok == "}}":
            return "}"
        name = (m.group(1) or "").lower()
        arg = m.group(2)
        if name == "date":
            return now.strftime(arg) if arg else now.strftime("%x")
        if name == "time":
            return now.strftime(arg) if arg else now.strftime("%X")
        if name == "clipboard":
            return clipboard_getter() if clipboard_getter else ""
        if name == "cursor":
            return CURSOR_SENTINEL
        if name == "input":
            label = (arg or "").strip()
            if label not in used_inputs:
                used_inputs.append(label)
            return inputs.get(label, "")
        # Unknown placeholder: leave it untouched so the user notices.
        return tok

    text = _TOKEN.sub(repl, template)

    cursor_back = 0
    idx = text.find(CURSOR_SENTINEL)
    if idx != -1:
        # Only the first {cursor} is honoured; strip any extras.
        text = text.replace(CURSOR_SENTINEL, "", 1)
        cursor_back = len(text) - idx
        text = text.replace(CURSOR_SENTINEL, "")
    return Expansion(text=text, cursor_back=cursor_back, inputs=used_inputs)
