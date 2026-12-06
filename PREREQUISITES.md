# Prerequisites

FileFinder needs Python 3.10+, GTK 4, libadwaita, PyGObject, and the search tools you want to use.

## 1. GUI libraries

```bash
sudo apt install -y python3-gi gir1.2-gtk-4.0 gir1.2-adw-1
```

## 2. Search tools

Install the engines you plan to use. Only `fd` or `fdfind` is strictly needed for the default commands.

```bash
sudo apt install -y fd-find fzf ripgrep
```

On Ubuntu, `fd-find` installs the binary as `fdfind`. FileFinder's fd engine
uses `fdfind` automatically if a compatible `fd` is unavailable. A shell alias
is not needed.

FSearch is optional. Install it from its PPA or Flatpak (`io.github.cboxdoerfer.FSearch`).

## 3. Check the tools

```bash
fdfind --version   # or: fd --version
rg --version
fzf --version
```

The engine dropdown always lists all five engines. If a tool is missing, selecting or running its command shows a message instead of running it. `fzf` uses `fd` when available and otherwise falls back to `fdfind`.

## 4. Display server

The app starts under X11 by default (`GDK_BACKEND=x11`), because GTK's Wayland backend can fail on some systems. To try Wayland instead:

```bash
GDK_BACKEND=wayland python3 -m filefinder
```

## Troubleshooting

| Problem | Fix |
|---|---|
| `No module named filefinder` | Run from the folder containing `filefinder`, not from inside `filefinder`. |
| `Could not start 'fd'` | Install `fd-find` (or `fdfind`) and check `which fdfind`. |
| `The Adw namespace is not available` | Install `gir1.2-adw-1`. |
| `libpthread.so.0: undefined symbol: __libc_pthread_init` in VS Code's Snap terminal | Use a regular desktop terminal, or run the command below to remove inherited Snap GTK module paths. |
| `Settings schema ... antialiasing` abort | Keep the default X11 backend; do not set `GDK_BACKEND=wayland`. |
| FSearch won't open | Install FSearch, or check that the Flatpak is installed with `flatpak list`. |

From the folder containing `filefinder`, the VS Code Snap workaround is:

```bash
env -u GIO_MODULE_DIR -u GTK_PATH -u GTK_EXE_PREFIX -u GTK_IM_MODULE_FILE \
    -u GDK_PIXBUF_MODULE_FILE -u GDK_PIXBUF_MODULEDIR python3 -m filefinder
```
