# FileFinder

A native Ubuntu / Zorin desktop app (GTK4 + libadwaita, no browser) that front-ends four search tools:
RPKirchin-creator Version 1.0.2

- **fd** / **fdfind**: fast name search
- **ripgrep (rg)**: filename and file-content search
- **fzf**: fuzzy ranking of an fd or ripgrep file list (`fzf --filter`)
- **FSearch**: opens the FSearch GUI with your query

![Page1](Screenshot1.png)

![about](Screenshot2.png)

![dependecies](Screenshot3.png)








## Using the app

- **About** shows the app information and links to the prerequisites and search tools.
- **Engine** dropdown: choose fd, fdfind, ripgrep, fzf or FSearch.
- **Folder** dropdown: Home, your standard folders, or the entire filesystem (`/`). Use **Browse…** for any other folder.
- **Commands**: click a command to run it, or select it and press **Run**.
- **Show results as found** is selected by default. Clear it before starting a search to wait until the search ends. Both modes show at most 5,000 results; fuzzy searches may wait for ranking before displaying matches.
- A spinner and **Searching…** indicate an active search; **Search paused** appears when paused. The spinner does not represent a percentage completed.
- **Pause / Resume**, **Stop**, and **Close** control a running search. Stop keeps the results found so far.
- **Results**: double-click a file to open it with its default application.

## Install and run

See [PREREQUISITES.md](PREREQUISITES.md) for the packages to install. Run
the app from the folder **containing** `filefinder`, not from inside the
`filefinder` folder:

```bash
cd /home/bernie/Downloads/Projects/learn/FD-Filefinder
python3 -m filefinder
```

If you are already inside `filefinder`, run `cd ..` first. If you have moved
the project, use its new parent folder instead.

Run the headless backend tests from the same parent folder (no GUI needed):

```bash
python3 -m unittest -v filefinder.tests.test_backend
```

To add a launcher, copy `filefinder/filefinder.desktop` to `~/.local/share/applications/` and set its `Path=` to the folder containing `filefinder`.

## Debian package and AppImage

The packages in `dist/` were built on Ubuntu 24.04 / Zorin 18, on x86_64.

- Install the Debian package with `sudo apt install ./dist/filefinder_1.0.1_all.deb`.
  The small package contains the app; APT installs the required Python and GTK
  libraries, fd-find, ripgrep, and fzf separately. On Ubuntu, the **fd** engine
  uses **fdfind** if a compatible **fd** is unavailable. FSearch is separate.
  If you installed an older package without the search tools, run
  `sudo apt install fd-find ripgrep fzf` and restart FileFinder.
- Run the AppImage with `./dist/FileFinder-1.0.1-x86_64.AppImage`. It includes
  Python, GTK, fd/fdfind, ripgrep, and fzf; FSearch is separate. If FUSE is
  unavailable, use `APPIMAGE_EXTRACT_AND_RUN=1 ./dist/FileFinder-1.0.1-x86_64.AppImage`.
  It requires an x86_64 system compatible with the Ubuntu 24.04 runtime.

To rebuild the Debian package, run `python3 packaging/build_deb.py`.
To rebuild the AppImage on Ubuntu 24.04 / Zorin 18 x86_64, install the GUI
prerequisites above and provide executable copies of
[linuxdeploy](https://github.com/linuxdeploy/linuxdeploy/releases) and
[appimagetool](https://github.com/AppImage/appimagetool/releases):

```bash
python3 packaging/build_appimage.py --linuxdeploy /path/to/linuxdeploy-x86_64.AppImage \
    --appimagetool /path/to/appimagetool-x86_64.AppImage
```

The AppImage build also uses `apt-get download`, `dpkg-deb`,
`glib-compile-schemas`, and `gdk-pixbuf-thumbnailer`, and downloads the three
search tools from the configured APT repositories without installing them. It
also downloads the AppImage runtime and its license notices.
