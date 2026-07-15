"""Lightweight JSON-backed application preferences.

(Kept separate from GSettings so the app runs from source with no schema
compilation; can migrate to GSettings when packaged.)"""

from __future__ import annotations

import json
import os
from pathlib import Path

from . import APP_ID

DEFAULTS = {
    "enabled": True,            # global expansion on/off
    "backend": "auto",         # auto | x11 | evdev
    "injection": "type",       # type | paste
    "run_in_background": True,  # keep running after the window is closed
    "show_tray": True,         # show a system-tray indicator
}


def _config_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return Path(base) / APP_ID


class Config:
    def __init__(self, path: Path | None = None):
        self.path = path or (_config_dir() / "settings.json")
        self._data = dict(DEFAULTS)
        self.load()

    def load(self) -> None:
        try:
            self._data.update(json.loads(self.path.read_text(encoding="utf-8")))
        except (OSError, json.JSONDecodeError):
            pass

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self._data, indent=2), encoding="utf-8")

    def get(self, key: str):
        return self._data.get(key, DEFAULTS.get(key))

    def set(self, key: str, value) -> None:
        self._data[key] = value
        self.save()
