"""CustomTkinter interface — refreshed lobby-style Zen Launcher UI."""
from __future__ import annotations

import os
import queue
import shutil
import subprocess
import sys
import threading
from tkinter import filedialog, messagebox

import customtkinter as ctk

from . import __version__, paths
from .config import LATEST_RELEASE, Settings
from .downloader import Cancelled
from .launch import LaunchOptions, Launcher
from .manifest import fetch_manifest, list_remote, local_versions
from .offline import validate_username

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("green")

MAX_LOG_LINES = 1500


def open_folder(path) -> None:
    path.mkdir(parents=True, exist_ok=True)
    if sys.platform.startswith("win"):
        os.startfile(path)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    else:
        subprocess.Popen(["xdg-open", str(path)])


class ZenLauncher(ctk.CTk):
    BG = "#0B100E"
    SIDEBAR = "#101915"
    PANEL = "#151F19"
    PANEL_ALT = "#1B2921"
    FIELD = "#0D1510"
    GREEN = "#83E3A5"
    GREEN_DARK = "#315E42"
    TEXT = "#F0F6F1"
    MUTED = "#91A398"
    BORDER = "#293B30"

    def __init__(self) -> None:
        super().__init__()
        self.settings = Settings.load()
        self.events: queue.Queue[tuple] = queue.Queue()
        self.cancel = threading.Event()
        self.busy = False
        self.remote_versions: list[str] = []

        self.title("Zen Launcher")
        self.geometry("1180x780")
        self.minsize(980, 680)
        self.configure(fg_color=self.BG)

        self.username = ctk.StringVar(value=self.settings.username)
        self.version = ctk.StringVar(value=self.settings.version)

        self._build_ui()
        self._show_page("home")
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.after(80, self._poll)
        self._load_remote_versions()

    # ------------------------------------------------------------------ layout

    def _build_ui(self) -> None:
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)

        sidebar = ctk.CTkFrame(self, width=224, corner_radius=0, fg_color=self.SIDEBAR)
        sidebar.grid(row=0, column=0, sticky="nsew")
        sidebar.grid_propagate(False)

        brand = ctk.CTkFrame(sidebar, fg_color="transparent")
        brand.pack(fill="x", padx=25, pady=(28, 36))
        ctk.CTkLabel(brand, text="Z", text_color=self.BG, fg_color=self.GREEN,
                     corner_radius=12, width=42, height=42,
                     font=ctk.CTkFont(size=25, weight="bold")).pack(side="left")
        brand_text = ctk.CTkFrame(brand, fg_color="transparent")
        brand_text.pack(side="left", padx=11)
        ctk.CTkLabel(brand_text, text="ZEN", text_color=self.TEXT,
                     font=ctk.CTkFont(size=22, weight="bold")).pack(anchor="w")
        ctk.CTkLabel(brand_text, text="MINECRAFT", text_color=self.MUTED,
                     font=ctk.CTkFont(size=9, weight="bold")).pack(anchor="w")

        ctk.CTkLabel(sidebar, text="WORKSPACE", text_color="#607268",
                     font=ctk.CTkFont(size=10, weight="bold")).pack(anchor="w", padx=27, pady=(0, 10))
        self.nav: dict[str, ctk.CTkButton] = {}
        for key, label in (("home", "⌂   Overview"), ("installs", "▣   Installations"), ("settings", "⚙   Settings")):
            btn = ctk.CTkButton(
                sidebar, text=label, anchor="w", height=46, corner_radius=11,
                fg_color="transparent", hover_color=self.PANEL_ALT, text_color=self.MUTED,
                font=ctk.CTkFont(size=13, weight="bold"),
                command=lambda k=key: self._show_page(k),
            )
            btn.pack(fill="x", padx=13, pady=4)
            self.nav[key] = btn

        footer = ctk.CTkFrame(sidebar, fg_color="transparent")
        footer.pack(side="bottom", fill="x", padx=25, pady=23)
        ctk.CTkLabel(footer, text="●  READY TO PLAY", text_color=self.GREEN,
                     font=ctk.CTkFont(size=10, weight="bold")).pack(anchor="w")
        ctk.CTkLabel(footer, text=f"Zen Launcher  •  v{__version__}", text_color="#687A6F",
                     font=ctk.CTkFont(size=10)).pack(anchor="w", pady=(8, 0))

        self.content = ctk.CTkFrame(self, fg_color="transparent")
        self.content.grid(row=0, column=1, sticky="nsew", padx=34, pady=27)
        self.content.grid_columnconfigure(0, weight=1)
        self.content.grid_rowconfigure(0, weight=1)

        self.pages = {
            "home": self._build_home(),
            "installs": self._build_installs(),
            "settings": self._build_settings(),
        }
        for page in self.pages.values():
            page.grid(row=0, column=0, sticky="nsew")

    def _show_page(self, key: str) -> None:
        for name, btn in self.nav.items():
            active = name == key
            btn.configure(
                fg_color=self.GREEN_DARK if active else "transparent",
                text_color=self.TEXT if active else self.MUTED,
                hover_color=self.GREEN_DARK if active else self.PANEL_ALT,
            )
        if key == "installs":
            self._refresh_installs()
        self.pages[key].tkraise()

    def _heading(self, parent, title: str, subtitle: str) -> None:
        ctk.CTkLabel(parent, text=title, text_color=self.TEXT,
                     font=ctk.CTkFont(size=27, weight="bold")).grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(parent, text=subtitle, text_color=self.MUTED,
                     font=ctk.CTkFont(size=12)).grid(row=1, column=0, sticky="w", pady=(5, 0))

    def _section_label(self, parent, text: str, row: int, column: int = 0) -> None:
        ctk.CTkLabel(parent, text=text.upper(), text_color=self.MUTED,
                     font=ctk.CTkFont(size=10, weight="bold")).grid(
                         row=row, column=column, sticky="w", padx=20, pady=(17, 7))

    # -------------------------------------------------------------------- home

    def _build_home(self) -> ctk.CTkFrame:
        page = ctk.CTkFrame(self.content, fg_color="transparent")
        page.grid_columnconfigure(0, weight=3)
        page.grid_columnconfigure(1, weight=2)
        page.grid_rowconfigure(4, weight=1)

        header = ctk.CTkFrame(page, fg_color="transparent")
        header.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 20))
        self._heading(header, "Your next adventure starts here.", "A quieter, cleaner way to launch Minecraft.")
        ctk.CTkLabel(header, text="JAVA EDITION  /  OFFLINE PROFILE", text_color=self.GREEN,
                     font=ctk.CTkFont(size=10, weight="bold")).grid(row=0, column=1, rowspan=2, sticky="e", padx=(10, 0))

        hero = ctk.CTkFrame(page, fg_color="#1B3325", corner_radius=20, border_width=1, border_color="#2A5038")
        hero.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, 17))
        hero.grid_columnconfigure(0, weight=1)
        hero.grid_columnconfigure(1, weight=0)
        ctk.CTkLabel(hero, text="ZEN  /  MINECRAFT", text_color="#A7E9BA",
                     font=ctk.CTkFont(size=10, weight="bold")).grid(row=0, column=0, sticky="w", padx=24, pady=(20, 7))
        ctk.CTkLabel(hero, text="Make this world\nyours.", text_color="#F3FFF5",
                     justify="left", font=ctk.CTkFont(size=30, weight="bold")).grid(
                         row=1, column=0, sticky="w", padx=24, pady=(0, 8))
        ctk.CTkLabel(hero, text="Choose a version, set your player name and jump in.",
                     text_color="#B6D6C0", font=ctk.CTkFont(size=12)).grid(
                         row=2, column=0, sticky="w", padx=24, pady=(0, 21))
        art = ctk.CTkFrame(hero, fg_color="#244A32", corner_radius=18, width=150, height=128)
        art.grid(row=0, column=1, rowspan=3, padx=22, pady=18)
        art.grid_propagate(False)
        ctk.CTkLabel(art, text="✦", text_color="#B8F4C8",
                     font=ctk.CTkFont(size=62, weight="bold")).place(relx=.5, rely=.43, anchor="center")
        ctk.CTkLabel(art, text="EXPLORE", text_color="#B8DCC2",
                     font=ctk.CTkFont(size=9, weight="bold")).place(relx=.5, rely=.83, anchor="center")

        profile = ctk.CTkFrame(page, fg_color=self.PANEL, corner_radius=18,
                               border_width=1, border_color=self.BORDER)
        profile.grid(row=2, column=0, sticky="nsew", padx=(0, 9), pady=(0, 14))
        profile.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(profile, text="PLAY PROFILE", text_color=self.GREEN,
                     font=ctk.CTkFont(size=10, weight="bold")).grid(
                         row=0, column=0, sticky="w", padx=20, pady=(18, 12))
        ctk.CTkLabel(profile, text="Player nickname", text_color=self.TEXT,
                     font=ctk.CTkFont(size=12, weight="bold")).grid(row=1, column=0, sticky="w", padx=20)
        self.name_entry = ctk.CTkEntry(
            profile, textvariable=self.username, placeholder_text="Your in-game name",
            height=42, corner_radius=10, fg_color=self.FIELD, border_color=self.BORDER,
        )
        self.name_entry.grid(row=2, column=0, sticky="ew", padx=20, pady=(7, 13))
        ctk.CTkLabel(profile, text="Game version", text_color=self.TEXT,
                     font=ctk.CTkFont(size=12, weight="bold")).grid(row=3, column=0, sticky="w", padx=20)
        self.version_menu = ctk.CTkOptionMenu(
            profile, variable=self.version, values=self._version_values(), height=40,
            corner_radius=10, fg_color="#263D2D", button_color="#3A6948",
            button_hover_color="#4B805B", text_color=self.TEXT,
        )
        self.version_menu.grid(row=4, column=0, sticky="ew", padx=20, pady=(7, 17))
        buttons = ctk.CTkFrame(profile, fg_color="transparent")
        buttons.grid(row=5, column=0, sticky="ew", padx=20, pady=(0, 19))
        buttons.grid_columnconfigure(0, weight=1)
        self.play_btn = ctk.CTkButton(
            buttons, text="▶   PLAY NOW", height=48, corner_radius=12,
            fg_color=self.GREEN, hover_color="#68CB8B", text_color="#102016",
            font=ctk.CTkFont(size=14, weight="bold"), command=self._play,
        )
        self.play_btn.grid(row=0, column=0, sticky="ew")
        self.cancel_btn = ctk.CTkButton(
            buttons, text="Cancel", height=48, width=92, corner_radius=12,
            fg_color="#493333", hover_color="#604040", command=self._cancel,
        )

        info = ctk.CTkFrame(page, fg_color=self.PANEL, corner_radius=18,
                            border_width=1, border_color=self.BORDER)
        info.grid(row=2, column=1, sticky="nsew", padx=(9, 0), pady=(0, 14))
        info.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(info, text="YOUR GAME", text_color=self.GREEN,
                     font=ctk.CTkFont(size=10, weight="bold")).grid(
                         row=0, column=0, sticky="w", padx=19, pady=(18, 12))
        local_count = len(local_versions(self.settings.game_path()))
        self.local_count_label = ctk.CTkLabel(info, text=str(local_count), text_color=self.TEXT,
                                              font=ctk.CTkFont(size=31, weight="bold"))
        self.local_count_label.grid(row=1, column=0, sticky="w", padx=19)
        ctk.CTkLabel(info, text="installed versions", text_color=self.MUTED,
                     font=ctk.CTkFont(size=11)).grid(row=2, column=0, sticky="w", padx=19, pady=(0, 12))
        ctk.CTkFrame(info, height=1, fg_color=self.BORDER).grid(row=3, column=0, sticky="ew", padx=19, pady=4)
        ctk.CTkLabel(info, text="GAME DIRECTORY", text_color=self.MUTED,
                     font=ctk.CTkFont(size=9, weight="bold")).grid(row=4, column=0, sticky="w", padx=19, pady=(10, 4))
        ctk.CTkLabel(info, text=str(self.settings.game_path()), text_color=self.TEXT,
                     font=ctk.CTkFont(size=10), wraplength=190, justify="left").grid(
                         row=5, column=0, sticky="w", padx=19)
        ctk.CTkButton(info, text="Open folder  ↗", height=34, corner_radius=9,
                      fg_color=self.PANEL_ALT, hover_color="#294333",
                      command=lambda: open_folder(self.settings.game_path())).grid(
                          row=6, column=0, sticky="ew", padx=19, pady=(14, 18))

        status_card = ctk.CTkFrame(page, fg_color="transparent")
        status_card.grid(row=3, column=0, columnspan=2, sticky="ew", pady=(0, 8))
        status_card.grid_columnconfigure(0, weight=1)
        self.status = ctk.CTkLabel(status_card, text="●  Ready when you are",
                                   text_color=self.MUTED, anchor="w",
                                   font=ctk.CTkFont(size=11))
        self.status.grid(row=0, column=0, sticky="w", pady=(0, 7))
        self.progress = ctk.CTkProgressBar(status_card, height=7, corner_radius=5,
                                           progress_color=self.GREEN, fg_color=self.PANEL_ALT)
        self.progress.set(0)
        self.progress.grid(row=1, column=0, sticky="ew")

        log_card = ctk.CTkFrame(page, fg_color=self.PANEL, corner_radius=14,
                                border_width=1, border_color=self.BORDER)
        log_card.grid(row=4, column=0, columnspan=2, sticky="nsew", pady=(5, 0))
        log_card.grid_columnconfigure(0, weight=1)
        log_card.grid_rowconfigure(1, weight=1)
        ctk.CTkLabel(log_card, text="LAUNCH CONSOLE", text_color=self.MUTED,
                     font=ctk.CTkFont(size=9, weight="bold")).grid(
                         row=0, column=0, sticky="w", padx=15, pady=(10, 5))
        self.log = ctk.CTkTextbox(
            log_card, fg_color="#0A100C", text_color="#B8CABC", corner_radius=9,
            font=ctk.CTkFont(family="Consolas" if sys.platform.startswith("win") else "monospace", size=10),
        )
        self.log.grid(row=1, column=0, sticky="nsew", padx=10, pady=(0, 10))
        self.log.configure(state="disabled")
        return page

    def _version_values(self) -> list[str]:
        seen: dict[str, None] = {LATEST_RELEASE: None}
        for v in local_versions(self.settings.game_path()) + self.remote_versions:
            seen.setdefault(v, None)
        return list(seen)

    def _refresh_version_menu(self) -> None:
        values = self._version_values()
        self.version_menu.configure(values=values)
        if self.version.get() not in values:
            self.version.set(LATEST_RELEASE)

    def _load_remote_versions(self) -> None:
        def work() -> None:
            try:
                self.events.put(("versions", list_remote(fetch_manifest(), self.settings.show_snapshots), None))
            except Exception as e:
                self.events.put(("versions", [], str(e)))
        threading.Thread(target=work, daemon=True).start()

    # ------------------------------------------------------------ installations

    def _build_installs(self) -> ctk.CTkFrame:
        page = ctk.CTkFrame(self.content, fg_color="transparent")
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(2, weight=1)
        self._heading(page, "Installations", "All Minecraft versions available on this computer.")
        self.install_list = ctk.CTkScrollableFrame(
            page, fg_color=self.PANEL, corner_radius=16, border_width=1, border_color=self.BORDER)
        self.install_list.grid(row=2, column=0, sticky="nsew", pady=(20, 0))
        self.install_list.grid_columnconfigure(0, weight=1)
        ctk.CTkButton(page, text="Open game folder  ↗", height=40, corner_radius=10,
                      fg_color=self.PANEL_ALT, hover_color="#294333",
                      command=lambda: open_folder(self.settings.game_path())).grid(
                          row=3, column=0, sticky="w", pady=(14, 0))
        return page

    def _refresh_installs(self) -> None:
        for child in self.install_list.winfo_children():
            child.destroy()
        versions = local_versions(self.settings.game_path())
        if hasattr(self, "local_count_label"):
            self.local_count_label.configure(text=str(len(versions)))
        if not versions:
            ctk.CTkLabel(
                self.install_list,
                text="No installations yet. Choose a version on Overview and press PLAY NOW.",
                text_color=self.MUTED,
            ).grid(row=0, column=0, sticky="w", padx=18, pady=20)
        for i, vid in enumerate(versions):
            row = ctk.CTkFrame(self.install_list, fg_color=self.PANEL_ALT, corner_radius=10)
            row.grid(row=i, column=0, columnspan=2, sticky="ew", padx=12, pady=5)
            row.grid_columnconfigure(0, weight=1)
            ctk.CTkLabel(row, text="▣   " + vid, text_color=self.TEXT,
                         font=ctk.CTkFont(size=12, weight="bold")).grid(
                             row=0, column=0, sticky="w", padx=14, pady=12)
            ctk.CTkButton(row, text="Delete", width=76, height=30, corner_radius=8,
                          fg_color="#493333", hover_color="#604040",
                          command=lambda v=vid: self._delete_version(v)).grid(
                              row=0, column=1, padx=10, pady=7)

    def _delete_version(self, vid: str) -> None:
        if self.busy:
            messagebox.showinfo("Zen Launcher", "Wait until the current task finishes.")
            return
        if messagebox.askyesno("Delete version", f"Delete {vid}? Libraries and worlds are kept."):
            shutil.rmtree(self.settings.game_path() / "versions" / vid, ignore_errors=True)
            self._refresh_installs()
            self._refresh_version_menu()

    # ----------------------------------------------------------------- settings

    def _build_settings(self) -> ctk.CTkFrame:
        page = ctk.CTkFrame(self.content, fg_color="transparent")
        page.grid_columnconfigure(0, weight=1)
        self._heading(page, "Settings", "Tune memory, Java and your game directory.")
        card = ctk.CTkFrame(page, fg_color=self.PANEL, corner_radius=18,
                            border_width=1, border_color=self.BORDER)
        card.grid(row=2, column=0, sticky="ew", pady=(20, 0))
        card.grid_columnconfigure(0, weight=1)

        self.mem_var = ctk.IntVar(value=self.settings.memory_mb)
        self.mem_label = ctk.CTkLabel(card, text="", text_color=self.TEXT,
                                      font=ctk.CTkFont(size=13, weight="bold"))
        self.mem_label.grid(row=0, column=0, columnspan=2, sticky="w", padx=22, pady=(20, 5))
        ctk.CTkSlider(card, from_=1024, to=16384, number_of_steps=30, variable=self.mem_var,
                      progress_color=self.GREEN, button_color=self.GREEN,
                      button_hover_color="#68CB8B",
                      command=lambda _=None: self._update_mem_label()).grid(
                          row=1, column=0, columnspan=2, sticky="ew", padx=22)
        self._update_mem_label()

        self.java_var = ctk.StringVar(value=self.settings.java_path)
        self.dir_var = ctk.StringVar(value=self.settings.game_dir)
        self.jvm_var = ctk.StringVar(value=self.settings.extra_jvm_args)
        self.snap_var = ctk.BooleanVar(value=self.settings.show_snapshots)

        def field(row: int, label: str, var: ctk.StringVar, placeholder: str, browse=None) -> None:
            ctk.CTkLabel(card, text=label, text_color=self.TEXT,
                         font=ctk.CTkFont(size=12, weight="bold")).grid(
                             row=row, column=0, columnspan=2, sticky="w",
                             padx=22, pady=(15, 5))
            ctk.CTkEntry(card, textvariable=var, placeholder_text=placeholder, height=39,
                         corner_radius=9, fg_color=self.FIELD, border_color=self.BORDER).grid(
                             row=row + 1, column=0, sticky="ew", padx=(22, 8 if browse else 22))
            if browse:
                ctk.CTkButton(card, text="Browse", width=88, height=39, corner_radius=9,
                              fg_color=self.PANEL_ALT, hover_color="#294333",
                              command=browse).grid(row=row + 1, column=1, padx=(0, 22))

        field(2, "Java executable (empty = detect automatically)", self.java_var, "auto", self._browse_java)
        field(4, "Game folder (empty = default)", self.dir_var, str(paths.default_game_dir()), self._browse_dir)
        field(6, "Extra JVM arguments", self.jvm_var, "-XX:+UseG1GC")
        ctk.CTkSwitch(card, text="Show snapshots and old versions in the list",
                      variable=self.snap_var, progress_color=self.GREEN).grid(
                          row=8, column=0, columnspan=2, sticky="w", padx=22, pady=(19, 5))
        ctk.CTkButton(card, text="Save settings", height=42, corner_radius=10,
                      fg_color=self.GREEN, hover_color="#68CB8B", text_color="#102016",
                      font=ctk.CTkFont(size=12, weight="bold"),
                      command=self._save_settings).grid(
                          row=9, column=0, columnspan=2, sticky="ew", padx=22, pady=(14, 22))
        return page

    def _update_mem_label(self) -> None:
        mb = int(round(self.mem_var.get() / 512) * 512)
        self.mem_label.configure(text=f"Memory allocation: {mb / 1024:.1f} GB")

    def _browse_java(self) -> None:
        p = filedialog.askopenfilename(title="Select java executable")
        if p:
            self.java_var.set(p)

    def _browse_dir(self) -> None:
        p = filedialog.askdirectory(title="Select game folder")
        if p:
            self.dir_var.set(p)

    def _collect_settings(self) -> None:
        s = self.settings
        s.username = self.username.get().strip()
        s.version = self.version.get()
        s.memory_mb = int(round(self.mem_var.get() / 512) * 512)
        s.java_path = self.java_var.get().strip()
        s.game_dir = self.dir_var.get().strip()
        s.extra_jvm_args = self.jvm_var.get().strip()
        s.show_snapshots = bool(self.snap_var.get())

    def _save_settings(self) -> None:
        old_snap = self.settings.show_snapshots
        self._collect_settings()
        self.settings.save()
        if old_snap != self.settings.show_snapshots:
            self._load_remote_versions()
        self._refresh_version_menu()
        messagebox.showinfo("Zen Launcher", "Settings saved.")

    # ------------------------------------------------------------------- launch

    def _play(self) -> None:
        if self.busy:
            return
        name = self.username.get().strip()
        if not validate_username(name):
            messagebox.showwarning("Zen Launcher", "Nickname must be 3–16 characters: letters, digits or underscore.")
            return
        self._collect_settings()
        self.settings.save()
        s = self.settings
        opts = LaunchOptions(
            username=name, version_id=s.version, game_dir=s.game_path(),
            runtime_dir=paths.runtime_dir(), memory_mb=s.memory_mb,
            java_path=s.java_path, extra_jvm_args=s.extra_jvm_args,
        )
        self.cancel.clear()
        self._set_busy(True)
        self._clear_log()
        threading.Thread(target=self._run, args=(opts,), daemon=True).start()

    def _run(self, opts: LaunchOptions) -> None:
        put = self.events.put
        launcher = Launcher(
            log=lambda m: put(("log", m)),
            progress=lambda st, d, t: put(("progress", st, d, t)),
            cancel=self.cancel,
        )
        try:
            cmd, cwd = launcher.prepare(opts)
            proc = launcher.start(cmd, cwd)
            put(("started",))
            assert proc.stdout is not None
            for line in proc.stdout:
                put(("log", line.rstrip()))
            code = proc.wait()
            put(("done", None if code == 0 else f"Minecraft exited with code {code}"))
        except Cancelled:
            put(("done", "Cancelled"))
        except Exception as e:
            put(("done", str(e) or e.__class__.__name__))

    def _cancel(self) -> None:
        self.cancel.set()
        self.status.configure(text="Cancelling…")

    def _set_busy(self, busy: bool) -> None:
        self.busy = busy
        self.play_btn.configure(state="disabled" if busy else "normal",
                                text="WORKING…" if busy else "▶   PLAY NOW")
        if busy:
            self.cancel_btn.grid(row=0, column=1, padx=(9, 0))
            self.progress.set(0)
            self.status.configure(text="Preparing your game…")
        else:
            self.cancel_btn.grid_remove()

    # ------------------------------------------------------------------- events

    def _poll(self) -> None:
        try:
            while True:
                kind, *args = self.events.get_nowait()
                getattr(self, f"_on_{kind}")(*args)
        except queue.Empty:
            pass
        self.after(80, self._poll)

    def _on_log(self, text: str) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n")
        lines = int(self.log.index("end-1c").split(".")[0])
        if lines > MAX_LOG_LINES:
            self.log.delete("1.0", f"{lines - MAX_LOG_LINES}.0")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _clear_log(self) -> None:
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

    def _on_progress(self, stage: str, done: int, total: int) -> None:
        self.progress.set(done / total if total else 1)
        self.status.configure(text=f"●  {stage}: {done}/{total}")

    def _on_started(self) -> None:
        self.cancel_btn.grid_remove()
        self.progress.set(1)
        self.status.configure(text="●  Minecraft is running")

    def _on_done(self, error: str | None) -> None:
        self._set_busy(False)
        self.status.configure(text="●  Ready" if error is None else f"●  {error}")
        self._refresh_version_menu()
        self._refresh_installs()
        if error and error != "Cancelled":
            messagebox.showerror("Zen Launcher", error)

    def _on_versions(self, versions: list[str], error: str | None) -> None:
        if error:
            self._on_log(f"Could not load the version list ({error}). Installed versions are still available.")
            return
        self.remote_versions = versions
        self._refresh_version_menu()

    def _on_close(self) -> None:
        self._collect_settings()
        self.settings.save()
        self.destroy()


def main() -> None:
    ZenLauncher().mainloop()
