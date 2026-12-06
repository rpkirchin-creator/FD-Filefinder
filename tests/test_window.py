"""GTK tests for search activity feedback."""

import time
import sys
import unittest
from unittest.mock import patch

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, GLib, Gtk

from filefinder import backend
from filefinder.window import MainWindow


@unittest.skipUnless(Gtk.init_check(), "GTK display required")
class SearchActivityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = Adw.Application()
        cls.app.register()

    def setUp(self):
        with patch("filefinder.backend.resolve_tools", return_value={}):
            self.window = MainWindow(self.app)

    def tearDown(self):
        self.window._stop_current()
        self.window.destroy()

    def wait_for_search(self):
        context = GLib.MainContext.default()
        deadline = time.monotonic() + 5
        while self.window._job is not None and time.monotonic() < deadline:
            while context.pending():
                context.iteration(False)
            time.sleep(0.01)
        self.assertIsNone(self.window._job, "search did not finish")

    def test_running_paused_resumed_and_stopped(self):
        window = self.window
        self.assertFalse(window._search_activity.get_visible())
        window._run_command(backend.SearchCommand("Slow", "", (("sleep", "30"),)))
        self.assertTrue(window._search_spinner.get_spinning())
        self.assertTrue(window._search_spinner.get_visible())
        self.assertEqual(window._search_activity.get_text(), "Searching…")

        window._on_pause_clicked(window._pause_button)
        self.assertFalse(window._search_spinner.get_spinning())
        self.assertFalse(window._search_spinner.get_visible())
        self.assertEqual(window._search_activity.get_text(), "Search paused")

        window._on_pause_clicked(window._pause_button)
        self.assertTrue(window._search_spinner.get_spinning())
        self.assertTrue(window._search_spinner.get_visible())

        window._on_stop_clicked(window._stop_button)
        self.wait_for_search()
        self.assertFalse(window._search_spinner.get_spinning())
        self.assertFalse(window._search_activity.get_visible())

    def test_failed_search_hides_activity(self):
        self.window._run_command(backend.SearchCommand("Missing", "", (("filefinder-no-such-tool",),)))
        self.wait_for_search()
        self.assertFalse(self.window._search_spinner.get_spinning())
        self.assertFalse(self.window._search_activity.get_visible())
        self.assertIn("Could not start", self.window._status.get_text())

    def test_missing_engine_does_not_run_unrelated_fd(self):
        command = backend.build_commands("fd", "notes", "/tmp", {})[0]
        with patch("filefinder.backend.SearchJob") as job:
            self.window._run_command(command)
        job.assert_not_called()
        self.assertIn("not installed", self.window._status.get_text())

    def test_missing_fzf_pipeline_input_is_reported(self):
        self.window._tools = {"fzf": ("/usr/bin/fzf",)}
        command = backend.build_commands("fzf", "notes", "/tmp", self.window._tools)[0]
        self.window._run_command(command)
        self.assertIsNone(self.window._job)
        self.assertIn("fd", self.window._status.get_text())
        self.assertIn("not installed", self.window._status.get_text())

    def test_live_results_checkbox_controls_updates(self):
        window = self.window
        command = backend.SearchCommand(
            "Slow", "", ((sys.executable, "-c", "import time; print('first', flush=True); time.sleep(30)"),)
        )
        self.assertTrue(window._live_results.get_active())
        window._run_command(command)
        self.assertFalse(window._live_results.get_sensitive())
        context = GLib.MainContext.default()
        deadline = time.monotonic() + 5
        while window._results_model.get_n_items() == 0 and time.monotonic() < deadline:
            while context.pending():
                context.iteration(False)
            time.sleep(0.01)
        self.assertIsNotNone(window._job)
        self.assertEqual(window._results_model.get_string(0), "first")

        window._on_stop_clicked(window._stop_button)
        self.wait_for_search()
        self.assertTrue(window._live_results.get_sensitive())
        self.assertEqual(window._results_model.get_n_items(), 1)

        window._live_results.set_active(False)
        window._run_command(command)
        deadline = time.monotonic() + 0.3
        while time.monotonic() < deadline:
            while context.pending():
                context.iteration(False)
            time.sleep(0.01)
        self.assertEqual(window._results_model.get_n_items(), 0)
        window._on_stop_clicked(window._stop_button)
        self.wait_for_search()
        self.assertEqual(window._results_model.get_string(0), "first")

    def test_outdated_live_results_are_ignored(self):
        self.window._append_results(self.window._generation - 1, ["old"])
        self.assertEqual(self.window._results_model.get_n_items(), 0)

    def test_about_shows_app_details_and_prerequisite_links(self):
        self.window._about_button.emit("clicked")
        windows = Gtk.Window.get_toplevels()
        about = next(
            windows.get_item(i)
            for i in range(windows.get_n_items())
            if isinstance(windows.get_item(i), Adw.AboutWindow)
            and windows.get_item(i).get_transient_for() == self.window
        )
        try:
            self.assertEqual(about.get_application_name(), "FileFinder")
            self.assertEqual(about.get_developer_name(), "RPKirchin-creator")
            self.assertEqual(about.get_version(), "1.0.1")
            self.assertEqual(about.get_website(), "https://github.com/rpkirchin-creator/FD-Filefinder.git")
            for tool in ("fd / fdfind", "ripgrep (rg)", "fzf", "FSearch"):
                self.assertIn(tool, about.get_comments())

            def rows(widget):
                titles = [widget.get_title()] if isinstance(widget, Adw.ActionRow) else []
                child = widget.get_first_child()
                while child is not None:
                    titles.extend(rows(child))
                    child = child.get_next_sibling()
                return titles

            self.assertTrue(
                {"Installation prerequisites", "Python", "GTK", "libadwaita", "PyGObject",
                 "fd / fdfind", "ripgrep", "fzf", "FSearch"}.issubset(rows(about))
            )
        finally:
            about.destroy()
