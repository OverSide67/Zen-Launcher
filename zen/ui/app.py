"""Окно лаунчера (CustomTkinter). Все тяжёлые операции идут в потоках, общение с UI через очередь."""
from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import traceback
from tkinter import filedialog, messagebox

import customtkinter as ctk

from .. import __version__, launch
from ..config import Paths, Settings, total_ram_mb
from ..net import Cancelled
from ..offline import offline_uuid, valid_nickname
from ..versions import fetch_manifest, local_versions

BG, PANEL, CARD, GREEN, GREEN_H = "#101512", "#171F1A", "#1D2921", "#75D69A", "#5DBB81"
TEXT, MUTED, DANGER = "#E8F0EA", "#91A197", "#E5736F"
CHANNELS = {"Релизы": ("release",), "Снапшоты": ("snapshot",), "Старые": ("old_beta", "old_alpha")}


class App(ctk.CTk):
    def __init__(self) -> None:
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("green")
        super().__init__()
        self.s = Settings.load()
        self.q: queue.Queue = queue.Queue()
        self.remote: list[dict] = []
        self.latest_release = ""
        self.cancel = threading.Event()
        self.proc: subprocess.Popen | None = None
        self.busy = False
        self._last_frac = -1.0

        self.title(f"Zen Launcher {__version__}")
        self.geometry("1000x680")
        self.minsize(860, 600)
        self.configure(fg_color=BG)
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self._sidebar()
        body = ctk.CTkFrame(self, fg_color="transparent")
        body.grid(row=0, column=1, sticky="nsew", padx=36, pady=30)
        body.grid_columnconfigure(0, weight=1)
        body.grid_rowconfigure(0, weight=1)
        self.pages = {n: ctk.CTkFrame(body, fg_color="transparent") for n in ("home", "settings", "console")}
        for p in self.pages.values():
            p.grid(row=0, column=0, sticky="nsew")
        self._home(self.pages["home"])
        self._settings(self.pages["settings"])
        self._console(self.pages["console"])
        self._show("home")
        self._refresh_versions()
        self.protocol("WM_DELETE_WINDOW", self._close)
        threading.Thread(target=self._load_manifest, daemon=True).start()
        self.after(60, self._pump)

    # ---------- построение UI ----------
    def _sidebar(self) -> None:
        sb = ctk.CTkFrame(self, width=210, corner_radius=0, fg_color=PANEL)
        sb.grid(row=0, column=0, sticky="nsew")
        sb.grid_propagate(False)
        ctk.CTkLabel(sb, text="ZEN", text_color=GREEN, font=ctk.CTkFont(size=30, weight="bold")).pack(anchor="w", padx=26, pady=(30, 0))
        ctk.CTkLabel(sb, text="MINECRAFT LAUNCHER", text_color=MUTED, font=ctk.CTkFont(size=10, weight="bold")).pack(anchor="w", padx=28, pady=(0, 30))
        self.nav: dict[str, ctk.CTkButton] = {}
        for key, label in (("home", "▶  Играть"), ("settings", "⚙  Настройки"), ("console", "▤  Консоль")):
            b = ctk.CTkButton(sb, text=label, anchor="w", height=42, corner_radius=9, fg_color="transparent",
                              hover_color="#26382C", text_color=MUTED, command=lambda k=key: self._show(k))
            b.pack(fill="x", padx=14, pady=3)
            self.nav[key] = b
        ctk.CTkLabel(sb, text=f"v{__version__} • офлайн-режим", text_color="#718078", font=ctk.CTkFont(size=10)).pack(side="bottom", anchor="w", padx=24, pady=20)

    def _show(self, name: str) -> None:
        self.pages[name].tkraise()
        for k, b in self.nav.items():
            b.configure(fg_color="#26382C" if k == name else "transparent", text_color=GREEN if k == name else MUTED)

    def _title(self, parent, text: str, sub: str) -> None:
        ctk.CTkLabel(parent, text=text, text_color=TEXT, font=ctk.CTkFont(size=28, weight="bold")).pack(anchor="w")
        ctk.CTkLabel(parent, text=sub, text_color=MUTED, font=ctk.CTkFont(size=13)).pack(anchor="w", pady=(6, 24))

    def _label(self, parent, text: str, pady=(0, 0)) -> None:
        ctk.CTkLabel(parent, text=text, text_color=TEXT).pack(anchor="w", padx=24, pady=pady)

    def _home(self, page) -> None:
        self._title(page, "Твой Minecraft, твои правила.", "Выбери версию, введи ник и играй — всё нужное скачается само.")
        card = ctk.CTkFrame(page, fg_color=PANEL, corner_radius=18)
        card.pack(fill="x")
        ctk.CTkLabel(card, text="ПРОФИЛЬ", text_color=GREEN, font=ctk.CTkFont(size=11, weight="bold")).pack(anchor="w", padx=24, pady=(22, 14))
        self._label(card, "Ник игрока")
        self.nick_var = ctk.StringVar(value=self.s.nickname)
        self.nick_var.trace_add("write", lambda *_: self._on_nick())
        ctk.CTkEntry(card, textvariable=self.nick_var, placeholder_text="3–16 символов: A–Z, 0–9, _", height=42,
                     fg_color="#111813", border_color="#34463A").pack(fill="x", padx=24, pady=(6, 2))
        self.uuid_lbl = ctk.CTkLabel(card, text="", text_color=MUTED, font=ctk.CTkFont(size=11))
        self.uuid_lbl.pack(anchor="w", padx=26, pady=(0, 14))
        self._label(card, "Версия")
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=24, pady=(6, 20))
        row.grid_columnconfigure(0, weight=1)
        self.ver_var = ctk.StringVar(value=self.s.version)
        self.ver_menu = ctk.CTkOptionMenu(row, variable=self.ver_var, values=["—"], height=40, fg_color="#293B30",
                                          button_color="#365B43", button_hover_color="#477454")
        self.ver_menu.grid(row=0, column=0, sticky="ew", padx=(0, 12))
        self.channel = ctk.CTkSegmentedButton(row, values=list(CHANNELS), command=self._on_channel, selected_color="#365B43")
        self.channel.set(self.s.channel if self.s.channel in CHANNELS else "Релизы")
        self.channel.grid(row=0, column=1)
        self.bar = ctk.CTkProgressBar(page, height=8, progress_color=GREEN, fg_color=PANEL)
        self.bar.set(0)
        self.bar.pack(fill="x", pady=(26, 8))
        self.status = ctk.CTkLabel(page, text="Готов к запуску", text_color=MUTED)
        self.status.pack(anchor="w")
        self.play_btn = ctk.CTkButton(page, text="ИГРАТЬ", height=52, corner_radius=12, fg_color=GREEN, hover_color=GREEN_H,
                                      text_color="#102016", font=ctk.CTkFont(size=15, weight="bold"), command=self._play)
        self.play_btn.pack(fill="x", pady=(16, 0))
        self._on_nick()

    def _settings(self, page) -> None:
        self._title(page, "Настройки", "Сохраняются при запуске игры и при закрытии лаунчера.")
        card = ctk.CTkFrame(page, fg_color=PANEL, corner_radius=18)
        card.pack(fill="x")
        self.ram_max = max(2048, min(32768, (total_ram_mb() - 1024) // 512 * 512))
        self.ram_lbl = ctk.CTkLabel(card, text="", text_color=TEXT)
        self.ram_lbl.pack(anchor="w", padx=24, pady=(22, 0))
        steps = max(1, (self.ram_max - 1024) // 512)
        self.ram = ctk.CTkSlider(card, from_=1024, to=self.ram_max, number_of_steps=steps, progress_color=GREEN, button_color=GREEN,
                                 command=lambda v: self.ram_lbl.configure(text=f"Оперативная память: {int(v) / 1024:.1f} ГБ"))
        self.ram.set(min(max(self.s.ram_mb, 1024), self.ram_max))
        self.ram.pack(fill="x", padx=24, pady=(8, 16))
        self.ram_lbl.configure(text=f"Оперативная память: {int(self.ram.get()) / 1024:.1f} ГБ")
        self.java_var = ctk.StringVar(value=self.s.java_path)
        self._path_row(card, "Java (пусто — подобрать или скачать автоматически)", self.java_var, self._pick_java)
        self.jvm_var = ctk.StringVar(value=self.s.jvm_args)
        self._label(card, "Дополнительные JVM-аргументы")
        ctk.CTkEntry(card, textvariable=self.jvm_var, height=38, fg_color="#111813", border_color="#34463A").pack(fill="x", padx=24, pady=(6, 14))
        self.dir_var = ctk.StringVar(value=self.s.game_dir or str(self.s.game_path))
        self._path_row(card, "Папка игры", self.dir_var, self._pick_dir)
        self.keep_var = ctk.BooleanVar(value=self.s.keep_open)
        ctk.CTkCheckBox(card, text="Не скрывать лаунчер во время игры", variable=self.keep_var, fg_color=GREEN, hover_color=GREEN_H,
                        text_color=TEXT, checkmark_color="#102016").pack(anchor="w", padx=24, pady=(2, 16))
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=24, pady=(0, 22))
        ctk.CTkButton(row, text="Сохранить", fg_color=GREEN, hover_color=GREEN_H, text_color="#102016", command=self._save).pack(side="left")
        ctk.CTkButton(row, text="Открыть папку игры", fg_color="#293B30", hover_color="#365B43", command=self._open_dir).pack(side="left", padx=10)

    def _path_row(self, parent, label: str, var, cmd) -> None:
        self._label(parent, label)
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", padx=24, pady=(6, 14))
        row.grid_columnconfigure(0, weight=1)
        ctk.CTkEntry(row, textvariable=var, height=38, fg_color="#111813", border_color="#34463A").grid(row=0, column=0, sticky="ew")
        ctk.CTkButton(row, text="…", width=44, height=38, fg_color="#293B30", hover_color="#365B43", command=cmd).grid(row=0, column=1, padx=(8, 0))

    def _console(self, page) -> None:
        self._title(page, "Консоль", "Вывод игры и лог лаунчера.")
        self.log = ctk.CTkTextbox(page, fg_color="#0B100D", text_color="#C9D6CD", font=ctk.CTkFont(family="Consolas", size=12), state="disabled")
        self.log.pack(fill="both", expand=True)
        row = ctk.CTkFrame(page, fg_color="transparent")
        row.pack(fill="x", pady=(10, 0))
        ctk.CTkButton(row, text="Очистить", width=100, fg_color="#293B30", hover_color="#365B43", command=self._clear_log).pack(side="left")
        ctk.CTkButton(row, text="Копировать всё", width=130, fg_color="#293B30", hover_color="#365B43", command=self._copy_log).pack(side="left", padx=8)

    # ---------- версии ----------
    def _load_manifest(self) -> None:
        try:
            self.q.put(("manifest", fetch_manifest()))
        except Exception as e:  # noqa: BLE001
            self.q.put(("log", f"Не удалось получить список версий: {e}"))
            self.q.put(("status", "Нет связи с Mojang — доступны только установленные версии"))

    def _on_manifest(self, data: dict) -> None:
        self.remote = data["versions"]
        self.latest_release = data.get("latest", {}).get("release", "")
        self._refresh_versions()

    def _refresh_versions(self) -> None:
        kinds = CHANNELS[self.channel.get()] if hasattr(self, "channel") else ("release",)
        remote_ids = {v["id"] for v in self.remote}
        local = [v for v in local_versions(Paths(self.s.game_path)) if v not in remote_ids]
        ids = local + [v["id"] for v in self.remote if v["type"] in kinds]
        if not ids:
            ids = ["—"]
        self.ver_menu.configure(values=ids)
        cur = self.ver_var.get()
        if cur not in ids:
            self.ver_var.set(self.latest_release if self.latest_release in ids else ids[0])

    def _on_channel(self, _value: str) -> None:
        self._refresh_versions()

    def _on_nick(self) -> None:
        n = self.nick_var.get().strip()
        if not n:
            self.uuid_lbl.configure(text="", text_color=MUTED)
        elif valid_nickname(n):
            self.uuid_lbl.configure(text=f"Офлайн-UUID: {offline_uuid(n)}", text_color=MUTED)
        else:
            self.uuid_lbl.configure(text="Ник: 3–16 символов, только латиница, цифры и _", text_color=DANGER)

    # ---------- настройки ----------
    def _collect(self) -> None:
        self.s.nickname = self.nick_var.get().strip()
        self.s.version = self.ver_var.get() if self.ver_var.get() != "—" else ""
        self.s.channel = self.channel.get()
        self.s.ram_mb = int(self.ram.get())
        self.s.java_path = self.java_var.get().strip()
        self.s.jvm_args = self.jvm_var.get().strip()
        gd = self.dir_var.get().strip()
        self.s.game_dir = "" if gd == str(Settings().game_path) else gd
        self.s.keep_open = bool(self.keep_var.get())

    def _save(self) -> None:
        self._collect()
        try:
            self.s.save()
        except OSError as e:
            messagebox.showerror("Zen Launcher", f"Не удалось сохранить настройки: {e}")
            return
        self._refresh_versions()
        self._status("Настройки сохранены")

    def _pick_java(self) -> None:
        p = filedialog.askopenfilename(title="Выбери java.exe" if sys.platform == "win32" else "Выбери java")
        if p:
            self.java_var.set(p)

    def _pick_dir(self) -> None:
        p = filedialog.askdirectory(title="Папка игры")
        if p:
            self.dir_var.set(p)

    def _open_dir(self) -> None:
        d = self.s.game_path if not self.dir_var.get().strip() else type(self.s.game_path)(self.dir_var.get().strip())
        d.mkdir(parents=True, exist_ok=True)
        if sys.platform == "win32":
            os.startfile(d)  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(d)])

    # ---------- запуск ----------
    def _play(self) -> None:
        if self.proc is not None:
            return
        if self.busy:  # кнопка работает как «Отмена»
            self.cancel.set()
            self._status("Отмена…")
            return
        self._collect()
        if not valid_nickname(self.s.nickname):
            messagebox.showwarning("Zen Launcher", "Введи ник: 3–16 символов, латиница, цифры и _.")
            return
        if not self.s.version:
            messagebox.showwarning("Zen Launcher", "Версия не выбрана.")
            return
        try:
            self.s.save()
        except OSError:
            pass
        self.cancel = threading.Event()
        self.busy = True
        self._last_frac = -1.0
        self.play_btn.configure(text="ОТМЕНА", fg_color="#3A4A40", hover_color="#4A5C50", text_color=TEXT)
        index = {v["id"]: v for v in self.remote}
        threading.Thread(target=self._worker, args=(self.s.version, index), daemon=True).start()

    def _worker(self, vid: str, index: dict) -> None:
        try:
            plan = launch.prepare(self.s, vid, index, stage=lambda t: self.q.put(("status", t)),
                                  progress=self._progress_cb, cancel=self.cancel)
            self.q.put(("log", f"[Zen] Java: {plan.java}"))
            self.q.put(("log", f"[Zen] Запуск {plan.version} как {self.s.nickname}"))
            self.proc = launch.start(plan, lambda l: self.q.put(("log", l)), lambda c: self.q.put(("exit", c)))
            self.q.put(("started",))
        except Cancelled:
            self.q.put(("idle", "Отменено"))
        except Exception as e:  # noqa: BLE001
            self.q.put(("log", traceback.format_exc()))
            self.q.put(("error", str(e)))

    def _progress_cb(self, done: int, total: int) -> None:
        frac = done / total if total else 0.0
        if abs(frac - self._last_frac) >= 0.005 or frac >= 1.0:
            self._last_frac = frac
            self.q.put(("progress", frac))

    # ---------- события из потоков ----------
    def _pump(self) -> None:
        try:
            while True:
                kind, *args = self.q.get_nowait()
                getattr(self, f"_on_{kind}")(*args)
        except queue.Empty:
            pass
        self.after(60, self._pump)

    def _status(self, text: str) -> None:
        self.status.configure(text=text)

    def _on_status(self, text: str) -> None:
        self._status(text)
        self.bar.set(0)
        self._last_frac = -1.0

    def _on_progress(self, frac: float) -> None:
        self.bar.set(min(1.0, frac))

    def _on_log(self, line: str) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", line + "\n")
        if int(self.log.index("end-1c").split(".")[0]) > 5000:
            self.log.delete("1.0", "500.0")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _on_started(self) -> None:
        if self.proc is None or self.proc.poll() is not None:  # игра успела закрыться раньше
            self.proc = None
            return
        self.bar.set(1)
        self._status("Игра запущена")
        self.play_btn.configure(text="ИГРА ЗАПУЩЕНА", state="disabled")
        if not self.s.keep_open:
            self.withdraw()

    def _on_exit(self, code: int) -> None:
        self.proc = None
        self.deiconify()
        self._on_idle("Игра закрыта" if code == 0 else f"Игра завершилась с кодом {code}")
        if code != 0:
            self._show("console")
            messagebox.showwarning("Zen Launcher", f"Игра завершилась с кодом {code}.\nПодробности — на вкладке «Консоль».")

    def _on_error(self, msg: str) -> None:
        self._on_idle("Ошибка")
        self._show("console")
        messagebox.showerror("Zen Launcher", msg)

    def _on_idle(self, text: str) -> None:
        self.busy = False
        self.bar.set(0)
        self._status(text)
        self.play_btn.configure(text="ИГРАТЬ", state="normal", fg_color=GREEN, hover_color=GREEN_H, text_color="#102016")

    def _clear_log(self) -> None:
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")

    def _copy_log(self) -> None:
        self.clipboard_clear()
        self.clipboard_append(self.log.get("1.0", "end"))

    def _close(self) -> None:
        self.cancel.set()
        try:
            self._collect()
            self.s.save()
        except Exception:  # noqa: BLE001
            pass
        self.destroy()
