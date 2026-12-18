# Zen Launcher

**An open-source Minecraft: Java Edition launcher prototype built with Python.**

Zen Launcher is a clean, lightweight desktop interface for managing and launching Minecraft.

> **Project status: early prototype.** The current version provides the launcher interface only. Minecraft downloading, asset/library resolution, authentication, and actual game launching are not implemented yet.

## Features

- Python desktop app using [CustomTkinter](https://customtkinter.tomschimansky.com/).
- Dark interface with green accents.
- Player nickname and version selection UI.
- Windows executable builds through GitHub Actions.

## Run locally

Requires Python 3.10 or newer.

```powershell
py -m pip install -r requirements.txt
py launcher.py
```

## Build a Windows executable

```powershell
py -m pip install -r requirements.txt
py -m PyInstaller --noconfirm --onefile --windowed --name ZenLauncher launcher.py
```

The executable will be created at `dist/ZenLauncher.exe`.

## Automated builds

Push to `main` or run the workflow manually from the Actions tab. Download the Windows executable from the successful run's **Artifacts** section.

## Contributing

Issues and pull requests are welcome. Please open an issue before making large changes.

## License

GNU General Public License v3.0 (GPL-3.0). See the LICENSE file.
