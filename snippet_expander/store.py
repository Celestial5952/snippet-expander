"""Persistence for combos and groups (JSON in the XDG data dir)."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Callable

from .models import Combo, Group
from . import APP_ID


def _data_dir() -> Path:
    base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return Path(base) / APP_ID


class Store:
    """Loads/saves combos and groups and notifies listeners on change."""

    def __init__(self, path: Path | None = None):
        self.path = path or (_data_dir() / "combos.json")
        self.groups: list[Group] = []
        self.combos: list[Combo] = []
        self._listeners: list[Callable[[], None]] = []
        self.load()

    # -- change notification ------------------------------------------------
    def connect(self, callback: Callable[[], None]) -> None:
        self._listeners.append(callback)

    def _notify(self) -> None:
        for cb in list(self._listeners):
            cb()

    # -- persistence --------------------------------------------------------
    def load(self) -> None:
        if not self.path.exists():
            self._seed_defaults()
            self.save()
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            self.groups, self.combos = [], []
            return
        self.groups = [Group.from_dict(g) for g in raw.get("groups", [])]
        self.combos = [Combo.from_dict(c) for c in raw.get("combos", [])]

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "version": 1,
            "groups": [g.to_dict() for g in self.groups],
            "combos": [c.to_dict() for c in self.combos],
        }
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)
        self._notify()

    def _seed_defaults(self) -> None:
        general = Group(name="General")
        self.groups = [general]
        self.combos = [
            Combo(
                trigger=";sig",
                replacement="Best regards,\nStephen",
                group_id=general.uuid,
            ),
            Combo(
                trigger=";date",
                replacement="{date}",
                group_id=general.uuid,
            ),
            Combo(
                trigger=";addr",
                replacement="123 Example Street\nSpringfield",
                group_id=general.uuid,
            ),
        ]

    # -- combo CRUD ---------------------------------------------------------
    def add_combo(self, combo: Combo) -> None:
        self.combos.append(combo)
        self.save()

    def update_combo(self, combo: Combo) -> None:
        combo.touch()
        for i, existing in enumerate(self.combos):
            if existing.uuid == combo.uuid:
                self.combos[i] = combo
                break
        else:
            self.combos.append(combo)
        self.save()

    def remove_combo(self, combo: Combo) -> None:
        self.combos = [c for c in self.combos if c.uuid != combo.uuid]
        self.save()

    def combos_in_group(self, group_id: str | None) -> list[Combo]:
        if group_id is None:
            return list(self.combos)
        return [c for c in self.combos if c.group_id == group_id]

    # -- group CRUD ---------------------------------------------------------
    def add_group(self, group: Group) -> None:
        self.groups.append(group)
        self.save()

    def update_group(self, group: Group) -> None:
        for i, existing in enumerate(self.groups):
            if existing.uuid == group.uuid:
                self.groups[i] = group
                break
        self.save()

    def remove_group(self, group: Group) -> None:
        # Orphan the combos of the removed group rather than deleting them.
        for c in self.combos:
            if c.group_id == group.uuid:
                c.group_id = None
        self.groups = [g for g in self.groups if g.uuid != group.uuid]
        self.save()

    def group_by_id(self, group_id: str | None) -> Group | None:
        return next((g for g in self.groups if g.uuid == group_id), None)

    # -- active combos for the engine --------------------------------------
    def active_combos(self) -> list[Combo]:
        enabled_groups = {g.uuid for g in self.groups if g.enabled}
        result = []
        for c in self.combos:
            if not c.enabled or not c.trigger:
                continue
            if c.group_id is not None and c.group_id not in enabled_groups:
                continue
            result.append(c)
        return result
