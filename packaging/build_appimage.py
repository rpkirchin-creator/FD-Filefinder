#!/usr/bin/env python3
"""Build an amd64 AppImage on Ubuntu 24.04 or a compatible system."""

import argparse
import os
import platform
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VERSION = "1.0.1"
LIBDIR = Path("/usr/lib/x86_64-linux-gnu")
TYPELIBS = (
    "Adw-1", "Gtk-4.0", "Gdk-4.0", "GdkX11-4.0", "GdkWayland-4.0", "Gsk-4.0",
    "GIRepository-2.0", "GLib-2.0", "GModule-2.0", "GObject-2.0", "Gio-2.0",
    "GdkPixbuf-2.0", "Graphene-1.0", "HarfBuzz-0.0", "Pango-1.0", "PangoCairo-1.0",
    "cairo-1.0", "freetype2-2.0", "xlib-2.0",
)
RUNTIME_LICENSES = {
    "type2-runtime": "https://raw.githubusercontent.com/AppImage/type2-runtime/main/LICENSE",
    "musl": "https://raw.githubusercontent.com/ifduyue/musl/master/COPYRIGHT",
    "libfuse": "https://raw.githubusercontent.com/libfuse/libfuse/master/LGPL2.txt",
    "squashfuse": "https://raw.githubusercontent.com/vasi/squashfuse/master/LICENSE",
    "zstd": "https://raw.githubusercontent.com/facebook/zstd/dev/LICENSE",
    "zlib": "https://raw.githubusercontent.com/madler/zlib/master/LICENSE",
}


def run(command, **kwargs):
    subprocess.run([str(part) for part in command], check=True, **kwargs)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--linuxdeploy", type=Path, required=True, help="Path to linuxdeploy x86_64 AppImage")
    parser.add_argument("--appimagetool", type=Path, required=True, help="Path to appimagetool x86_64 AppImage")
    args = parser.parse_args()
    if (platform.machine() != "x86_64" or sys.version_info[:2] != (3, 12)
            or platform.freedesktop_os_release().get("VERSION_CODENAME") != "noble"):
        parser.error("build on an x86_64 Ubuntu 24.04 system with Python 3.12")
    for tool in (args.linuxdeploy, args.appimagetool):
        if not tool.is_file() or not os.access(tool, os.X_OK):
            parser.error(f"not an executable file: {tool}")

    output = ROOT / "dist"
    output.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="filefinder-appimage-") as directory:
        work = Path(directory)
        appdir = work / "AppDir"
        appdir.mkdir()
        usr = appdir / "usr"
        bindir = usr / "bin"
        bindir.mkdir(parents=True)

        stdlib = usr / "lib/python3.12"
        shutil.copytree(
            "/usr/lib/python3.12", stdlib,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "config-3.12-x86_64-linux-gnu"),
        )
        site = usr / "lib/python3/dist-packages"
        site.mkdir(parents=True)
        shutil.copytree("/usr/lib/python3/dist-packages/gi", site / "gi", ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        package = site / "filefinder"
        package.mkdir()
        for name in ("__init__.py", "__main__.py", "app.py", "backend.py", "window.py", "PREREQUISITES.md"):
            shutil.copy2(ROOT / name, package / name)

        typelib_dir = usr / "lib/girepository-1.0"
        typelib_dir.mkdir(parents=True)
        typelib_sources = [LIBDIR / "girepository-1.0" / f"{name}.typelib" for name in TYPELIBS]
        for source in typelib_sources:
            shutil.copy2(source, typelib_dir)
        shutil.copytree("/usr/share/icons/Adwaita", usr / "share/icons/Adwaita", symlinks=True)
        hicolor = usr / "share/icons/hicolor"
        hicolor.mkdir()
        shutil.copy2("/usr/share/icons/hicolor/index.theme", hicolor)
        schemas = usr / "share/glib-2.0/schemas"
        schemas.mkdir(parents=True)
        schema_dir = Path("/usr/share/glib-2.0/schemas")
        for name in ("org.gnome.desktop.interface.gschema.xml", "org.gnome.desktop.enums.xml"):
            shutil.copy2(schema_dir / name, schemas)
        for source in schema_dir.glob("org.gtk.gtk4.Settings.*.gschema.xml"):
            shutil.copy2(source, schemas)
        run(["glib-compile-schemas", "--strict", schemas])

        downloads = work / "downloads"
        downloads.mkdir()
        run(["apt-get", "download", "fd-find", "ripgrep", "fzf"], cwd=downloads)
        tools = work / "tools"
        tools.mkdir()
        for archive in downloads.glob("*.deb"):
            run(["dpkg-deb", "--extract", archive, tools])
        for name in ("fdfind", "rg", "fzf"):
            shutil.copy2(tools / "usr/bin" / name, bindir / name)
        (bindir / "fd").symlink_to("fdfind")
        shutil.copytree(tools / "usr/share/doc", usr / "share/doc", dirs_exist_ok=True, symlinks=True)
        (bindir / "filefinder").symlink_to("../../AppRun")

        owners = subprocess.run(
            ["dpkg-query", "-S", *(str(path) for path in typelib_sources)],
            check=True, text=True, capture_output=True,
        ).stdout
        packages = {
            "python3.12-minimal", "libpython3.12-minimal", "libpython3.12-stdlib", "python3-gi",
            "adwaita-icon-theme", "hicolor-icon-theme", "gsettings-desktop-schemas", "libgtk-4-common",
            "liblzo2-2", "librsvg2-common",
        }
        for line in owners.splitlines():
            for package_name in line.split(": ", 1)[0].split(", "):
                packages.add(package_name.split(":", 1)[0])
        for package_name in packages:
            license_dir = usr / "share/doc" / package_name
            license_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(Path("/usr/share/doc") / package_name / "copyright", license_dir)
        runtime_licenses = usr / "share/doc/appimage-runtime"
        runtime_licenses.mkdir(parents=True)
        for name, url in RUNTIME_LICENSES.items():
            with urllib.request.urlopen(url, timeout=30) as response:
                (runtime_licenses / name).write_bytes(response.read())

        environment = os.environ.copy()
        environment["APPIMAGE_EXTRACT_AND_RUN"] = "1"
        for name in ("GIO_MODULE_DIR", "GTK_PATH", "GTK_EXE_PREFIX", "GTK_IM_MODULE_FILE",
                     "GDK_PIXBUF_MODULE_FILE", "GDK_PIXBUF_MODULEDIR"):
            environment.pop(name, None)
        run(["gdk-pixbuf-thumbnailer", "-s", "256", ROOT / "packaging/filefinder.svg", work / "filefinder.png"],
            env=environment)
        svg_loader = LIBDIR / "gdk-pixbuf-2.0/2.10.0/loaders/libpixbufloader-svg.so"
        loader_cache = subprocess.run(
            [str(LIBDIR / "gdk-pixbuf-2.0/gdk-pixbuf-query-loaders"), str(svg_loader)],
            check=True, capture_output=True, text=True, env=environment,
        ).stdout
        (usr / "lib/gdk-pixbuf-loaders.cache").write_text(loader_cache.replace(str(svg_loader), svg_loader.name))
        command = [
            args.linuxdeploy.resolve(),
            f"--appdir={appdir}",
            f"--custom-apprun={ROOT / 'packaging/AppRun'}",
            f"--desktop-file={ROOT / 'packaging/filefinder.desktop'}",
            f"--icon-file={ROOT / 'packaging/filefinder.svg'}",
            "--executable=/usr/bin/python3.12",
            f"--library={LIBDIR / 'libgtk-4.so.1'}",
            f"--library={LIBDIR / 'libadwaita-1.so.0'}",
            f"--library={LIBDIR / 'libgirepository-1.0.so.1'}",
            f"--library={svg_loader}",
        ]
        run(command, env=environment)
        (appdir / "AppRun").chmod(0o755)
        shutil.copy2(work / "filefinder.png", appdir / "filefinder.png")
        (appdir / ".DirIcon").symlink_to("filefinder.png")
        environment["ARCH"] = "x86_64"
        destination = output / f"FileFinder-{VERSION}-x86_64.AppImage"
        run([args.appimagetool.resolve(), appdir, destination], env=environment)
        print(f"Built {destination}")


if __name__ == "__main__":
    main()
