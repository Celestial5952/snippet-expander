"""Manage a launch-at-login autostart entry (~/.config/autostart)."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

from . import APP_ID


def _autostart_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return Path(base) / "autostart" / f"{APP_ID}.desktop"


def _exec_command() -> str:
    """Prefer an installed launcher; fall back to running from source."""
    installed = shutil.which("snippet-expander")
    if installed:
        return installed
    # Run-from-source: embed the checkout path so it works with no cwd/env.
    pkg_dir = Path(__file__).resolve().parent.parent
    return f"env PYTHONPATH={pkg_dir} {sys.executable} -m snippet_expander"


def is_enabled() -> bool:
    return _autostart_path().exists()


def set_enabled(enabled: bool) -> None:
    path = _autostart_path()
    if enabled:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            "[Desktop Entry]\n"
            "Type=Application\n"
            "Name=Snippet Expander\n"
            f"Icon={APP_ID}\n"
            f"Exec={_exec_command()} --gapplication-service\n"
            "Terminal=false\n"
            "X-GNOME-Autostart-enabled=true\n",
            encoding="utf-8",
        )
    else:
        path.unlink(missing_ok=True)
