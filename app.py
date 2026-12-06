"""
@file app.py
@description Adwaita application entry point for FileFinder. Creates a single main window.
"""

from __future__ import annotations

import sys

import gi

gi.require_version("Adw", "1")

from gi.repository import Adw, Gio  # noqa: E402

from filefinder.window import MainWindow  # noqa: E402

APP_ID = "io.github.rpkirchin_creator.FileFinder"


class FileFinderApplication(Adw.Application):
    def __init__(self) -> None:
        super().__init__(application_id=APP_ID, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)

    def do_activate(self) -> None:
        window = self.props.active_window or MainWindow(application=self)
        window.present()


def main(argv: list[str] | None = None) -> int:
    return FileFinderApplication().run(sys.argv if argv is None else argv)
