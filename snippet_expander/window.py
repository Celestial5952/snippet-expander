"""Main application window: groups sidebar + combos list."""

from __future__ import annotations

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gtk, Gio, GLib, GObject  # noqa: E402

from .models import Combo, Group
from .store import Store
from .editor import ComboEditor

ALL_COMBOS = "\x00all"


class MainWindow(Adw.ApplicationWindow):
    def __init__(self, app, store: Store):
        super().__init__(application=app)
        self._app = app
        self._store = store
        self._selected_group: str | None = ALL_COMBOS
        self._search_text = ""

        self.set_title("Snippet Expander")
        self.set_default_size(900, 620)

        self._toasts = Adw.ToastOverlay()
        self.set_content(self._toasts)

        self._split = Adw.NavigationSplitView()
        self._split.set_sidebar(self._build_sidebar())
        self._split.set_content(self._build_content())
        self._toasts.set_child(self._split)

        store.connect(self._refresh)
        self._refresh()

    # -- sidebar (groups) ---------------------------------------------------
    def _build_sidebar(self) -> Adw.NavigationPage:
        toolbar = Adw.ToolbarView()
        header = Adw.HeaderBar()
        add_group = Gtk.Button(icon_name="folder-new-symbolic")
        add_group.set_tooltip_text("New group")
        add_group.connect("clicked", self._on_add_group)
        header.pack_start(add_group)

        menu_btn = Gtk.MenuButton(icon_name="open-menu-symbolic")
        menu_btn.set_menu_model(self._primary_menu())
        header.pack_end(menu_btn)
        toolbar.add_top_bar(header)

        self._group_list = Gtk.ListBox()
        self._group_list.add_css_class("navigation-sidebar")
        self._group_list.connect("row-selected", self._on_group_selected)
        scroller = Gtk.ScrolledWindow()
        scroller.set_child(self._group_list)
        scroller.set_vexpand(True)
        toolbar.set_content(scroller)

        page = Adw.NavigationPage(title="Groups", child=toolbar)
        page.set_tag("sidebar")
        return page

    def _primary_menu(self) -> Gio.Menu:
        menu = Gio.Menu()
        section = Gio.Menu()
        section.append("Enable expansion", "app.enabled")
        menu.append_section(None, section)
        io = Gio.Menu()
        io.append("Import Beeftext…", "app.import")
        io.append("Export…", "app.export")
        menu.append_section(None, io)
        end = Gio.Menu()
        end.append("Preferences", "app.preferences")
        end.append("Keyboard Shortcuts", "app.shortcuts")
        end.append("About Snippet Expander", "app.about")
        end.append("Quit", "app.quit")
        menu.append_section(None, end)
        return menu

    # -- content (combos) ---------------------------------------------------
    def _build_content(self) -> Adw.NavigationPage:
        toolbar = Adw.ToolbarView()
        self._content_header = Adw.HeaderBar()

        add_combo = Gtk.Button(icon_name="list-add-symbolic")
        add_combo.set_tooltip_text("New combo")
        add_combo.connect("clicked", self._on_add_combo)
        self._content_header.pack_start(add_combo)

        self._search_btn = Gtk.ToggleButton(icon_name="system-search-symbolic")
        self._search_btn.set_tooltip_text("Search")
        self._content_header.pack_end(self._search_btn)

        self._pause_btn = Gtk.ToggleButton(icon_name="media-playback-pause-symbolic")
        self._pause_btn.set_tooltip_text("Pause / resume expansion")
        self._pause_btn.set_action_name("app.enabled")
        self._content_header.pack_end(self._pause_btn)

        self._title_label = Adw.WindowTitle(title="All Combos", subtitle="")
        self._content_header.set_title_widget(self._title_label)
        toolbar.add_top_bar(self._content_header)

        # search bar
        self._search_bar = Gtk.SearchBar()
        self._search_entry = Gtk.SearchEntry()
        self._search_entry.set_hexpand(True)
        self._search_entry.connect("search-changed", self._on_search_changed)
        self._search_bar.set_child(self._search_entry)
        self._search_bar.connect_entry(self._search_entry)
        self._search_btn.bind_property(
            "active", self._search_bar, "search-mode-enabled",
            GObject.BindingFlags.BIDIRECTIONAL,
        )
        toolbar.add_top_bar(self._search_bar)

        self._stack = Gtk.Stack()
        self._combo_list = Gtk.ListBox()
        self._combo_list.set_selection_mode(Gtk.SelectionMode.NONE)
        self._combo_list.add_css_class("boxed-list")
        self._combo_list.connect("row-activated", self._on_row_activated)

        clamp = Adw.Clamp(margin_top=18, margin_bottom=18, margin_start=12, margin_end=12)
        clamp.set_child(self._combo_list)
        list_scroller = Gtk.ScrolledWindow()
        list_scroller.set_child(clamp)
        list_scroller.set_vexpand(True)
        self._stack.add_named(list_scroller, "list")

        self._empty = Adw.StatusPage(
            icon_name="edit-paste-symbolic",
            title="No Combos",
            description="Create a combo to start expanding text.",
        )
        empty_btn = Gtk.Button(label="New Combo")
        empty_btn.add_css_class("pill")
        empty_btn.add_css_class("suggested-action")
        empty_btn.set_halign(Gtk.Align.CENTER)
        empty_btn.connect("clicked", self._on_add_combo)
        self._empty.set_child(empty_btn)
        self._stack.add_named(self._empty, "empty")

        toolbar.set_content(self._stack)
        page = Adw.NavigationPage(title="Combos", child=toolbar)
        return page

    # -- refresh ------------------------------------------------------------
    def _refresh(self) -> None:
        self._refresh_groups()
        self._refresh_combos()

    def _refresh_groups(self) -> None:
        self._group_list.remove_all()
        all_row = self._make_group_row("All Combos", ALL_COMBOS, deletable=False)
        self._group_list.append(all_row)
        for g in self._store.groups:
            self._group_list.append(self._make_group_row(g.name, g.uuid, deletable=True, group=g))
        # Re-select current group.
        target = 0
        idx = 1
        for g in self._store.groups:
            if g.uuid == self._selected_group:
                target = idx
            idx += 1
        row = self._group_list.get_row_at_index(target)
        if row:
            self._group_list.select_row(row)

    def _make_group_row(self, name, group_id, deletable, group=None) -> Gtk.ListBoxRow:
        row = Adw.ActionRow(title=GLib.markup_escape_text(name))
        row._group_id = group_id
        icon = "inode-directory-symbolic" if deletable else "view-list-symbolic"
        row.add_prefix(Gtk.Image.new_from_icon_name(icon))
        if deletable:
            edit = Gtk.Button(icon_name="document-edit-symbolic")
            edit.add_css_class("flat")
            edit.set_valign(Gtk.Align.CENTER)
            edit.set_tooltip_text("Rename group")
            edit.connect("clicked", lambda *_: self._on_rename_group(group))
            row.add_suffix(edit)
            delete = Gtk.Button(icon_name="user-trash-symbolic")
            delete.add_css_class("flat")
            delete.set_valign(Gtk.Align.CENTER)
            delete.set_tooltip_text("Delete group")
            delete.connect("clicked", lambda *_: self._on_delete_group(group))
            row.add_suffix(delete)
        return row

    def _refresh_combos(self) -> None:
        self._combo_list.remove_all()
        combos = self._visible_combos()
        if not combos:
            self._stack.set_visible_child_name("empty")
        else:
            self._stack.set_visible_child_name("list")
            for combo in combos:
                self._combo_list.append(self._make_combo_row(combo))
        # Title reflects the selected group.
        if self._selected_group == ALL_COMBOS:
            self._title_label.set_title("All Combos")
        else:
            g = self._store.group_by_id(self._selected_group)
            self._title_label.set_title(g.name if g else "Combos")
        self._title_label.set_subtitle(
            f"{len(combos)} combo{'s' if len(combos) != 1 else ''}"
        )

    def _visible_combos(self) -> list[Combo]:
        if self._selected_group == ALL_COMBOS:
            combos = list(self._store.combos)
        else:
            combos = self._store.combos_in_group(self._selected_group)
        if self._search_text:
            q = self._search_text.lower()
            combos = [
                c for c in combos
                if q in c.trigger.lower() or q in c.replacement.lower()
            ]
        return sorted(combos, key=lambda c: c.trigger.lower())

    def _make_combo_row(self, combo: Combo) -> Gtk.ListBoxRow:
        preview = combo.replacement.replace("\n", " ⏎ ").strip() or "(empty)"
        if len(preview) > 70:
            preview = preview[:69] + "…"
        row = Adw.ActionRow(
            title=GLib.markup_escape_text(combo.trigger or "(no trigger)"),
            subtitle=GLib.markup_escape_text(preview),
        )
        row.set_activatable(True)
        row._combo = combo

        switch = Gtk.Switch(active=combo.enabled, valign=Gtk.Align.CENTER)
        switch.set_tooltip_text("Enabled")
        switch.connect("state-set", lambda sw, state, c=combo: self._on_toggle_combo(c, state))
        row.add_suffix(switch)

        delete = Gtk.Button(icon_name="user-trash-symbolic")
        delete.add_css_class("flat")
        delete.set_valign(Gtk.Align.CENTER)
        delete.set_tooltip_text("Delete combo")
        delete.connect("clicked", lambda *_: self._on_delete_combo(combo))
        row.add_suffix(delete)
        return row

    # -- actions ------------------------------------------------------------
    def _on_group_selected(self, _list, row) -> None:
        if row is None:
            return
        self._selected_group = getattr(row, "_group_id", ALL_COMBOS)
        self._refresh_combos()

    def _on_search_changed(self, entry) -> None:
        self._search_text = entry.get_text().strip()
        self._refresh_combos()

    def _on_row_activated(self, _list, row) -> None:
        combo = getattr(row, "_combo", None)
        if combo is not None:
            self._open_editor(combo)

    def _on_add_combo(self, *_):
        default_group = None if self._selected_group == ALL_COMBOS else self._selected_group
        self._open_editor(Combo(group_id=default_group), is_new=True)

    def _open_editor(self, combo: Combo, is_new: bool = False):
        def save(edited: Combo):
            if is_new:
                self._store.add_combo(edited)
                self.toast(f"Added “{edited.trigger}”")
            else:
                self._store.update_combo(edited)
                self.toast(f"Saved “{edited.trigger}”")

        editor = ComboEditor(None if is_new else combo, self._store.groups, save)
        editor.present(self)

    def _on_toggle_combo(self, combo: Combo, state: bool):
        combo.enabled = state
        self._store.update_combo(combo)
        return False  # let the switch update visually

    def _on_delete_combo(self, combo: Combo):
        dialog = Adw.AlertDialog(
            heading="Delete combo?",
            body=f"“{combo.trigger}” will be permanently removed.",
        )
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("delete", "Delete")
        dialog.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)
        dialog.set_default_response("cancel")
        dialog.connect(
            "response",
            lambda _d, resp: resp == "delete" and self._store.remove_combo(combo),
        )
        dialog.present(self)

    def _on_add_group(self, *_):
        self._group_name_dialog("New Group", "", self._create_group)

    def _create_group(self, name: str):
        self._store.add_group(Group(name=name))
        self.toast(f"Added group “{name}”")

    def _on_rename_group(self, group: Group):
        def rename(name: str):
            group.name = name
            self._store.update_group(group)
        self._group_name_dialog("Rename Group", group.name, rename)

    def _group_name_dialog(self, heading, initial, on_ok):
        dialog = Adw.AlertDialog(heading=heading)
        entry = Gtk.Entry(text=initial)
        entry.set_margin_top(6)
        dialog.set_extra_child(entry)
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("ok", "Save")
        dialog.set_response_appearance("ok", Adw.ResponseAppearance.SUGGESTED)
        dialog.set_default_response("ok")

        def on_response(_d, resp):
            name = entry.get_text().strip()
            if resp == "ok" and name:
                on_ok(name)
        dialog.connect("response", on_response)
        dialog.present(self)

    def _on_delete_group(self, group: Group):
        dialog = Adw.AlertDialog(
            heading="Delete group?",
            body=f"“{group.name}” will be removed. Its combos become ungrouped.",
        )
        dialog.add_response("cancel", "Cancel")
        dialog.add_response("delete", "Delete")
        dialog.set_response_appearance("delete", Adw.ResponseAppearance.DESTRUCTIVE)

        def on_response(_d, resp):
            if resp == "delete":
                if self._selected_group == group.uuid:
                    self._selected_group = ALL_COMBOS
                self._store.remove_group(group)
        dialog.connect("response", on_response)
        dialog.present(self)

    # -- helpers ------------------------------------------------------------
    def toast(self, message: str) -> None:
        self._toasts.add_toast(Adw.Toast(title=message, timeout=2))

    def start_new_combo(self) -> None:
        self._on_add_combo()

    def focus_search(self) -> None:
        self._search_btn.set_active(True)
        self._search_entry.grab_focus()
