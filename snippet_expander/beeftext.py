"""Import Beeftext combo files, translating their syntax to ours.

Beeftext stores combos as JSON with a ``combos`` list (keyword / snippet / …) and
uses ``#{...}`` placeholders with Qt-style date formats.  This module converts a
parsed Beeftext document into our :class:`~snippet_expander.models.Group` and
:class:`~snippet_expander.models.Combo` objects, rewriting:

  #{date}                 -> {date}
  #{time}                 -> {time}
  #{dateTime:MM-dd-yyyy}  -> {date:%m-%d-%Y}   (Qt format -> strftime)
  #{clipboard}            -> {clipboard}
  #{cursor}               -> {cursor}
  #{input:Label}          -> {input:Label}

Literal braces in the snippet are escaped ({ -> {{) so our parser leaves them
alone. Unknown ``#{...}`` tokens are passed through as visible literal text.
"""

from __future__ import annotations

import re

from .models import Combo, Group

_BT_TOKEN = re.compile(r"#\{([^{}]*)\}")

# Qt date/time format tokens -> strftime, longest-first so greedy runs match.
_QT_TOKENS = [
    ("dddd", "%A"), ("ddd", "%a"), ("dd", "%d"), ("d", "%-d"),
    ("MMMM", "%B"), ("MMM", "%b"), ("MM", "%m"), ("M", "%-m"),
    ("yyyy", "%Y"), ("yy", "%y"),
    ("HH", "%H"), ("H", "%-H"),
    ("hh", "%I"), ("h", "%-I"),
    ("mm", "%M"), ("m", "%-M"),
    ("ss", "%S"), ("s", "%-S"),
    ("AP", "%p"), ("A", "%p"), ("ap", "%p"), ("a", "%p"),
    ("t", "%Z"),
]
_QT_RE = re.compile("|".join(tok for tok, _ in _QT_TOKENS))
_QT_MAP = dict(_QT_TOKENS)


def qt_format_to_strftime(fmt: str) -> str:
    """Convert a Qt QDateTime format string to a strftime format string.

    Runs of format letters are converted; any other character (spaces, ``-``,
    ``:``, ``|`` …) is passed through literally. A literal ``%`` is escaped.
    """
    fmt = fmt.replace("%", "%%")
    return _QT_RE.sub(lambda m: _QT_MAP[m.group(0)], fmt)


def _escape_literal(text: str) -> str:
    return text.replace("{", "{{").replace("}", "}}")


def translate_snippet(snippet: str) -> str:
    """Rewrite a Beeftext snippet to our placeholder syntax."""
    out: list[str] = []
    pos = 0
    for m in _BT_TOKEN.finditer(snippet):
        out.append(_escape_literal(snippet[pos:m.start()]))
        out.append(_translate_token(m.group(1)))
        pos = m.end()
    out.append(_escape_literal(snippet[pos:]))
    return "".join(out)


def _translate_token(inner: str) -> str:
    name, _, arg = inner.partition(":")
    name = name.strip()
    low = name.lower()
    if low in ("date", "time", "datetime"):
        if arg:
            return "{date:%s}" % qt_format_to_strftime(arg)
        return "{time}" if low == "time" else "{date}"
    if low == "clipboard":
        return "{clipboard}"
    if low == "cursor":
        return "{cursor}"
    if low == "input":
        # Labels may contain spaces/punctuation but not braces.
        return "{input:%s}" % arg.strip().replace("{", "").replace("}", "")
    # Unknown token — keep it visible as literal text.
    return _escape_literal("#{%s}" % inner)


def import_document(raw: dict) -> tuple[list[Group], list[Combo]]:
    """Convert a parsed Beeftext JSON document into groups + combos."""
    groups: list[Group] = []
    group_by_bt_id: dict[str, str] = {}
    for g in raw.get("groups", []) or []:
        name = g.get("name") or "Imported"
        group = Group(name=name)
        groups.append(group)
        bt_id = g.get("uuid") or g.get("name")
        if bt_id:
            group_by_bt_id[bt_id] = group.uuid

    combos: list[Combo] = []
    for c in raw.get("combos", []) or []:
        trigger = c.get("keyword") or c.get("trigger") or ""
        if not trigger:
            continue
        snippet = c.get("snippet") or c.get("replacement") or ""
        # Beeftext group linkage may be a uuid or an index; be tolerant.
        bt_group = c.get("group")
        group_id = group_by_bt_id.get(bt_group) if isinstance(bt_group, str) else None
        combos.append(
            Combo(
                trigger=trigger,
                replacement=translate_snippet(snippet),
                group_id=group_id,
                enabled=bool(c.get("enabled", True)),
                case_sensitive=bool(c.get("caseSensitivity", 0)),
            )
        )
    return groups, combos


def looks_like_beeftext(raw) -> bool:
    return (
        isinstance(raw, dict)
        and "combos" in raw
        and ("fileFormatVersion" in raw or "keyword" in (raw["combos"] or [{}])[0])
    )
