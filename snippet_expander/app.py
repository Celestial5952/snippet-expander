"""The Adw.Application: wires the UI, store, engine and input backend."""

from __future__ import annotations

import json
import subprocess
import sys
import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, GObject, Gtk  # noqa: E402

from . import APP_ID, APP_NAME, VERSION
from .config import Config
from .store import Store
from .models import Combo, Group
from .engine import ExpansionEngine
from .backends import create_backend
from .backends.base import ClipboardBridge
from . import beeftext, variables
from .window import MainWindow
from .preferences import PreferencesDialog
from .input_dialog import InputDialog


def _set_clipboard_text(clipboard, text: str) -> None:
    text = text or ""
    try:
        clipboard.set(text)
    except Exception:  # noqa: BLE001 - fall back to the explicit content provider
        value = GObject.Value(str, text)
        clipboard.set_content(Gdk.ContentProvider.new_for_value(value))


class SnippetExpanderApp(Adw.Application):
    def __init__(self):
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
        self._window: MainWindow | None = None
        self._backend = None
        self._backend_error = ""
        self._tray_proc: subprocess.Popen | None = None
        self._clipboard_text = ""
        self._clipboard = None
        self._clipboard_bridge: ClipboardBridge | None = None
        self._clip_saved = ""

    # -- lifecycle ----------------------------------------------------------
    def do_startup(self):
        Adw.Application.do_startup(self)
        self.config = Config()
        self.store = Store()
        self.engine = ExpansionEngine(
            injector=_DeferredInjector(),
            clipboard_getter=lambda: self._clipboard_text,
        )
        self.engine.set_combos(self.store.active_combos())
        self.engine.set_enabled(bool(self.config.get("enabled")))
        self.engine.on_input_request = self._on_input_request
        self.store.connect(lambda: self.engine.set_combos(self.store.active_combos()))

        self._setup_clipboard_watch()
        self._start_backend()
        self._build_actions()
        # Keep the app alive when the window is closed (background expander).
        self.hold()
        # Start the tray helper once our bus name is owned.
        GLib.idle_add(self._maybe_start_tray)

    def _setup_clipboard_watch(self):
        """Cache clipboard text on the main thread so the engine's {clipboard}
        variable can read it from the input thread without touching GTK."""
        display = Gdk.Display.get_default()
        if display is None:
            return
        self._clipboard = display.get_clipboard()
        self._clipboard.connect("changed", self._on_clipboard_changed)
        self._on_clipboard_changed(self._clipboard)
        self._clipboard_bridge = ClipboardBridge(
            stage=self._stage_clipboard, restore=self._restore_clipboard
        )

    def _on_clipboard_changed(self, clipboard):
        clipboard.read_text_async(None, self._on_clipboard_read)

    def _on_clipboard_read(self, clipboard, result):
        try:
            text = clipboard.read_text_finish(result)
        except GLib.Error:
            text = None
        self._clipboard_text = text or ""

    def _stage_clipboard(self, text: str) -> None:
        """Save the current clipboard and put `text` on it (blocks briefly)."""
        if self._clipboard is None:
            return
        self._clip_saved = self._clipboard_text
        done = threading.Event()

        def do():
            _set_clipboard_text(self._clipboard, text)
            done.set()
            return False

        GLib.idle_add(do)
        done.wait(0.5)

    def _restore_clipboard(self) -> None:
        if self._clipboard is None:
            return
        saved = self._clip_saved

        def do():
            _set_clipboard_text(self._clipboard, saved)
            return False

        GLib.timeout_add(400, do)

    # -- interactive input prompts -----------------------------------------
    def _on_input_request(self, combo, labels):
        # Called from the input thread; hop to the main thread to show the UI.
        GLib.idle_add(self._show_input_dialog, combo, list(labels))

    def _show_input_dialog(self, combo, labels):
        # Capture the currently focused window *before* our dialog steals focus.
        target = None
        if self._backend is not None and hasattr(self._backend, "get_focus"):
            try:
                target = self._backend.get_focus()
            except Exception:  # noqa: BLE001
                target = None

        def on_submit(values):
            expansion = variables.expand(
                combo.replacement, lambda: self._clipboard_text, inputs=values
            )
            self._inject_after_focus(target, expansion, combo)

        dialog = InputDialog(combo.trigger or "Snippet Input", labels, on_submit, lambda: None)
        dialog.present_focused()
        return False

    def _inject_after_focus(self, target, expansion, combo):
        # Wait for our prompt window to fully close, then re-assert focus on the
        # original window and inject immediately (so the WM can't steal it back).
        def do():
            if target is not None and self._backend is not None and hasattr(self._backend, "set_focus"):
                try:
                    self._backend.set_focus(target)
                except Exception:  # noqa: BLE001
                    pass
            if self._backend is not None:
                self._backend.replace(0, expansion.text, expansion.cursor_back)
            return False

        GLib.timeout_add(180, do)

    def _start_backend(self):
        try:
            backend = create_backend(str(self.config.get("backend")))
            backend.attach(self.engine)
            self.engine._injector = backend  # replace the deferred stub
            backend.set_paused(not bool(self.config.get("enabled")))
            backend.set_injection(str(self.config.get("injection")))
            backend.set_clipboard_bridge(self._clipboard_bridge)
            backend.start()
            self._backend = backend
        except Exception as exc:  # noqa: BLE001 - surfaced to the user via banner
            self._backend_error = str(exc)
            print(f"[snippet-expander] backend unavailable: {exc}", file=sys.stderr)

    def do_activate(self):
        if self._window is None:
            self._window = MainWindow(self, self.store)
            self._window.connect("close-request", self._on_close_request)
            if self._backend_error:
                self._window.toast("Expansion inactive: " + self._backend_error)
        self._window.present()

    def _on_close_request(self, _window):
        if bool(self.config.get("run_in_background")) and self._backend is not None:
            _window.set_visible(False)
            return True  # keep running in the background
        self._quit()
        return False

    # -- actions ------------------------------------------------------------
    def _build_actions(self):
        enabled = Gio.SimpleAction.new_stateful(
            "enabled", None, GLib.Variant.new_boolean(bool(self.config.get("enabled")))
        )
        enabled.connect("change-state", self._on_toggle_enabled)
        self.add_action(enabled)

        for name, cb, accels in [
            ("quit", lambda *_: self._quit(), ["<Primary>q"]),
            ("open", lambda *_: self.activate(), None),
            ("new-combo", self._on_new_combo, ["<Primary>n"]),
            ("find", self._on_find, ["<Primary>f"]),
            ("preferences", self._on_preferences, ["<Primary>comma"]),
            ("about", self._on_about, None),
            ("shortcuts", self._on_shortcuts, ["<Primary>question"]),
            ("import", self._on_import, None),
            ("export", self._on_export, None),
        ]:
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", cb)
            self.add_action(action)
            if accels:
                self.set_accels_for_action(f"app.{name}", accels)

    def _on_toggle_enabled(self, action, value):
        state = value.get_boolean()
        action.set_state(value)
        self.config.set("enabled", state)
        self.engine.set_enabled(state)
        if self._backend is not None:
            self._backend.set_paused(not state)
        if self._window is not None:
            self._window.toast("Expansion enabled" if state else "Expansion paused")

    def _on_preferences(self, *_):
        dialog = PreferencesDialog(self.config, self._on_pref_changed)
        dialog.present(self._window)

    def _on_pref_changed(self, key, value):
        if key == "enabled":
            self.lookup_action("enabled").change_state(GLib.Variant.new_boolean(bool(value)))
        elif key == "backend":
            if self._window:
                self._window.toast("Backend change applies on next launch")
        elif key == "injection":
            if self._backend is not None:
                self._backend.set_injection(str(value))
        elif key == "show_tray":
            if value:
                self._maybe_start_tray()
            else:
                self._stop_tray()

    def _on_about(self, *_):
        about = Adw.AboutDialog(
            application_name=APP_NAME,
            application_icon=APP_ID,
            version=VERSION,
            developer_name="SNC Home Lab",
            comments="A system-wide text expander in the GNOME design language.",
            license_type=Gtk.License.MIT_X11,
            website="https://github.com/",
        )
        about.present(self._window)

    def _on_new_combo(self, *_):
        self.activate()
        if self._window:
            self._window.start_new_combo()

    def _on_find(self, *_):
        self.activate()
        if self._window:
            self._window.focus_search()

    def _on_shortcuts(self, *_):
        self.activate()
        dialog = Adw.Dialog()
        dialog.set_title("Keyboard Shortcuts")
        dialog.set_content_width(360)
        toolbar = Adw.ToolbarView()
        toolbar.add_top_bar(Adw.HeaderBar())
        page = Adw.PreferencesPage()
        group = Adw.PreferencesGroup(title="General")
        for keys, desc in [
            ("Ctrl+N", "New combo"),
            ("Ctrl+F", "Search combos"),
            ("Ctrl+,", "Preferences"),
            ("Ctrl+Q", "Quit"),
        ]:
            row = Adw.ActionRow(title=desc)
            chip = Gtk.Label(label=keys)
            chip.add_css_class("dim-label")
            chip.add_css_class("monospace")
            chip.set_valign(Gtk.Align.CENTER)
            row.add_suffix(chip)
            group.add(row)
        page.add(group)
        toolbar.set_content(page)
        dialog.set_child(toolbar)
        dialog.present(self._window)

    # -- import / export ----------------------------------------------------
    def _on_export(self, *_):
        dialog = Gtk.FileDialog(title="Export Combos", initial_name="combos.json")
        dialog.save(self._window, None, self._do_export)

    def _do_export(self, dialog, result):
        try:
            gfile = dialog.save_finish(result)
        except GLib.Error:
            return
        data = {
            "version": 1,
            "groups": [g.to_dict() for g in self.store.groups],
            "combos": [c.to_dict() for c in self.store.combos],
        }
        try:
            with open(gfile.get_path(), "w", encoding="utf-8") as fh:
                json.dump(data, fh, indent=2, ensure_ascii=False)
            self._window.toast("Exported combos")
        except OSError as exc:
            self._window.toast(f"Export failed: {exc}")

    def _on_import(self, *_):
        dialog = Gtk.FileDialog(title="Import Combos")
        dialog.open(self._window, None, self._do_import)

    def _do_import(self, dialog, result):
        try:
            gfile = dialog.open_finish(result)
        except GLib.Error:
            return
        try:
            raw = json.loads(open(gfile.get_path(), encoding="utf-8").read())
        except (OSError, json.JSONDecodeError) as exc:
            self._window.toast(f"Import failed: {exc}")
            return
        added = self._merge_import(raw)
        self.store.save()
        self._window.toast(f"Imported {added} combo{'s' if added != 1 else ''}")

    def _merge_import(self, raw) -> int:
        """Accept our own format or a Beeftext export (with syntax translation)."""
        # Our native format
        if isinstance(raw, dict) and raw.get("version") and "combos" in raw:
            added = 0
            for g in raw.get("groups", []):
                self.store.groups.append(Group.from_dict(g))
            for c in raw.get("combos", []):
                self.store.combos.append(Combo.from_dict(c))
                added += 1
            return added
        # Beeftext export: translate #{...} placeholders and Qt date formats.
        doc = raw if isinstance(raw, dict) else {"combos": raw}
        groups, combos = beeftext.import_document(doc)
        self.store.groups.extend(groups)
        self.store.combos.extend(combos)
        return len(combos)

    # -- tray ---------------------------------------------------------------
    def _maybe_start_tray(self):
        if not bool(self.config.get("show_tray")):
            return False
        if self._tray_proc is not None and self._tray_proc.poll() is None:
            return False
        try:
            self._tray_proc = subprocess.Popen(
                [sys.executable, "-m", "snippet_expander.tray_helper"]
            )
        except Exception as exc:  # noqa: BLE001
            print(f"[snippet-expander] tray unavailable: {exc}", file=sys.stderr)
        return False

    def _stop_tray(self):
        if self._tray_proc is not None and self._tray_proc.poll() is None:
            self._tray_proc.terminate()
            try:
                self._tray_proc.wait(timeout=1)
            except subprocess.TimeoutExpired:
                self._tray_proc.kill()
        self._tray_proc = None

    # -- shutdown -----------------------------------------------------------
    def _quit(self):
        self._stop_tray()
        if self._backend is not None:
            try:
                self._backend.stop()
            except Exception:  # noqa: BLE001
                pass
        self.quit()


class _DeferredInjector:
    """Placeholder used until the real backend is attached."""

    def replace(self, backspaces: int, text: str, cursor_back: int) -> None:  # noqa: D401
        pass


def main():
    app = SnippetExpanderApp()
    return app.run(sys.argv)
