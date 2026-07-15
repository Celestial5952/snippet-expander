"""System-tray helper — a SEPARATE GTK3 process.

AyatanaAppIndicator3 is a GTK3 library and cannot be loaded into the main GTK4
process.  This helper runs standalone and drives the main application over
D-Bus using its exported ``Gio.Application`` action group, so no direct linkage
between the two GTK versions is needed.

Run indirectly (spawned by the app) via: python3 -m snippet_expander.tray_helper
"""

from __future__ import annotations

import sys

import gi

gi.require_version("Gtk", "3.0")
try:
    gi.require_version("AyatanaAppIndicator3", "0.1")
    from gi.repository import AyatanaAppIndicator3 as AppIndicator
except (ValueError, ImportError):
    try:
        gi.require_version("AppIndicator3", "0.1")
        from gi.repository import AppIndicator3 as AppIndicator
    except (ValueError, ImportError):
        print("[tray] no AppIndicator available; tray disabled", file=sys.stderr)
        raise SystemExit(0)

from gi.repository import Gtk, Gio, GLib  # noqa: E402

from . import APP_ID

OBJECT_PATH = "/" + APP_ID.replace(".", "/")


class Tray:
    def __init__(self):
        self._bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self._actions = Gio.DBusActionGroup.get(self._bus, APP_ID, OBJECT_PATH)
        self._suppress = False
        self._sync_attempts = 0

        self._indicator = AppIndicator.Indicator.new(
            APP_ID,
            "input-keyboard-symbolic",
            AppIndicator.IndicatorCategory.APPLICATION_STATUS,
        )
        self._indicator.set_status(AppIndicator.IndicatorStatus.ACTIVE)
        self._indicator.set_title("Snippet Expander")
        self._indicator.set_menu(self._build_menu())

        # Reflect the app's enabled state in the checkbox.
        self._actions.connect("action-state-changed", self._on_state_changed)
        GLib.timeout_add(200, self._sync_state)

        # Exit the tray when the main application leaves the bus.
        Gio.bus_watch_name(
            Gio.BusType.SESSION, APP_ID, Gio.BusNameWatcherFlags.NONE,
            None, self._on_app_vanished,
        )

    def _build_menu(self) -> Gtk.Menu:
        menu = Gtk.Menu()

        open_item = Gtk.MenuItem(label="Open Snippet Expander")
        open_item.connect("activate", lambda *_: self._activate("open"))
        menu.append(open_item)

        menu.append(Gtk.SeparatorMenuItem())

        self._enabled_item = Gtk.CheckMenuItem(label="Enable expansion")
        self._enabled_item.connect("toggled", self._on_toggle_enabled)
        menu.append(self._enabled_item)

        menu.append(Gtk.SeparatorMenuItem())

        quit_item = Gtk.MenuItem(label="Quit")
        quit_item.connect("activate", lambda *_: self._activate("quit"))
        menu.append(quit_item)

        menu.show_all()
        return menu

    def _activate(self, action: str) -> None:
        self._actions.activate_action(action, None)

    def _on_toggle_enabled(self, _item) -> None:
        if self._suppress:
            return
        # Toggling a boolean stateful action = activate with no parameter.
        self._actions.activate_action("enabled", None)

    def _sync_state(self) -> bool:
        # The D-Bus action group populates asynchronously; keep polling until the
        # "enabled" state is available so the checkbox starts in sync (otherwise
        # the first click just corrects the mismatch and appears to do nothing).
        state = self._actions.get_action_state("enabled")
        if state is None:
            self._sync_attempts += 1
            return self._sync_attempts < 50  # retry (~10s) then give up
        self._suppress = True
        self._enabled_item.set_active(state.get_boolean())
        self._suppress = False
        return False  # synced — stop polling

    def _on_state_changed(self, _group, name, value) -> None:
        if name == "enabled":
            self._suppress = True
            self._enabled_item.set_active(value.get_boolean())
            self._suppress = False

    def _on_app_vanished(self, *_):
        Gtk.main_quit()


def main() -> int:
    Tray()
    Gtk.main()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
