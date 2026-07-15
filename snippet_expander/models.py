"""Data models for combos (trigger/replacement pairs) and groups."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field, asdict
from typing import Any


def _now() -> float:
    return time.time()


@dataclass
class Combo:
    """A single text-replacement rule: type ``trigger`` -> get ``replacement``."""

    trigger: str = ""
    replacement: str = ""
    group_id: str | None = None
    enabled: bool = True
    case_sensitive: bool = False
    # When True, the trigger only fires if it is preceded by a word boundary
    # (start of buffer or a non-word character), Beeftext-style.
    word_boundary: bool = False
    uuid: str = field(default_factory=lambda: str(uuid.uuid4()))
    created: float = field(default_factory=_now)
    updated: float = field(default_factory=_now)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Combo":
        known = {f for f in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        return cls(**{k: v for k, v in data.items() if k in known})

    def touch(self) -> None:
        self.updated = _now()


@dataclass
class Group:
    """A named collection of combos (a folder)."""

    name: str = "New Group"
    enabled: bool = True
    uuid: str = field(default_factory=lambda: str(uuid.uuid4()))

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Group":
        known = {f for f in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        return cls(**{k: v for k, v in data.items() if k in known})
