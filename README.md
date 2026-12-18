# Zen Launcher

**An open-source Minecraft: Java Edition launcher built with Go and Fyne.**

Zen Launcher aims to provide a clean, lightweight desktop interface for managing and launching Minecraft.

> **Project status: early prototype.** The current version contains the desktop UI scaffold. Minecraft downloading, asset/library resolution, authentication, and the actual game launch flow are not implemented yet.

## Features

- Native desktop UI built with [Go](https://go.dev/) and [Fyne](https://fyne.io/).
- Dark interface with green accents.
- Player nickname and version selection UI.
- GitHub Actions builds for Windows and Linux.

## Build locally

You need Go 1.23 or newer and a C compiler supported by Fyne.

### Windows

Install Go and MSYS2 UCRT64 GCC, then run in PowerShell:

```powershell
$env:Path = "C:\msys64\ucrt64\bin;" + $env:Path
$env:CGO_ENABLED = "1"
$env:CC = "gcc"
go mod tidy
go run ./cmd/zenlauncher
```

### Linux

Install the Fyne build dependencies (package names shown for Ubuntu/Debian):

```bash
sudo apt-get install gcc libgl1-mesa-dev xorg-dev libxkbcommon-dev
go mod tidy
go run ./cmd/zenlauncher
```

## Automated builds

Every push to `main`, pull request targeting `main`, or manual workflow run builds:

- Windows: `ZenLauncher-windows-amd64.exe`
- Linux: `ZenLauncher-linux-amd64`

Open the repository's **Actions** tab, select a successful run, and download the build from **Artifacts**.

## Contributing

Issues and pull requests are welcome. If you want to contribute, please open an issue first for large changes so we can discuss the approach.

## License

GNU General Public License v3.0 (GPL-3.0), as selected for this repository.
