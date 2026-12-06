"""
@file __main__.py
@description Launches FileFinder with `python3 -m filefinder`.
"""

import os
import sys

# GTK's Wayland backend aborts on startup on some Zorin/Ubuntu installs ("Settings schema
# org.gnome.settings-daemon.plugins.xsettings does not contain a key named 'antialiasing'").
# Default to X11 (XWayland) unless the user has chosen a backend explicitly.
os.environ.setdefault("GDK_BACKEND", "x11")

from filefinder.app import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
