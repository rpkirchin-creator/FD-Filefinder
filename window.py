"""
@file window.py
@description Main GTK4 / libadwaita window for FileFinder. Engine dropdown, clickable command
list for the selected engine, and a results list where double-clicking a file opens it.
Searches run on worker threads and results are delivered back on the GTK main loop.
"""

from __future__ import annotations

import os
import threading

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")

from gi.repository import Adw, GLib, Gio, Gtk, Pango  # noqa: E402

from filefinder import backend  # noqa: E402


class MainWindow(Adw.ApplicationWindow):
    def __init__(self, application: Adw.Application) -> None:
        super().__init__(application=application, title="FileFinder", default_width=960, default_height=680)
        self._tools = backend.resolve_tools()
        self._commands: list[backend.SearchCommand] = []
        self._generation = 0
        self._job: backend.SearchJob | None = None

        self._engine = Gtk.DropDown.new_from_strings([backend.ENGINE_LABELS[e] for e in backend.ENGINES])
        self._engine.connect("notify::selected", self._on_engine_changed)

        self._query = Gtk.Entry(hexpand=True, placeholder_text="Text to search for")
        self._query.connect("changed", self._on_inputs_changed)
        self._query.connect("activate", self._on_query_activate)

        self._dir_paths: list[str] = []
        self._dir_model = Gtk.StringList()
        for label, path in self._default_directories():
            self._dir_paths.append(path)
            self._dir_model.append(label)
        self._dir_dropdown = Gtk.DropDown(model=self._dir_model, tooltip_text="Folder to search")
        self._dir_dropdown.connect("notify::selected", self._on_inputs_changed)
        browse = Gtk.Button(label="Browse…", tooltip_text="Choose another folder to search")
        browse.connect("clicked", self._on_browse_clicked)

        controls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        controls.append(self._engine)
        controls.append(self._query)
        controls.append(self._dir_dropdown)
        controls.append(browse)

        self._command_list = Gtk.ListBox(selection_mode=Gtk.SelectionMode.SINGLE)
        self._command_list.add_css_class("boxed-list")
        self._command_list.connect("row-activated", self._on_command_row_activated)
        command_scroll = Gtk.ScrolledWindow(min_content_height=150, child=self._command_list)

        self._run_button = Gtk.Button(label="Run", tooltip_text="Run the selected command")
        self._run_button.add_css_class("suggested-action")
        self._run_button.connect("clicked", self._on_run_clicked)
        self._pause_button = Gtk.Button(label="Pause", tooltip_text="Pause or resume the running search")
        self._pause_button.connect("clicked", self._on_pause_clicked)
        self._stop_button = Gtk.Button(label="Stop", tooltip_text="Stop the running search")
        self._stop_button.add_css_class("destructive-action")
        self._stop_button.connect("clicked", self._on_stop_clicked)
        self._search_spinner = Gtk.Spinner(visible=False)
        self._search_activity = Gtk.Label(visible=False, css_classes=["dim-label"])
        self._live_results = Gtk.CheckButton(
            label="Show results as found",
            active=True,
            tooltip_text="Show available results during the search; change before starting a search",
        )
        run_controls = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        run_controls.append(self._run_button)
        run_controls.append(self._pause_button)
        run_controls.append(self._stop_button)
        run_controls.append(self._search_spinner)
        run_controls.append(self._search_activity)
        run_controls.append(self._live_results)

        self._results_model = Gtk.StringList()
        factory = Gtk.SignalListItemFactory()
        factory.connect("setup", self._on_result_setup)
        factory.connect("bind", self._on_result_bind)
        self._results_view = Gtk.ListView(model=Gtk.NoSelection(model=self._results_model), factory=factory)
        self._results_view.connect("activate", self._on_result_activated)
        results_scroll = Gtk.ScrolledWindow(vexpand=True, child=self._results_view)

        self._status = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.END, margin_start=4)
        self._status.add_css_class("dim-label")

        body = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, margin_top=12, margin_bottom=12, margin_start=12, margin_end=12)
        body.append(controls)
        body.append(Gtk.Label(label="Commands (click to run)", xalign=0, css_classes=["heading"]))
        body.append(command_scroll)
        body.append(run_controls)
        body.append(Gtk.Label(label="Results (double-click a file to open it)", xalign=0, css_classes=["heading"]))
        body.append(results_scroll)
        body.append(self._status)

        close_button = Gtk.Button(label="Close", tooltip_text="Close FileFinder")
        close_button.connect("clicked", lambda _b: self.close())
        self._about_button = Gtk.Button(label="About", tooltip_text="About FileFinder and its prerequisites")
        self._about_button.connect("clicked", self._on_about_clicked)
        header = Adw.HeaderBar()
        header.pack_start(self._about_button)
        header.pack_end(close_button)
        toolbar = Adw.ToolbarView(content=body)
        toolbar.add_top_bar(header)
        self.set_content(toolbar)
        self.connect("close-request", self._on_close_request)

        self._refresh_commands()
        self._update_run_controls()

    def _on_about_clicked(self, _button: Gtk.Button) -> None:
        about = Adw.AboutWindow(
            transient_for=self,
            modal=True,
            application_name="FileFinder",
            application_icon="system-search-symbolic",
            developer_name="RPKirchin-creator",
            version="1.0.1",
            website="https://github.com/rpkirchin-creator/FD-Filefinder.git",
            comments=(
                "A native Ubuntu / Zorin desktop app (GTK4 + libadwaita, no browser) "
                "that front-ends four search tools:\n\n"
                "• fd / fdfind: fast name search\n"
                "• ripgrep (rg): filename and file-content search\n"
                "• fzf: fuzzy ranking of an fd or ripgrep file list (fzf --filter)\n"
                "• FSearch: opens the FSearch GUI with your query"
            ),
        )
        prerequisites = Gio.File.new_for_path(os.path.join(os.path.dirname(__file__), "PREREQUISITES.md"))
        about.add_link("Installation prerequisites", prerequisites.get_uri())
        about.add_link("Python", "https://www.python.org/")
        about.add_link("GTK", "https://www.gtk.org/")
        about.add_link("libadwaita", "https://gnome.pages.gitlab.gnome.org/libadwaita/")
        about.add_link("PyGObject", "https://pygobject.gnome.org/")
        about.add_link("fd / fdfind", "https://github.com/sharkdp/fd")
        about.add_link("ripgrep", "https://github.com/BurntSushi/ripgrep")
        about.add_link("fzf", "https://github.com/junegunn/fzf")
        about.add_link("FSearch", "https://github.com/cboxdoerfer/fsearch")
        about.present()

    @staticmethod
    def _default_directories() -> list[tuple[str, str]]:
        """Home, the standard user folders that exist, and the whole filesystem."""
        candidates = [("Home", os.path.expanduser("~"))]
        for name, flag in (
            ("Documents", GLib.UserDirectory.DIRECTORY_DOCUMENTS),
            ("Downloads", GLib.UserDirectory.DIRECTORY_DOWNLOAD),
            ("Desktop", GLib.UserDirectory.DIRECTORY_DESKTOP),
            ("Music", GLib.UserDirectory.DIRECTORY_MUSIC),
            ("Pictures", GLib.UserDirectory.DIRECTORY_PICTURES),
            ("Videos", GLib.UserDirectory.DIRECTORY_VIDEOS),
        ):
            path = GLib.get_user_special_dir(flag)
            if path and os.path.isdir(path):
                candidates.append((name, path))
        candidates.append(("Entire filesystem (/)", "/"))
        seen: set[str] = set()
        unique = []
        for label, path in candidates:
            if path not in seen:
                seen.add(path)
                unique.append((label, path))
        return unique

    def _search_dir(self) -> str:
        index = self._dir_dropdown.get_selected()
        return self._dir_paths[index] if 0 <= index < len(self._dir_paths) else os.path.expanduser("~")

    def _on_browse_clicked(self, _button: Gtk.Button) -> None:
        dialog = Gtk.FileDialog(title="Choose a folder to search")
        dialog.select_folder(self, None, self._on_folder_chosen)

    def _on_folder_chosen(self, dialog: Gtk.FileDialog, result: Gio.AsyncResult) -> None:
        try:
            folder = dialog.select_folder_finish(result)
        except GLib.Error:
            return  # Cancelled.
        path = folder.get_path()
        if not path:
            return
        if path not in self._dir_paths:
            self._dir_paths.append(path)
            self._dir_model.append(os.path.basename(path) or path)
        self._dir_dropdown.set_selected(self._dir_paths.index(path))

    def _current_engine(self) -> str:
        return backend.ENGINES[self._engine.get_selected()]

    def _set_status(self, text: str) -> None:
        self._status.set_text(text)

    def _on_engine_changed(self, *_args) -> None:
        # Results from the previous engine no longer match the selection; drop them.
        self._stop_current()
        self._generation += 1
        self._clear_results()
        self._refresh_commands()

    def _on_inputs_changed(self, *_args) -> None:
        self._refresh_commands()

    def _on_query_activate(self, *_args) -> None:
        self._run_selected()

    def _on_run_clicked(self, _button: Gtk.Button) -> None:
        self._run_selected()

    def _run_selected(self) -> None:
        if not self._commands:
            return
        row = self._command_list.get_selected_row()
        index = row.get_index() if row is not None else 0
        self._run_command(self._commands[index])

    def _on_pause_clicked(self, _button: Gtk.Button) -> None:
        if self._job is None:
            return
        if self._job.paused:
            self._job.resume()
            self._set_status("Resumed.")
        else:
            self._job.pause()
            self._set_status("Paused. Press Resume to continue.")
        self._update_run_controls()

    def _on_stop_clicked(self, _button: Gtk.Button) -> None:
        if self._job is not None:
            self._job.stop()

    def _stop_current(self) -> None:
        if self._job is not None:
            self._job.stop()
            self._job = None
        self._update_run_controls()

    def _update_run_controls(self) -> None:
        running = self._job is not None
        paused = running and self._job.paused
        self._run_button.set_sensitive(not running and bool(self._commands))
        self._pause_button.set_sensitive(running)
        self._pause_button.set_label("Resume" if paused else "Pause")
        self._stop_button.set_sensitive(running)
        self._live_results.set_sensitive(not running)
        self._search_activity.set_visible(running)
        self._search_activity.set_text("Search paused" if paused else "Searching…")
        self._search_spinner.set_visible(running and not paused)
        if running and not paused:
            self._search_spinner.start()
        else:
            self._search_spinner.stop()

    def _on_close_request(self, *_args) -> bool:
        self._stop_current()
        self._generation += 1
        return False  # Let the window close.

    def _refresh_commands(self) -> None:
        engine = self._current_engine()
        self._commands = backend.build_commands(engine, self._query.get_text(), self._search_dir(), self._tools)

        row = self._command_list.get_first_child()
        while row is not None:
            self._command_list.remove(row)
            row = self._command_list.get_first_child()
        for command in self._commands:
            self._command_list.append(self._make_command_row(command))
        if self._commands:
            self._command_list.select_row(self._command_list.get_row_at_index(0))

        if engine not in self._tools:
            self._set_status(f"{backend.ENGINE_LABELS[engine]} is not installed. See PREREQUISITES.md.")
        elif engine == "fsearch":
            self._set_status("FSearch opens in its own window. Click a command to launch it.")
        else:
            self._set_status("Click a command to run it.")
        self._update_run_controls()

    def _make_command_row(self, command: backend.SearchCommand) -> Gtk.ListBoxRow:
        title = Gtk.Label(label=command.label, xalign=0, css_classes=["heading"])
        detail = Gtk.Label(label=command.display, xalign=0, ellipsize=Pango.EllipsizeMode.END, css_classes=["monospace", "dim-label"])
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2, margin_top=6, margin_bottom=6, margin_start=10, margin_end=10)
        box.append(title)
        box.append(detail)
        row = Gtk.ListBoxRow(child=box, tooltip_text=command.description)
        return row

    def _on_command_row_activated(self, _listbox: Gtk.ListBox, row: Gtk.ListBoxRow) -> None:
        index = row.get_index()
        if 0 <= index < len(self._commands):
            self._run_command(self._commands[index])

    def _run_command(self, command: backend.SearchCommand) -> None:
        for step in command.steps:
            if step[0] in backend.ENGINES and step[0] not in self._tools:
                self._set_status(f"{backend.ENGINE_LABELS[step[0]]} is not installed. See PREREQUISITES.md.")
                return
        if command.launch_only:
            error = backend.launch_command(command)
            self._set_status(error or f"Launched: {command.display}")
            return

        folder = self._search_dir()
        if not os.path.isdir(os.path.expanduser(folder)):
            self._clear_results()
            self._set_status(f"Error: folder not found: {folder}")
            return

        self._stop_current()
        self._generation += 1
        generation = self._generation
        self._clear_results()
        self._job = backend.SearchJob(command)
        self._set_status(f"Running: {command.display}")
        self._update_run_controls()
        thread = threading.Thread(
            target=self._search_worker, args=(generation, self._job, self._live_results.get_active()), daemon=True
        )
        thread.start()

    def _search_worker(self, generation: int, job: backend.SearchJob, live_results: bool) -> None:
        def on_paths(paths: list[str]) -> None:
            GLib.idle_add(self._append_results, generation, paths)

        result = job.run(on_paths=on_paths if live_results else None)
        GLib.idle_add(self._show_results, generation, result)

    def _append_results(self, generation: int, paths: list[str]) -> bool:
        if generation == self._generation:
            self._results_model.splice(self._results_model.get_n_items(), 0, paths)
        return GLib.SOURCE_REMOVE

    def _show_results(self, generation: int, result: backend.SearchResult) -> bool:
        # A newer search or engine change has superseded this one.
        if generation != self._generation:
            return GLib.SOURCE_REMOVE
        self._job = None
        self._update_run_controls()
        self._results_model.splice(0, self._results_model.get_n_items(), result.paths)
        if result.stopped:
            self._set_status(f"Stopped. {len(result.paths)} results so far. Double-click a file to open it.")
        elif result.error:
            self._set_status(f"Error: {result.error}")
        elif not result.paths:
            self._set_status("No results.")
        else:
            note = f" (showing first {backend.MAX_RESULTS})" if result.truncated else ""
            self._set_status(f"{len(result.paths)} results{note}. Double-click a file to open it.")
        return GLib.SOURCE_REMOVE

    def _clear_results(self) -> None:
        self._results_model.splice(0, self._results_model.get_n_items(), [])

    def _on_result_setup(self, _factory: Gtk.SignalListItemFactory, item: Gtk.ListItem) -> None:
        label = Gtk.Label(xalign=0, ellipsize=Pango.EllipsizeMode.MIDDLE, margin_top=3, margin_bottom=3, margin_start=8, margin_end=8)
        label.add_css_class("monospace")
        item.set_child(label)

    def _on_result_bind(self, _factory: Gtk.SignalListItemFactory, item: Gtk.ListItem) -> None:
        label: Gtk.Label = item.get_child()
        path = item.get_item().get_string()
        label.set_text(path)
        label.set_tooltip_text(path)

    def _on_result_activated(self, _view: Gtk.ListView, position: int) -> None:
        path = self._results_model.get_string(position)
        if path is None:
            return
        try:
            Gio.AppInfo.launch_default_for_uri(Gio.File.new_for_path(path).get_uri(), None)
        except GLib.Error as exc:
            self._set_status(f"Could not open {path}: {exc.message}")
