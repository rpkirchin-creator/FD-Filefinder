#!/usr/bin/env python3
"""Build the Debian package without installing anything on the host."""

import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERSION = "1.0.1"


def main() -> None:
    output = ROOT / "dist"
    output.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="filefinder-deb-") as directory:
        stage = Path(directory)
        stage.chmod(0o755)
        package = stage / "usr/lib/python3/dist-packages/filefinder"
        package.mkdir(parents=True)
        for name in ("__init__.py", "__main__.py", "app.py", "backend.py", "window.py", "PREREQUISITES.md"):
            shutil.copy2(ROOT / name, package / name)

        executable = stage / "usr/bin/filefinder"
        executable.parent.mkdir(parents=True)
        executable.write_text(
            "#!/bin/sh\n"
            'if [ "${SNAP_NAME-}" = code ]; then\n'
            "    unset GIO_MODULE_DIR GTK_PATH GTK_EXE_PREFIX GTK_IM_MODULE_FILE"
            " GDK_PIXBUF_MODULE_FILE GDK_PIXBUF_MODULEDIR\n"
            "fi\n"
            'exec /usr/bin/python3 -I -m filefinder "$@"\n'
        )
        executable.chmod(0o755)
        desktop = stage / "usr/share/applications/filefinder.desktop"
        desktop.parent.mkdir(parents=True)
        shutil.copy2(ROOT / "packaging/filefinder.desktop", desktop)
        icon = stage / "usr/share/icons/hicolor/scalable/apps/filefinder.svg"
        icon.parent.mkdir(parents=True)
        shutil.copy2(ROOT / "packaging/filefinder.svg", icon)

        control = stage / "DEBIAN/control"
        control.parent.mkdir()
        control.write_text(
            "Package: filefinder\n"
            f"Version: {VERSION}\n"
            "Section: utils\n"
            "Priority: optional\n"
            "Architecture: all\n"
            "Maintainer: RPKirchin-creator\n"
            "Depends: python3 (>= 3.10), python3-gi, gir1.2-gtk-4.0 (>= 4.10), gir1.2-adw-1 (>= 1.4), fd-find, ripgrep, fzf\n"
            "Homepage: https://github.com/rpkirchin-creator/FD-Filefinder\n"
            "Description: GTK file search frontend\n"
            " Search files using fd, ripgrep, fzf or the optional FSearch application.\n"
        )
        destination = output / f"filefinder_{VERSION}_all.deb"
        subprocess.run(["dpkg-deb", "--build", "--root-owner-group", str(stage), str(destination)], check=True)
        print(f"Built {destination}")


if __name__ == "__main__":
    main()
