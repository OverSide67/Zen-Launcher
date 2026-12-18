# Zen Launcher

A small, clean **offline-mode launcher for Minecraft: Java Edition**, written in Python
with [CustomTkinter](https://customtkinter.tomschimansky.com/).

> Zen Launcher is not affiliated with Mojang or Microsoft. There is no Microsoft login:
> it is meant for singleplayer and for offline-mode (`online-mode=false`) servers.

## Features

- Downloads any release (optionally snapshots) straight from Mojang: client, libraries, assets, logging config.
- SHA-1 verified, resumable-by-cache downloads with 8 parallel workers and retries.
- Offline player UUID identical to what a vanilla offline server assigns.
- Finds an installed Java matching the version, or downloads Mojang's own runtime automatically.
- Handles old (`minecraftArguments`) and new (`arguments` + rules) version JSON, native libraries and legacy assets.
- Supports modded profiles that use `inheritsFrom` (Fabric, Quilt, ...) if you drop them into `versions/`.
- Memory slider, custom Java path, extra JVM arguments, custom game folder.

## Run

Requires Python 3.10+ (with Tk).

```
python -m pip install -r requirements.txt
python launcher.py
```

Files live in `%APPDATA%\ZenLauncher` (Windows), `~/Library/Application Support/ZenLauncher` (macOS)
or `~/.local/share/ZenLauncher` (Linux). The game itself is in the `minecraft` subfolder.

## Tests

```
python -m pip install pytest
python -m pytest
```

The tests run without network access: a fake "Mojang" is served from local files.

## Windows executable

Tagging a commit `vX.Y.Z` builds `ZenLauncher.exe` in GitHub Actions and attaches it to a release.
Locally:

```
python -m pip install -r requirements-dev.txt
python -m PyInstaller --noconfirm --onefile --windowed --name ZenLauncher --collect-all customtkinter launcher.py
```

## Layout

```
launcher.py            entry point
zen_launcher/
  ui.py                CustomTkinter interface
  launch.py            install + build command + start process
  manifest.py          version manifest, version JSON, inheritsFrom
  libraries.py         library resolution, classpath, natives
  assets.py            asset index and objects
  downloader.py        parallel verified downloads
  java.py, runtime.py  Java detection and Mojang runtime download
  args.py, rules.py    command line and rule evaluation
  offline.py           offline UUID and nickname validation
  config.py, paths.py  settings and locations
tests/
```

## License

GPL-3.0, see [LICENSE](LICENSE).
