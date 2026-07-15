"""Combo editor dialog (Adw.Dialog)."""

from __future__ import annotations

from typing import Callable

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk, Gio, GLib  # noqa: E402

from .models import Combo, Group

_VARIABLES = [
    ("Date", "{date}"),
    ("Time", "{time}"),
    ("Date (custom)", "{date:%Y-%m-%d}"),
    ("Clipboard", "{clipboard}"),
    ("Cursor position", "{cursor}"),
]


class ComboEditor(Adw.Dialog):
    def __init__(
        self,
        combo: Combo | None,
        groups: list[Group],
        on_save: Callable[[Combo], None],
    ):
        super().__init__()
        self._is_new = combo is None
        self._combo = combo or Combo()
        self._groups = groups
        self._on_save = on_save

        self.set_title("New Combo" if self._is_new else "Edit Combo")
        self.set_content_width(520)
        self.set_content_height(560)

        toolbar = Adw.ToolbarView()
        header = Adw.HeaderBar()
        cancel = Gtk.Button(label="Cancel")
        cancel.connect("clicked", lambda *_: self.close())
        header.pack_start(cancel)
        self._save_btn = Gtk.Button(label="Save")
        self._save_btn.add_css_class("suggested-action")
        self._save_btn.connect("clicked", self._on_save_clicked)
        header.pack_end(self._save_btn)
        toolbar.add_top_bar(header)

        page = Adw.PreferencesPage()

        # -- Trigger & group --------------------------------------------
        grp = Adw.PreferencesGroup()
        self._trigger = Adw.EntryRow(title="Trigger")
        self._trigger.set_text(self._combo.trigger)
        self._trigger.connect("changed", lambda *_: self._update_save_sensitivity())
        grp.add(self._trigger)

        self._group_row = Adw.ComboRow(title="Group")
        names = Gtk.StringList()
        self._group_ids: list[str | None] = [None]
        names.append("Ungrouped")
        selected = 0
        for i, g in enumerate(groups, start=1):
            names.append(g.name)
            self._group_ids.append(g.uuid)
            if g.uuid == self._combo.group_id:
                selected = i
        self._group_row.set_model(names)
        self._group_row.set_selected(selected)
        grp.add(self._group_row)
        page.add(grp)

        # -- Replacement -------------------------------------------------
        rgrp = Adw.PreferencesGroup(title="Replacement")
        insert_btn = Gtk.MenuButton(icon_name="list-add-symbolic")
        insert_btn.set_tooltip_text("Insert variable")
        insert_btn.set_menu_model(self._variable_menu())
        rgrp.set_header_suffix(insert_btn)

        scroller = Gtk.ScrolledWindow()
        scroller.set_min_content_height(200)
        scroller.set_policy(Gtk.PolicyType.AUTOMATIC, Gtk.PolicyType.AUTOMATIC)
        scroller.add_css_class("card")
        self._text = Gtk.TextView()
        self._text.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)
        self._text.set_top_margin(8)
        self._text.set_bottom_margin(8)
        self._text.set_left_margin(8)
        self._text.set_right_margin(8)
        self._text.get_buffer().set_text(self._combo.replacement)
        scroller.set_child(self._text)
        rgrp.add(scroller)
        page.add(rgrp)

        # -- Options -----------------------------------------------------
        ogrp = Adw.PreferencesGroup(title="Options")
        self._enabled = Adw.SwitchRow(title="Enabled")
        self._enabled.set_active(self._combo.enabled)
        ogrp.add(self._enabled)
        self._case = Adw.SwitchRow(
            title="Case sensitive",
            subtitle="Trigger must match capitalisation exactly",
        )
        self._case.set_active(self._combo.case_sensitive)
        ogrp.add(self._case)
        self._word = Adw.SwitchRow(
            title="Require word boundary",
            subtitle="Only fire when preceded by a space or punctuation",
        )
        self._word.set_active(self._combo.word_boundary)
        ogrp.add(self._word)
        page.add(ogrp)

        toolbar.set_content(page)
        self.set_child(toolbar)

        # Action to insert a variable at the cursor.
        actions = Gio.SimpleActionGroup()
        insert_action = Gio.SimpleAction.new("insert", GLib.VariantType.new("s"))
        insert_action.connect("activate", self._on_insert_variable)
        actions.add_action(insert_action)
        self.insert_action_group("editor", actions)

        self._update_save_sensitivity()

    def _variable_menu(self) -> Gio.Menu:
        menu = Gio.Menu()
        for label, token in _VARIABLES:
            item = Gio.MenuItem.new(label, None)
            item.set_action_and_target_value(
                "editor.insert", GLib.Variant("s", token)
            )
            menu.append_item(item)
        return menu

    def _on_insert_variable(self, _action, param) -> None:
        token = param.get_string()
        buf = self._text.get_buffer()
        buf.insert_at_cursor(token)
        self._text.grab_focus()

    def _update_save_sensitivity(self) -> None:
        self._save_btn.set_sensitive(bool(self._trigger.get_text().strip()))

    def _on_save_clicked(self, *_):
        buf = self._text.get_buffer()
        start, end = buf.get_bounds()
        self._combo.trigger = self._trigger.get_text()
        self._combo.replacement = buf.get_text(start, end, True)
        self._combo.enabled = self._enabled.get_active()
        self._combo.case_sensitive = self._case.get_active()
        self._combo.word_boundary = self._word.get_active()
        self._combo.group_id = self._group_ids[self._group_row.get_selected()]
        self._on_save(self._combo)
        self.close()
