"""Preferences dialog (Adw.PreferencesDialog)."""

from __future__ import annotations

from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk  # noqa: E402

from .config import Config
from . import autostart

_BACKENDS = [("Automatic", "auto"), ("X11 (XTEST)", "x11"), ("Wayland (evdev)", "evdev")]
_INJECTION = [("Type characters", "type"), ("Paste via clipboard", "paste")]


class PreferencesDialog(Adw.PreferencesDialog):
    def __init__(self, config: Config, on_change: Callable[[str, object], None]):
        super().__init__()
        self._config = config
        self._on_change = on_change
        self.set_title("Preferences")

        page = Adw.PreferencesPage(title="General", icon_name="preferences-system-symbolic")

        general = Adw.PreferencesGroup(title="Expansion")
        self._enabled = Adw.SwitchRow(
            title="Enable text expansion",
            subtitle="Turn all combos on or off globally",
        )
        self._enabled.set_active(bool(config.get("enabled")))
        self._enabled.connect("notify::active", self._on_enabled)
        general.add(self._enabled)

        self._background = Adw.SwitchRow(
            title="Keep running in the background",
            subtitle="Stay active after the window is closed",
        )
        self._background.set_active(bool(config.get("run_in_background")))
        self._background.connect(
            "notify::active",
            lambda row, _: self._set("run_in_background", row.get_active()),
        )
        general.add(self._background)

        self._tray = Adw.SwitchRow(
            title="Show tray icon",
            subtitle="Add a system-tray indicator to pause or quit",
        )
        self._tray.set_active(bool(config.get("show_tray")))
        self._tray.connect(
            "notify::active",
            lambda row, _: self._set("show_tray", row.get_active()),
        )
        general.add(self._tray)

        self._autostart = Adw.SwitchRow(
            title="Launch at login",
            subtitle="Start automatically when you log in",
        )
        self._autostart.set_active(autostart.is_enabled())
        self._autostart.connect("notify::active", self._on_autostart)
        general.add(self._autostart)
        page.add(general)

        advanced = Adw.PreferencesGroup(
            title="Input backend",
            description="How keystrokes are captured and injected. "
            "The Wayland backend requires extra permissions.",
        )
        self._backend = self._combo_row("Backend", _BACKENDS, str(config.get("backend")))
        self._backend.connect("notify::selected", self._on_backend)
        advanced.add(self._backend)

        self._injection = self._combo_row("Injection method", _INJECTION, str(config.get("injection")))
        self._injection.connect("notify::selected", self._on_injection)
        advanced.add(self._injection)
        page.add(advanced)

        self.add(page)

    def _combo_row(self, title, options, current) -> Adw.ComboRow:
        row = Adw.ComboRow(title=title)
        model = Gtk.StringList()
        self._store_values = getattr(self, "_store_values", {})
        values = []
        selected = 0
        for i, (label, value) in enumerate(options):
            model.append(label)
            values.append(value)
            if value == current:
                selected = i
        row.set_model(model)
        row.set_selected(selected)
        self._store_values[title] = values
        return row

    def _set(self, key, value):
        self._config.set(key, value)
        self._on_change(key, value)

    def _on_enabled(self, row, _):
        self._set("enabled", row.get_active())

    def _on_autostart(self, row, _):
        autostart.set_enabled(row.get_active())

    def _on_backend(self, row, _):
        self._set("backend", self._store_values["Backend"][row.get_selected()])

    def _on_injection(self, row, _):
        self._set("injection", self._store_values["Injection method"][row.get_selected()])
