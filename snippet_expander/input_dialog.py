"""Standalone prompt window for combos containing {input:Label} fields.

It's a top-level Adw.Window (not an Adw.Dialog) so it can appear even when the
main window is closed and the app is running in the background.
"""

from __future__ import annotations

from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk, Gdk  # noqa: E402


class InputDialog(Adw.Window):
    def __init__(
        self,
        title: str,
        labels: list[str],
        on_submit: Callable[[dict[str, str]], None],
        on_cancel: Callable[[], None],
    ):
        super().__init__()
        self._on_submit = on_submit
        self._on_cancel = on_cancel
        self._entries: dict[str, Adw.EntryRow] = {}
        self._done = False

        self.set_title(title or "Snippet Input")
        self.set_default_size(440, -1)
        self.set_resizable(True)

        toolbar = Adw.ToolbarView()
        header = Adw.HeaderBar()
        cancel = Gtk.Button(label="Cancel")
        cancel.connect("clicked", lambda *_: self._cancel())
        header.pack_start(cancel)
        insert = Gtk.Button(label="Insert")
        insert.add_css_class("suggested-action")
        insert.connect("clicked", lambda *_: self._submit())
        header.pack_end(insert)
        toolbar.add_top_bar(header)

        page = Adw.PreferencesPage()
        group = Adw.PreferencesGroup(
            title="Fill in the snippet",
            description=title,
        )
        for label in labels:
            row = Adw.EntryRow(title=label)
            row.connect("entry-activated", lambda *_: self._submit())
            group.add(row)
            self._entries[label] = row
        page.add(group)
        toolbar.set_content(page)
        self.set_content(toolbar)

        key = Gtk.EventControllerKey()
        key.connect("key-pressed", self._on_key)
        self.add_controller(key)
        self.connect("close-request", self._on_close_request)

    def present_focused(self) -> None:
        self.present()
        # Focus the first entry so the user can type immediately.
        first = next(iter(self._entries.values()), None)
        if first is not None:
            first.grab_focus()

    def _on_key(self, _ctrl, keyval, _keycode, _state):
        if keyval == Gdk.KEY_Escape:
            self._cancel()
            return True
        return False

    def _values(self) -> dict[str, str]:
        return {label: row.get_text() for label, row in self._entries.items()}

    def _submit(self):
        if self._done:
            return
        self._done = True
        values = self._values()
        self.close()
        self._on_submit(values)

    def _cancel(self):
        if self._done:
            return
        self._done = True
        self.close()
        self._on_cancel()

    def _on_close_request(self, *_):
        if not self._done:
            self._done = True
            self._on_cancel()
        return False
