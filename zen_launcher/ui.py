"""CustomTkinter interface."""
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
    BG = "#101512"
    PANEL = "#171F1A"
    CARD = "#1D2921"
    GREEN = "#75D69A"
    MUTED = "#91A197"
    TEXT = "#E8F0EA"

    def __init__(self) -> None:
        super().__init__()
        self.settings = Settings.load()
        self.events: queue.Queue[tuple] = queue.Queue()
        self.cancel = threading.Event()
        self.busy = False
        self.remote_versions: list[str] = []

        self.title("Zen Launcher")
        self.geometry("1080x720")
        self.minsize(900, 620)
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

        sidebar = ctk.CTkFrame(self, width=225, corner_radius=0, fg_color=self.PANEL)
        sidebar.grid(row=0, column=0, sticky="nsew")
        sidebar.grid_propagate(False)
        ctk.CTkLabel(sidebar, text="ZEN", text_color=self.GREEN,
                     font=ctk.CTkFont(size=30, weight="bold")).pack(anchor="w", padx=28, pady=(32, 0))
        ctk.CTkLabel(sidebar, text="MINECRAFT LAUNCHER", text_color=self.MUTED,
                     font=ctk.CTkFont(size=10, weight="bold")).pack(anchor="w", padx=30, pady=(0, 35))
        self.nav: dict[str, ctk.CTkButton] = {}
        for key, label in (("home", "⌂ Home"), ("installs", "▤ Installations"), ("settings", "⚙ Settings")):
            btn = ctk.CTkButton(sidebar, text=label, anchor="w", height=43, corner_radius=9,
                                fg_color="transparent", hover_color="#26382C", text_color=self.MUTED,
                                command=lambda k=key: self._show_page(k))
            btn.pack(fill="x", padx=15, pady=4)
            self.nav[key] = btn
        ctk.CTkLabel(sidebar, text=f"ZEN LAUNCHER • v{__version__}", text_color="#718078",
                     font=ctk.CTkFont(size=10)).pack(side="bottom", anchor="w", padx=25, pady=24)

        self.content = ctk.CTkFrame(self, fg_color="transparent")
        self.content.grid(row=0, column=1, sticky="nsew", padx=40, pady=34)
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
        for k, btn in self.nav.items():
            active = k == key
            btn.configure(fg_color="#26382C" if active else "transparent",
                          text_color=self.GREEN if active else self.MUTED)
        if key == "installs":
            self._refresh_installs()
        self.pages[key].tkraise()

    def _heading(self, parent, title: str, subtitle: str) -> None:
        ctk.CTkLabel(parent, text=title, text_color=self.TEXT,
                     font=ctk.CTkFont(size=28, weight="bold")).grid(row=0, column=0, sticky="w")
        ctk.CTkLabel(parent, text=subtitle, text_color=self.MUTED,
                     font=ctk.CTkFont(size=13)).grid(row=1, column=0, sticky="w", pady=(6, 22))

    # -------------------------------------------------------------------- home

    def _build_home(self) -> ctk.CTkFrame:
        page = ctk.CTkFrame(self.content, fg_color="transparent")
        page.grid_columnconfigure(0, weight=1)
        page.grid_rowconfigure(4, weight=1)
        self._heading(page, "Your Minecraft, your way.", "A calm, lightweight home for your Minecraft adventures.")

        profile = ctk.CTkFrame(page, fg_color=self.PANEL, corner_radius=18)
        profile.grid(row=2, column=0, sticky="ew")
        profile.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(profile, text="GAME PROFILE", text_color=self.GREEN,
                     font=ctk.CTkFont(size=11, weight="bold")).grid(row=0, column=0, sticky="w", padx=25, pady=(20, 12))
        ctk.CTkLabel(profile, text="Player nickname", text_color=self.TEXT).grid(row=1, column=0, sticky="w", padx=25)
        self.name_entry = ctk.CTkEntry(profile, textvariable=self.username, placeholder_text="3–16 letters, digits or _",
                                       height=40, fg_color="#111813", border_color="#34463A")
        self.name_entry.grid(row=2, column=0, sticky="ew", padx=25, pady=(6, 14))
        ctk.CTkLabel(profile, text="Minecraft version", text_color=self.TEXT).grid(row=3, column=0, sticky="w", padx=25)
        self.version_menu = ctk.CTkOptionMenu(profile, variable=self.version, values=self._version_values(), height=38,
                                              fg_color="#293B30", button_color="#365B43", button_hover_color="#477454")
        self.version_menu.grid(row=4, column=0, sticky="ew", padx=25, pady=(6, 16))

        row = ctk.CTkFrame(profile, fg_color="transparent")
        row.grid(row=5, column=0, sticky="ew", padx=25, pady=(0, 22))
        row.grid_columnconfigure(0, weight=1)
        self.play_btn = ctk.CTkButton(row, text="PLAY", height=46, corner_radius=10, fg_color=self.GREEN,
                                      hover_color="#5DBB81", text_color="#102016",
                                      font=ctk.CTkFont(size=14, weight="bold"), command=self._play)
        self.play_btn.grid(row=0, column=0, sticky="ew")
        self.cancel_btn = ctk.CTkButton(row, text="Cancel", height=46, width=100, corner_radius=10,
                                        fg_color="#3A2B2B", hover_color="#563838", command=self._cancel)

        self.progress = ctk.CTkProgressBar(page, progress_color=self.GREEN, fg_color="#26382C")
        self.progress.set(0)
        self.progress.grid(row=3, column=0, sticky="ew", pady=(20, 4))
        self.status = ctk.CTkLabel(page, text="Ready", text_color=self.MUTED, anchor="w")
        self.status.grid(row=3, column=0, sticky="sw", pady=(0, 0))
        self.status.grid_configure(pady=(44, 0))

        self.log = ctk.CTkTextbox(page, fg_color="#0C110E", text_color="#B7C7BC", corner_radius=12,
                                  font=ctk.CTkFont(family="Consolas" if sys.platform.startswith("win") else "monospace", size=11))
        self.log.grid(row=4, column=0, sticky="nsew", pady=(14, 0))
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
        self._heading(page, "Installations", "Versions downloaded to this computer.")
        self.install_list = ctk.CTkScrollableFrame(page, fg_color=self.PANEL, corner_radius=14)
        self.install_list.grid(row=2, column=0, sticky="nsew")
        self.install_list.grid_columnconfigure(0, weight=1)
        ctk.CTkButton(page, text="Open game folder", height=38, fg_color="#293B30", hover_color="#365B43",
                      command=lambda: open_folder(self.settings.game_path())).grid(row=3, column=0, sticky="w", pady=(14, 0))
        return page

    def _refresh_installs(self) -> None:
        for child in self.install_list.winfo_children():
            child.destroy()
        versions = local_versions(self.settings.game_path())
        if not versions:
            ctk.CTkLabel(self.install_list, text="Nothing installed yet. Press PLAY on the Home page to download a version.",
                         text_color=self.MUTED).grid(row=0, column=0, sticky="w", padx=14, pady=14)
        for i, vid in enumerate(versions):
            ctk.CTkLabel(self.install_list, text=vid, text_color=self.TEXT).grid(row=i, column=0, sticky="w", padx=14, pady=6)
            ctk.CTkButton(self.install_list, text="Delete", width=80, height=30, fg_color="#3A2B2B", hover_color="#563838",
                          command=lambda v=vid: self._delete_version(v)).grid(row=i, column=1, padx=14, pady=6)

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
        self._heading(page, "Settings", "Memory, Java and where the game lives.")
        card = ctk.CTkFrame(page, fg_color=self.PANEL, corner_radius=18)
        card.grid(row=2, column=0, sticky="ew")
        card.grid_columnconfigure(0, weight=1)

        self.mem_var = ctk.IntVar(value=self.settings.memory_mb)
        self.mem_label = ctk.CTkLabel(card, text="", text_color=self.TEXT)
        self.mem_label.grid(row=0, column=0, columnspan=2, sticky="w", padx=25, pady=(22, 4))
        ctk.CTkSlider(card, from_=1024, to=16384, number_of_steps=30, variable=self.mem_var,
                      command=lambda _=None: self._update_mem_label()).grid(row=1, column=0, columnspan=2, sticky="ew", padx=25)
        self._update_mem_label()

        self.java_var = ctk.StringVar(value=self.settings.java_path)
        self.dir_var = ctk.StringVar(value=self.settings.game_dir)
        self.jvm_var = ctk.StringVar(value=self.settings.extra_jvm_args)
        self.snap_var = ctk.BooleanVar(value=self.settings.show_snapshots)

        def field(row: int, label: str, var: ctk.StringVar, placeholder: str, browse=None) -> None:
            ctk.CTkLabel(card, text=label, text_color=self.TEXT).grid(row=row, column=0, columnspan=2, sticky="w", padx=25, pady=(18, 4))
            ctk.CTkEntry(card, textvariable=var, placeholder_text=placeholder, height=38, fg_color="#111813",
                         border_color="#34463A").grid(row=row + 1, column=0, sticky="ew", padx=(25, 8 if browse else 25))
            if browse:
                ctk.CTkButton(card, text="Browse", width=90, height=38, fg_color="#293B30", hover_color="#365B43",
                              command=browse).grid(row=row + 1, column=1, padx=(0, 25))

        field(2, "Java executable (empty = detect automatically)", self.java_var, "auto", self._browse_java)
        field(4, "Game folder (empty = default)", self.dir_var, str(paths.default_game_dir()), self._browse_dir)
        field(6, "Extra JVM arguments", self.jvm_var, "-XX:+UseG1GC")
        ctk.CTkSwitch(card, text="Show snapshots and old versions in the list", variable=self.snap_var,
                      progress_color=self.GREEN).grid(row=8, column=0, columnspan=2, sticky="w", padx=25, pady=(20, 4))
        ctk.CTkButton(card, text="Save", height=40, fg_color=self.GREEN, hover_color="#5DBB81", text_color="#102016",
                      command=self._save_settings).grid(row=9, column=0, columnspan=2, sticky="ew", padx=25, pady=(14, 24))
        return page

    def _update_mem_label(self) -> None:
        mb = int(round(self.mem_var.get() / 512) * 512)
        self.mem_label.configure(text=f"Memory: {mb / 1024:.1f} GB")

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
        opts = LaunchOptions(username=name, version_id=s.version, game_dir=s.game_path(), runtime_dir=paths.runtime_dir(),
                             memory_mb=s.memory_mb, java_path=s.java_path, extra_jvm_args=s.extra_jvm_args)
        self.cancel.clear()
        self._set_busy(True)
        self._clear_log()
        threading.Thread(target=self._run, args=(opts,), daemon=True).start()

    def _run(self, opts: LaunchOptions) -> None:
        put = self.events.put
        launcher = Launcher(log=lambda m: put(("log", m)), progress=lambda st, d, t: put(("progress", st, d, t)), cancel=self.cancel)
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
        except Exception as e:  # shown to the user, not swallowed
            put(("done", str(e) or e.__class__.__name__))

    def _cancel(self) -> None:
        self.cancel.set()
        self.status.configure(text="Cancelling…")

    def _set_busy(self, busy: bool) -> None:
        self.busy = busy
        self.play_btn.configure(state="disabled" if busy else "normal", text="WORKING…" if busy else "PLAY")
        if busy:
            self.cancel_btn.grid(row=0, column=1, padx=(10, 0))
            self.progress.set(0)
            self.status.configure(text="Starting…")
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
        self.status.configure(text=f"{stage}: {done}/{total}")

    def _on_started(self) -> None:
        self.cancel_btn.grid_remove()
        self.progress.set(1)
        self.status.configure(text="Minecraft is running")

    def _on_done(self, error: str | None) -> None:
        self._set_busy(False)
        self.status.configure(text="Ready" if error is None else error)
        self._refresh_version_menu()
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
