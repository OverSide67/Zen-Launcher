"""Окно лаунчера (CustomTkinter). Тяжёлые операции идут в потоках, общение с UI — через очередь."""
from __future__ import annotations

import io
import math
import os
import queue
import random
import subprocess
import sys
import threading
import tkinter as tk
import traceback
from pathlib import Path
from tkinter import filedialog, messagebox

import customtkinter as ctk
from PIL import Image, ImageTk

from .. import __version__, ely, launch
from ..config import Paths, Settings, total_ram_mb
from ..net import Cancelled
from ..offline import offline_uuid, valid_nickname
from ..versions import fetch_manifest, local_versions
from .theme import (ACCENTS, BG, BG_BOTTOM, BG_TOP, DANGER, FIELD, MUTED, PANEL, PANEL_BORDER, TAB_COLORS, TEXT,
                    avatar_palette, draw_character, draw_skin_character, mix, shade)

CHANNELS = {"Релизы": ("release",), "Снапшоты": ("snapshot",), "Старые": ("old_beta", "old_alpha")}
NAV = (("home", "Играть"), ("mods", "Моды"), ("settings", "Настройки"), ("console", "Консоль"))


def chunky(master, text: str, color: str, command=None, **kw) -> ctk.CTkButton:
    """Кнопка с «кубической» рамкой."""
    return ctk.CTkButton(master, text=text, command=command, fg_color=color, hover_color=shade(color, 1.18),
                         border_width=3, border_color=shade(color, 0.55), corner_radius=3, text_color="#ffffff",
                         font=kw.pop("font", ctk.CTkFont(size=14, weight="bold")), **kw)


class App(ctk.CTk):
    def __init__(self) -> None:
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("green")
        super().__init__()
        self.s = Settings.load()
        self.ely_session = ely.load_session()
        if self.ely_session:
            self.s.nickname = self.ely_session["profile"]["name"]
        self.accent = self.s.accent if self.s.accent in ACCENTS else ACCENTS[0]
        self.q: queue.Queue = queue.Queue()
        self.remote: list[dict] = []
        self.latest_release = ""
        self.cancel = threading.Event()
        self.proc: subprocess.Popen | None = None
        self.busy = False
        self.running = False
        self.current = "home"
        self._last_frac = -1.0
        self.pal = avatar_palette(self.s.nickname)
        self.skin_image = None
        self.skin_nick = ""
        self._skin_request_id = 0
        self._skin_after = None
        self._skin_drawn_nick = None
        self._skin_bob = 0.0
        self._t = 0.0

        self.title(f"Zen Launcher {__version__}")
        self.geometry("1100x700")
        self.minsize(940, 640)
        self.configure(fg_color=BG)
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)
        self._nav_bar()
        body = ctk.CTkFrame(self, fg_color=BG, corner_radius=0)
        body.grid(row=1, column=0, sticky="nsew")
        body.grid_columnconfigure(0, weight=1)
        body.grid_rowconfigure(0, weight=1)
        self.pages: dict[str, tk.Widget] = {}
        self.pages["home"] = self._home(body)
        self.pages["settings"] = self._settings(body)
        self.pages["mods"] = self._mods_page(body)
        self.pages["console"] = self._console(body)
        for p in self.pages.values():
            p.grid(row=0, column=0, sticky="nsew")
        self._show("home")
        self._apply_accent()
        self._refresh_versions()
        self.protocol("WM_DELETE_WINDOW", self._close)
        threading.Thread(target=self._load_manifest, daemon=True).start()
        self.after(60, self._pump)
        self.after(33, self._tick)

    # ---------- верхняя панель ----------
    def _nav_bar(self) -> None:
        bar = ctk.CTkFrame(self, height=66, corner_radius=0, fg_color="#0d0a21")
        bar.grid(row=0, column=0, sticky="ew")
        bar.grid_propagate(False)
        logo = ctk.CTkFrame(bar, fg_color=TAB_COLORS["home"], border_width=3, border_color=shade(TAB_COLORS["home"], 0.55), corner_radius=3)
        logo.pack(side="left", padx=(20, 16), pady=11)
        ctk.CTkLabel(logo, text="ZEN", text_color="#ffffff", font=ctk.CTkFont(size=22, weight="bold")).pack(padx=14, pady=2)
        self.nav: dict[str, ctk.CTkButton] = {}
        for key, label in NAV:
            b = chunky(bar, label, TAB_COLORS[key], command=lambda k=key: self._show(k), width=140, height=42)
            b.pack(side="left", padx=5, pady=11)
            self.nav[key] = b
        ctk.CTkLabel(bar, text=f"v{__version__} • офлайн-режим", text_color=MUTED, font=ctk.CTkFont(size=11)).pack(side="right", padx=22)

    def _show(self, name: str) -> None:
        self.current = name
        tk.Misc.tkraise(self.pages[name])  # у Canvas tkraise переопределён под теги
        for k, b in self.nav.items():
            base = TAB_COLORS[k]
            on = k == name
            b.configure(fg_color=base if on else shade(base, 0.5), border_color=shade(base, 0.55 if on else 0.35),
                        text_color="#ffffff" if on else "#bdb5e6")

    # ---------- главная: сцена на canvas ----------
    def _home(self, parent) -> tk.Canvas:
        cv = tk.Canvas(parent, bg=BG_TOP, highlightthickness=0, bd=0)
        self.cv = cv
        self.win: dict[str, int] = {}

        def put(name, widget, anchor):
            self.win[name] = cv.create_window(0, 0, window=widget, anchor=anchor)
            return widget

        # быстрые карточки слева
        self.cards = []
        for i, (title, sub, color, fn) in enumerate((
                ("Папка игры", "сохранения и настройки", "#7a52e0", lambda: self._open_path("")),
                ("Моды", "положи сюда .jar файлы", "#3fb04c", lambda: self._open_path("mods")),
                ("Скриншоты", "всё, что ты наснимал", "#2b8fd6", lambda: self._open_path("screenshots")))):
            put(f"card{i}", self._card(cv, title, sub, color, fn), "nw")

        # профиль справа
        chip = ctk.CTkFrame(cv, fg_color=PANEL, border_width=3, border_color=PANEL_BORDER, corner_radius=3)
        self.avatar = tk.Canvas(chip, width=46, height=46, bg=PANEL, highlightthickness=0)
        self.avatar.grid(row=0, column=0, rowspan=2, padx=(10, 8), pady=8)
        self.nick_var = ctk.StringVar(value=self.s.nickname)
        self.nick_var.trace_add("write", lambda *_: self._on_nick())
        self.nick_entry = ctk.CTkEntry(chip, textvariable=self.nick_var, placeholder_text="Твой ник", width=170, height=32,
                                       fg_color=FIELD, border_color=PANEL_BORDER, corner_radius=3)
        self.nick_entry.grid(row=0, column=1, padx=(0, 12), pady=(10, 0))
        self.uuid_lbl = ctk.CTkLabel(chip, text="", text_color=MUTED, font=ctk.CTkFont(size=9), anchor="w")
        self.uuid_lbl.grid(row=1, column=1, sticky="w", padx=(2, 12), pady=(0, 2))
        self.ely_btn = chunky(chip, "Войти через Ely.by", "#3b2f8f", self._ely_account_action,
                              width=170, height=28, font=ctk.CTkFont(size=11, weight="bold"))
        self.ely_btn.grid(row=2, column=1, sticky="w", padx=(0, 12), pady=(0, 4))
        self.skin_status = ctk.CTkLabel(chip, text="Ищу скин по нику…", text_color=MUTED,
                                        font=ctk.CTkFont(size=9), anchor="w")
        self.skin_status.grid(row=3, column=1, sticky="w", padx=(2, 12), pady=(0, 8))
        put("chip", chip, "ne")

        # статус, прогресс
        self.status = ctk.CTkLabel(cv, text="Готов к запуску", text_color=TEXT, font=ctk.CTkFont(size=13, weight="bold"),
                                   fg_color=BG_BOTTOM, corner_radius=0, anchor="w")
        put("status", self.status, "sw")
        self.bar = ctk.CTkProgressBar(cv, height=10, corner_radius=2, fg_color="#0d0a21", border_width=0)
        self.bar.set(0)
        put("bar", self.bar, "sw")

        # плашка запуска
        self.playbar = ctk.CTkFrame(cv, fg_color=PANEL, border_width=3, border_color=PANEL_BORDER, corner_radius=3, height=100)
        self.playbar.grid_propagate(False)
        self.playbar.grid_columnconfigure(1, weight=1)
        self.block = tk.Canvas(self.playbar, width=54, height=54, bg=PANEL, highlightthickness=0)
        self._draw_grass()
        self.block.grid(row=0, column=0, rowspan=2, padx=14, pady=14)
        self.ver_var = ctk.StringVar(value=self.s.version)
        self.ver_menu = ctk.CTkOptionMenu(self.playbar, variable=self.ver_var, values=["—"], height=34, corner_radius=3,
                                          fg_color="#2a2160", button_color="#3b2f8f", button_hover_color="#5242b8",
                                          font=ctk.CTkFont(size=14, weight="bold"), dropdown_font=ctk.CTkFont(size=13))
        self.ver_menu.grid(row=0, column=1, sticky="ew", padx=(0, 14), pady=(16, 4))
        self.channel = ctk.CTkSegmentedButton(self.playbar, values=list(CHANNELS), command=self._on_channel, height=26,
                                              fg_color="#0d0a21", unselected_color="#241c52", font=ctk.CTkFont(size=11))
        self.channel.set(self.s.channel if self.s.channel in CHANNELS else "Релизы")
        self.channel.grid(row=1, column=1, sticky="ew", padx=(0, 14), pady=(0, 14))
        self.play_btn = chunky(self.playbar, "▶  ИГРАТЬ", self.accent, self._play, width=210, height=74,
                               font=ctk.CTkFont(size=20, weight="bold"))
        self.play_btn.grid(row=0, column=2, rowspan=2, padx=(0, 12), pady=10)
        put("playbar", self.playbar, "s")

        # частицы
        rnd = random.Random(7)
        self.particles = [[rnd.random(), rnd.random(), rnd.choice((4, 6, 8)), rnd.uniform(0.25, 0.9), rnd.choice((0, 1, 2))] for _ in range(18)]
        self.part_ids: list[int] = []
        cv.bind("<Configure>", self._layout_home)
        cv.bind("<Button-1>", self._click_dots)
        self._on_nick()
        return cv

    def _card(self, parent, title: str, sub: str, color: str, fn) -> ctk.CTkFrame:
        f = ctk.CTkFrame(parent, fg_color=color, border_width=3, border_color=shade(color, 0.55), corner_radius=3, width=210, height=66,
                         cursor="hand2")
        f.grid_propagate(False)
        t = ctk.CTkLabel(f, text=title, text_color="#ffffff", font=ctk.CTkFont(size=15, weight="bold"), anchor="w")
        t.grid(row=0, column=0, sticky="w", padx=14, pady=(10, 0))
        d = ctk.CTkLabel(f, text=sub, text_color=shade(color, 1.75), font=ctk.CTkFont(size=11), anchor="w")
        d.grid(row=1, column=0, sticky="w", padx=14)
        for w in (f, t, d):
            w.bind("<Button-1>", lambda _e: fn())
            w.bind("<Enter>", lambda _e, f=f, c=color: f.configure(fg_color=shade(c, 1.15)))
            w.bind("<Leave>", lambda _e, f=f, c=color: f.configure(fg_color=c))
        return f

    def _layout_home(self, _e=None) -> None:
        cv = self.cv
        w, h = cv.winfo_width(), cv.winfo_height()
        if w < 50 or h < 50:
            return
        self.sz = (w, h)
        # градиент фона
        cv.delete("bg")
        steps = 60
        for i in range(steps):
            cv.create_rectangle(0, h * i / steps, w, h * (i + 1) / steps + 1, fill=mix(BG_TOP, BG_BOTTOM, i / (steps - 1)),
                                outline="", tags="bg")
        cv.tag_lower("bg")
        # окна
        for i in range(3):
            cv.coords(self.win[f"card{i}"], 24, 24 + i * 78)
        cv.coords(self.win["chip"], w - 24, 24)
        cv.delete("skinchar")
        self._skin_drawn_nick = None
        bar_w = max(480, min(780, w - 80))
        left = (w - bar_w) / 2
        bottom = h - 64
        self.playbar.configure(width=bar_w)
        cv.coords(self.win["playbar"], w / 2, bottom)
        self.bar.configure(width=bar_w)
        cv.coords(self.win["bar"], left, bottom - 100 - 10)
        self.status.configure(width=min(bar_w, 420))
        cv.coords(self.win["status"], left, bottom - 100 - 28)
        self.dots_y = h - 32
        self._draw_dots()
        # сцена для персонажа
        top, bot = 90, bottom - 100 - 78
        self.u = max(4.0, min(12.0, (bot - top - 24) / 32))
        self.char_top = top + (bot - top - 32 * self.u) / 2
        self._rebuild_particles()

    def _rebuild_particles(self) -> None:
        w, h = self.sz
        self.cv.delete("part")
        self.part_ids = []
        for px, py, size, _sp, ci in self.particles:
            col = (self.accent, shade(self.accent, 1.5), "#ffffff")[ci]
            self.part_ids.append(self.cv.create_rectangle(px * w, py * h, px * w + size, py * h + size, fill=col, outline="",
                                                          stipple="gray50", tags="part"))

    def _draw_dots(self) -> None:
        cv = self.cv
        cv.delete("dot")
        w = self.sz[0]
        size, gap = 28, 14
        x0 = (w - (len(ACCENTS) * size + (len(ACCENTS) - 1) * gap)) / 2
        for i, c in enumerate(ACCENTS):
            x = x0 + i * (size + gap)
            sel = c == self.accent
            pad = -4 if sel else 0
            cv.create_rectangle(x + pad, self.dots_y - size / 2 + pad, x + size - pad, self.dots_y + size / 2 - pad, fill=c,
                                outline="#ffffff" if sel else shade(c, 0.5), width=3 if sel else 2, tags=("dot", f"dot{i}"))
            cv.create_rectangle(x + 5, self.dots_y - size / 2 + 5, x + size - 12, self.dots_y - size / 2 + 11, fill=shade(c, 1.45),
                                outline="", tags=("dot", f"dot{i}"))

    def _click_dots(self, e) -> None:
        for item in self.cv.find_overlapping(e.x, e.y, e.x, e.y):
            for t in self.cv.gettags(item):
                if t.startswith("dot") and t[3:].isdigit():
                    self.accent = ACCENTS[int(t[3:])]
                    self.s.accent = self.accent
                    self._apply_accent()
                    return

    def _apply_accent(self) -> None:
        a = self.accent
        if not self.busy and not self.running:
            self._set_play("idle")
        self.bar.configure(progress_color=a)
        self.channel.configure(selected_color=shade(a, 0.8), selected_hover_color=a)
        self.ver_menu.configure(button_color=shade(a, 0.7), button_hover_color=a)
        self.ram.configure(progress_color=a, button_color=a, button_hover_color=shade(a, 1.2))
        self.save_btn.configure(fg_color=a, hover_color=shade(a, 1.18), border_color=shade(a, 0.55))
        if hasattr(self, "sz"):
            self._draw_dots()
            self._rebuild_particles()

    def _draw_grass(self) -> None:
        b = self.block
        b.delete("all")
        for gx in range(6):
            for gy in range(6):
                b.create_rectangle(gx * 9, gy * 9, gx * 9 + 9, gy * 9 + 9, outline="",
                                   fill=("#4fae3a" if gy < 2 else "#8a5a35") if (gx + gy) % 2 else ("#5cc247" if gy < 2 else "#7a4c2a"))

    def _tick(self) -> None:
        self._t += 0.07
        if self.current == "home" and hasattr(self, "sz"):
            w, h = self.sz
            cv = self.cv
            cv.delete("charfx")
            cx = w / 2
            bob = math.sin(self._t) * 5
            # свечение и тень
            for r, st in ((0.9, "gray12"), (0.62, "gray25")):
                rad = self.u * 22 * r
                cv.create_oval(cx - rad, self.char_top + 16 * self.u - rad, cx + rad, self.char_top + 16 * self.u + rad,
                               fill=self.accent, outline="", stipple=st, tags="charfx")
            cv.create_oval(cx - 6 * self.u, self.char_top + 32 * self.u + 4, cx + 6 * self.u, self.char_top + 32 * self.u + 16,
                           fill="#000000", outline="", stipple="gray50", tags="charfx")
            if self.skin_image is not None:
                if self._skin_drawn_nick != self.skin_nick:
                    cv.delete("skinchar")
                    draw_skin_character(cv, cx, self.char_top, self.u, self.skin_image, tag="skinchar")
                    self._skin_drawn_nick = self.skin_nick
                    self._skin_bob = 0.0
                cv.move("skinchar", 0, bob - self._skin_bob)
                self._skin_bob = bob
            cv.tag_raise("charfx", "bg")
            cv.tag_raise("skinchar", "bg")
            for pid, p in zip(self.part_ids, self.particles):
                p[1] -= p[3] * 0.0025
                if p[1] < -0.02:
                    p[1] = 1.0
                x, y = p[0] * w + math.sin(self._t + p[0] * 9) * 6, p[1] * h
                cv.coords(pid, x, y, x + p[2], y + p[2])
        self.after(33, self._tick)

    # ---------- настройки ----------
    def _title(self, parent, text: str, sub: str) -> None:
        ctk.CTkLabel(parent, text=text, text_color=TEXT, font=ctk.CTkFont(size=28, weight="bold")).pack(anchor="w")
        ctk.CTkLabel(parent, text=sub, text_color=MUTED, font=ctk.CTkFont(size=13)).pack(anchor="w", pady=(6, 20))

    def _label(self, parent, text: str) -> None:
        ctk.CTkLabel(parent, text=text, text_color=TEXT).pack(anchor="w", padx=24)

    def _entry(self, parent, var, **kw) -> ctk.CTkEntry:
        return ctk.CTkEntry(parent, textvariable=var, height=38, fg_color=FIELD, border_color=PANEL_BORDER, corner_radius=3, **kw)

    def _settings(self, parent) -> ctk.CTkFrame:
        page = ctk.CTkFrame(parent, fg_color=BG, corner_radius=0)
        inner = ctk.CTkFrame(page, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=40, pady=30)
        self._title(inner, "Настройки", "Сохраняются при запуске игры и при закрытии лаунчера.")
        card = ctk.CTkFrame(inner, fg_color=PANEL, border_width=3, border_color=PANEL_BORDER, corner_radius=3)
        card.pack(fill="x")
        self.ram_max = max(2048, min(32768, (total_ram_mb() - 1024) // 512 * 512))
        self.ram_lbl = ctk.CTkLabel(card, text="", text_color=TEXT)
        self.ram_lbl.pack(anchor="w", padx=24, pady=(22, 0))
        self.ram = ctk.CTkSlider(card, from_=1024, to=self.ram_max, number_of_steps=max(1, (self.ram_max - 1024) // 512),
                                 command=lambda v: self.ram_lbl.configure(text=f"Оперативная память: {int(v) / 1024:.1f} ГБ"))
        self.ram.set(min(max(self.s.ram_mb, 1024), self.ram_max))
        self.ram.pack(fill="x", padx=24, pady=(8, 16))
        self.ram_lbl.configure(text=f"Оперативная память: {int(self.ram.get()) / 1024:.1f} ГБ")
        self.java_var = ctk.StringVar(value=self.s.java_path)
        self._path_row(card, "Java (пусто — подобрать или скачать автоматически)", self.java_var, self._pick_java)
        self.jvm_var = ctk.StringVar(value=self.s.jvm_args)
        self._label(card, "Дополнительные JVM-аргументы")
        self._entry(card, self.jvm_var).pack(fill="x", padx=24, pady=(6, 14))
        self.dir_var = ctk.StringVar(value=self.s.game_dir or str(self.s.game_path))
        self._path_row(card, "Папка игры", self.dir_var, self._pick_dir)
        self.keep_var = ctk.BooleanVar(value=self.s.keep_open)
        ctk.CTkCheckBox(card, text="Не скрывать лаунчер во время игры", variable=self.keep_var, text_color=TEXT,
                        checkmark_color="#102016", corner_radius=2).pack(anchor="w", padx=24, pady=(2, 16))
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=24, pady=(0, 22))
        self.save_btn = chunky(row, "Сохранить", self.accent, self._save, width=140, height=40)
        self.save_btn.pack(side="left")
        chunky(row, "Открыть папку игры", "#3b2f8f", lambda: self._open_path(""), width=190, height=40).pack(side="left", padx=10)
        return page

    def _path_row(self, parent, label: str, var, cmd) -> None:
        self._label(parent, label)
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", padx=24, pady=(6, 14))
        row.grid_columnconfigure(0, weight=1)
        self._entry(row, var).grid(row=0, column=0, sticky="ew")
        chunky(row, "…", "#3b2f8f", cmd, width=46, height=38).grid(row=0, column=1, padx=(8, 0))

    def _console(self, parent) -> ctk.CTkFrame:
        page = ctk.CTkFrame(parent, fg_color=BG, corner_radius=0)
        inner = ctk.CTkFrame(page, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=40, pady=30)
        self._title(inner, "Консоль", "Вывод игры и лог лаунчера.")
        self.log = ctk.CTkTextbox(inner, fg_color="#0a0719", text_color="#d6d0f5", border_width=3, border_color=PANEL_BORDER,
                                  corner_radius=3, font=ctk.CTkFont(family="Consolas", size=12), state="disabled")
        self.log.pack(fill="both", expand=True)
        row = ctk.CTkFrame(inner, fg_color="transparent")
        row.pack(fill="x", pady=(10, 0))
        chunky(row, "Очистить", "#3b2f8f", self._clear_log, width=110, height=36).pack(side="left")
        chunky(row, "Копировать всё", "#3b2f8f", self._copy_log, width=150, height=36).pack(side="left", padx=8)
        return page


    # ---------- установка модлоадеров ----------
    def _mods_page(self, parent) -> ctk.CTkFrame:
        page = ctk.CTkFrame(parent, fg_color=BG, corner_radius=0)
        inner = ctk.CTkFrame(page, fg_color="transparent")
        inner.pack(fill="both", expand=True, padx=40, pady=30)
        self._title(inner, "Моды и загрузчики", "Установи отдельный профиль Minecraft в один клик.")
        card = ctk.CTkFrame(inner, fg_color=PANEL, border_width=3, border_color=PANEL_BORDER, corner_radius=3)
        card.pack(fill="x", pady=(0, 14))
        ctk.CTkLabel(card, text="Версия Minecraft", text_color=TEXT).pack(anchor="w", padx=22, pady=(18, 4))
        self.mod_mc_var = ctk.StringVar(value=self.latest_release or "1.21.1")
        self.mod_mc_entry = ctk.CTkEntry(card, textvariable=self.mod_mc_var, height=38, width=220,
                                         fg_color=FIELD, border_color=PANEL_BORDER, corner_radius=3)
        self.mod_mc_entry.pack(anchor="w", padx=22, pady=(0, 12))
        ctk.CTkLabel(card, text="Загрузчик", text_color=TEXT).pack(anchor="w", padx=22, pady=(0, 4))
        self.mod_loader_var = ctk.StringVar(value="Fabric")
        self.mod_loader_menu = ctk.CTkOptionMenu(card, variable=self.mod_loader_var,
            values=["Fabric", "Forge", "NeoForge", "Quilt", "OptiFine"], height=36, width=220,
            fg_color="#2a2160", button_color="#3b2f8f", button_hover_color="#5242b8")
        self.mod_loader_menu.pack(anchor="w", padx=22, pady=(0, 16))
        self.mod_install_btn = chunky(card, "УСТАНОВИТЬ В ОДИН КЛИК", "#3fb04c",
                                      self._install_loader, width=260, height=44)
        self.mod_install_btn.pack(anchor="w", padx=22, pady=(0, 14))
        self.mod_status = ctk.CTkLabel(card, text="Профили устанавливаются отдельно от чистой версии.",
                                       text_color=MUTED, wraplength=760, justify="left")
        self.mod_status.pack(anchor="w", padx=22, pady=(0, 18))
        info = ctk.CTkFrame(inner, fg_color=PANEL, border_width=2, border_color=PANEL_BORDER, corner_radius=3)
        info.pack(fill="x")
        ctk.CTkLabel(info, text="OptiFine", text_color=TEXT,
                     font=ctk.CTkFont(size=17, weight="bold")).pack(anchor="w", padx=18, pady=(14, 4))
        ctk.CTkLabel(info, text="OptiFine скачивается с официального сайта и помещается в папку mods. "
                     "Для запуска выбери совместимый Forge/NeoForge профиль — поддерживаемый загрузчик зависит от релиза OptiFine.",
                     text_color=MUTED, wraplength=780, justify="left").pack(anchor="w", padx=18, pady=(0, 14))
        return page

    def _install_loader(self) -> None:
        if self.busy or getattr(self, "mod_busy", False):
            return
        mc = self.mod_mc_var.get().strip()
        loader = self.mod_loader_var.get()
        self.mod_busy = True
        self.mod_install_btn.configure(state="disabled", text="УСТАНОВКА…")
        self.mod_status.configure(text=f"Подготавливаю {loader} для Minecraft {mc}…", text_color=MUTED)
        self.bar.set(0)
        from ..modloaders import install_loader
        def worker() -> None:
            try:
                version_id = install_loader(self.s.game_path, mc, loader, self.s.java_path,
                    cancel=self.cancel, progress=lambda done, total: self.q.put(("mod_progress", done, total)))
                self.q.put(("mod_installed", loader, version_id))
            except Exception as exc:  # noqa: BLE001
                self.q.put(("mod_install_error", str(exc)))
        threading.Thread(target=worker, daemon=True).start()

    def _on_mod_progress(self, done: int, total: int) -> None:
        self.bar.set(min(1.0, done / total) if total else 0)

    def _on_mod_installed(self, loader: str, version_id: str) -> None:
        self.mod_busy = False
        self.mod_install_btn.configure(state="normal", text="УСТАНОВИТЬ В ОДИН КЛИК")
        self._refresh_versions()
        if loader == "OptiFine":
            message = f"OptiFine добавлен в mods: {version_id}. Запускай совместимый профиль Forge/NeoForge."
        else:
            message = f"{loader} установлен! Профиль: {version_id}. Выбери его на вкладке «Играть»."
        self.mod_status.configure(text=message, text_color="#75d88b")
        self._status(message)

    def _on_mod_install_error(self, message: str) -> None:
        self.mod_busy = False
        self.mod_install_btn.configure(state="normal", text="УСТАНОВИТЬ В ОДИН КЛИК")
        self.mod_status.configure(text=f"Не удалось установить: {message}", text_color=DANGER)
        self._status("Ошибка установки модлоадера")
        messagebox.showerror("Установка модлоадера", message)

    # ---------- версии и профиль ----------
    def _load_manifest(self) -> None:
        try:
            self.q.put(("manifest", fetch_manifest()))
        except Exception as e:  # noqa: BLE001
            self.q.put(("log", f"Не удалось получить список версий: {e}"))
            self.q.put(("status", "Нет связи с Mojang — доступны только установленные версии"))

    def _on_manifest(self, data: dict) -> None:
        self.remote = data["versions"]
        self.latest_release = data.get("latest", {}).get("release", "")
        if hasattr(self, "mod_mc_var") and not self.mod_mc_var.get().strip():
            self.mod_mc_var.set(self.latest_release)
        self._refresh_versions()

    def _refresh_versions(self) -> None:
        kinds = CHANNELS[self.channel.get()]
        remote_ids = {v["id"] for v in self.remote}
        local = [v for v in local_versions(Paths(self.s.game_path)) if v not in remote_ids]
        ids = local + [v["id"] for v in self.remote if v["type"] in kinds] or ["—"]
        self.ver_menu.configure(values=ids)
        if self.ver_var.get() not in ids:
            self.ver_var.set(self.latest_release if self.latest_release in ids else ids[0])

    def _on_channel(self, _value: str) -> None:
        self._refresh_versions()

    def _on_nick(self) -> None:
        n = self.nick_var.get().strip()
        self.pal = avatar_palette(n)
        a = self.avatar
        a.delete("all")
        a.create_text(23, 23, text="?", fill=MUTED, font=("Arial", 22, "bold"))
        self.skin_image = None
        self.skin_nick = ""
        self._skin_drawn_nick = None
        if hasattr(self, "skin_status"):
            self._schedule_skin_lookup(n)
        if self.ely_session:
            profile = self.ely_session["profile"]
            self.uuid_lbl.configure(text=f"Ely.by • UUID {profile['id'][:12]}…", text_color="#75d88b")
        elif not n:
            self.uuid_lbl.configure(text="введи ник, чтобы играть", text_color=MUTED)
        elif valid_nickname(n):
            self.uuid_lbl.configure(text=f"Офлайн • UUID {offline_uuid(n)[:13]}…", text_color=MUTED)
        else:
            self.uuid_lbl.configure(text="3–16 символов: A–Z, 0–9, _", text_color=DANGER)
        if hasattr(self, "ely_btn"):
            self.ely_btn.configure(text="Выйти из Ely.by" if self.ely_session else "Войти через Ely.by")
        if hasattr(self, "nick_entry"):
            self.nick_entry.configure(state="disabled" if self.ely_session else "normal")

    def _schedule_skin_lookup(self, nickname: str) -> None:
        self._skin_request_id += 1
        request_id = self._skin_request_id
        self.skin_image = None
        self.skin_nick = ""
        self._skin_drawn_nick = None
        self.cv.delete("skinchar")
        self.skin_status.configure(text="Ищу скин в Ely.by…", text_color=MUTED)
        if self._skin_after is not None:
            self.after_cancel(self._skin_after)
            self._skin_after = None
        if not valid_nickname(nickname):
            self.skin_status.configure(text="Введи ник для поиска скина", text_color=MUTED)
            return
        self._skin_after = self.after(450, lambda: self._start_skin_lookup(nickname, request_id))

    def _start_skin_lookup(self, nickname: str, request_id: int) -> None:
        self._skin_after = None
        def worker() -> None:
            try:
                data = ely.fetch_skin(nickname)
                self.q.put(("skin_loaded", nickname, request_id, data))
            except Exception as exc:
                self.q.put(("skin_error", nickname, request_id, str(exc)))
        threading.Thread(target=worker, daemon=True).start()

    def _on_skin_loaded(self, nickname: str, request_id: int, data: bytes) -> None:
        if request_id != self._skin_request_id or nickname.lower() != self.nick_var.get().strip().lower():
            return
        try:
            image = Image.open(io.BytesIO(data)).convert("RGBA")
            if image.size not in ((64, 32), (64, 64), (128, 128)):
                raise ValueError(f"Неизвестный размер текстуры: {image.size}")
        except Exception as exc:
            self._on_skin_error(nickname, request_id, f"Не удалось прочитать текстуру: {exc}")
            return
        self.skin_image = image
        self.skin_nick = nickname
        self._skin_drawn_nick = None
        self.skin_status.configure(text=f"Скин Ely.by найден: {nickname}", text_color="#75d88b")
        tex_scale = image.size[0] // 64
        head = image.crop((8 * tex_scale, 8 * tex_scale, 16 * tex_scale, 16 * tex_scale))
        if image.size[1] >= 64 * tex_scale:
            overlay = image.crop((40 * tex_scale, 8 * tex_scale, 48 * tex_scale, 16 * tex_scale))
            head.alpha_composite(overlay)
        head = head.resize((40, 40), Image.Resampling.NEAREST)
        self.avatar_img = ImageTk.PhotoImage(head)
        self.avatar.delete("all")
        self.avatar.create_image(23, 23, image=self.avatar_img, anchor="center")

    def _on_skin_error(self, nickname: str, request_id: int, message: str) -> None:
        if request_id != self._skin_request_id or nickname.lower() != self.nick_var.get().strip().lower():
            return
        self.skin_image = None
        self.skin_nick = ""
        self._skin_drawn_nick = None
        self.cv.delete("skinchar")
        self.skin_status.configure(text="Скин не найден в Ely.by", text_color=MUTED)
        self.avatar.delete("all")
        self.avatar.create_text(23, 23, text="?", fill=MUTED, font=("Arial", 22, "bold"))
        self._status(message)

    def _ely_account_action(self) -> None:
        if self.ely_session:
            if not messagebox.askyesno("Ely.by", "Выйти из аккаунта Ely.by?"):
                return
            old = self.ely_session
            self.ely_session = None
            self.s.nickname = ""
            self.nick_var.set("")
            self._on_nick()
            threading.Thread(target=ely.clear_session, args=(old,), daemon=True).start()
            self._status("Выход из Ely.by выполнен")
            return
        self._ely_login_dialog()

    def _ely_login_dialog(self) -> None:
        win = ctk.CTkToplevel(self)
        self.ely_login_window = win
        win.title("Вход в Ely.by")
        win.geometry("430x390")
        win.resizable(False, False)
        win.transient(self)
        win.grab_set()
        box = ctk.CTkFrame(win, fg_color=PANEL, border_width=2, border_color=PANEL_BORDER, corner_radius=4)
        box.pack(fill="both", expand=True, padx=18, pady=18)
        ctk.CTkLabel(box, text="Вход через Ely.by", text_color=TEXT,
                     font=ctk.CTkFont(size=22, weight="bold")).pack(anchor="w", padx=18, pady=(18, 8))
        ctk.CTkLabel(box, text="Используй логин или e-mail своего аккаунта.",
                     text_color=MUTED, wraplength=350).pack(anchor="w", padx=18, pady=(0, 12))
        ctk.CTkLabel(box, text="Логин / e-mail", text_color=TEXT).pack(anchor="w", padx=18)
        user = ctk.CTkEntry(box, height=36, fg_color=FIELD, border_color=PANEL_BORDER)
        user.pack(fill="x", padx=18, pady=(4, 10))
        ctk.CTkLabel(box, text="Пароль", text_color=TEXT).pack(anchor="w", padx=18)
        password = ctk.CTkEntry(box, height=36, show="*", fg_color=FIELD, border_color=PANEL_BORDER)
        password.pack(fill="x", padx=18, pady=(4, 10))
        ctk.CTkLabel(box, text="Код 2FA (если включена защита)", text_color=TEXT).pack(anchor="w", padx=18)
        totp = ctk.CTkEntry(box, height=36, fg_color=FIELD, border_color=PANEL_BORDER)
        totp.pack(fill="x", padx=18, pady=(4, 10))
        self.ely_login_status = ctk.CTkLabel(box, text="Пароль не сохраняется в лаунчере.",
                                             text_color=MUTED, wraplength=350)
        self.ely_login_status.pack(anchor="w", padx=18, pady=(0, 8))

        def submit() -> None:
            login, secret, code = user.get().strip(), password.get(), totp.get().strip()
            if not login or not secret:
                self.ely_login_status.configure(text="Заполни логин и пароль.", text_color=DANGER)
                return
            self.ely_login_btn.configure(state="disabled")
            self.ely_login_status.configure(text="Связываемся с Ely.by…", text_color=MUTED)
            def worker() -> None:
                try:
                    session = ely.authenticate(login, secret, code)
                    self.q.put(("ely_login_success", session))
                except Exception as exc:
                    self.q.put(("ely_login_error", str(exc)))
            threading.Thread(target=worker, daemon=True).start()

        self.ely_login_btn = chunky(box, "ВОЙТИ", self.accent, submit, width=160, height=40)
        self.ely_login_btn.pack(anchor="w", padx=18, pady=(2, 16))
        win.bind("<Return>", lambda _event: submit())
        user.focus_set()

    def _on_ely_login_success(self, session: dict) -> None:
        if hasattr(self, "ely_login_window") and self.ely_login_window.winfo_exists():
            self.ely_login_window.destroy()
        self.ely_session = session
        self.s.nickname = session["profile"]["name"]
        self.nick_var.set(self.s.nickname)
        saved = ely.save_session(session)
        self._on_nick()
        self._status("Вход в Ely.by выполнен" if saved else "Вход выполнен; хранилище паролей ОС недоступно, сессия действует до закрытия")
        if not saved:
            messagebox.showinfo("Ely.by", "Вход выполнен. Сессия останется только в памяти до закрытия лаунчера, так как защищённое хранилище ОС недоступно.")

    def _on_ely_login_error(self, message: str) -> None:
        if hasattr(self, "ely_login_window") and self.ely_login_window.winfo_exists():
            self.ely_login_status.configure(text=message, text_color=DANGER)
            self.ely_login_btn.configure(state="normal")

    def _on_ely_session_refreshed(self, session: dict) -> None:
        self.ely_session = session
        self.s.nickname = session["profile"]["name"]
        ely.save_session(session)
        self._on_nick()

    # ---------- настройки: сохранение и папки ----------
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
        self.s.accent = self.accent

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

    def _open_path(self, sub: str) -> None:
        base = Path(self.dir_var.get().strip() or self.s.game_path)
        d = base / sub if sub else base
        d.mkdir(parents=True, exist_ok=True)
        if sys.platform == "win32":
            os.startfile(d)  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", str(d)])

    # ---------- запуск ----------
    def _set_play(self, state: str) -> None:
        a = self.accent
        if state == "idle":
            self.play_btn.configure(text="▶  ИГРАТЬ", state="normal", fg_color=a, hover_color=shade(a, 1.18), border_color=shade(a, 0.55))
        elif state == "busy":
            self.play_btn.configure(text="ОТМЕНА", state="normal", fg_color="#4a3f7a", hover_color="#5d4f96", border_color="#2e2650")
        else:
            self.play_btn.configure(text="ИГРА ЗАПУЩЕНА", state="disabled", fg_color="#4a3f7a", border_color="#2e2650")

    def _play(self) -> None:
        if self.proc is not None:
            return
        if self.busy:  # во время подготовки кнопка работает как «Отмена»
            self.cancel.set()
            self._status("Отмена…")
            return
        self._collect()
        if self.ely_session:
            self.s.nickname = self.ely_session["profile"]["name"]
        elif not valid_nickname(self.s.nickname):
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
        self._set_play("busy")
        index = {v["id"]: v for v in self.remote}
        auth = dict(self.ely_session) if self.ely_session else None
        threading.Thread(target=self._worker, args=(self.s.version, index, auth), daemon=True).start()

    def _worker(self, vid: str, index: dict, auth: dict | None = None) -> None:
        try:
            if auth:
                auth = ely.refresh_session(auth)
                ely.save_session(auth)
                self.q.put(("ely_session_refreshed", auth))
            plan = launch.prepare(self.s, vid, index, stage=lambda t: self.q.put(("status", t)),
                                  progress=self._progress_cb, cancel=self.cancel, auth=auth)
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
        self.status.configure(text="  " + text)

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
        self.running = True
        self.bar.set(1)
        self._status("Игра запущена — удачи!")
        self._set_play("running")
        if not self.s.keep_open:
            self.withdraw()

    def _on_exit(self, code: int) -> None:
        self.proc = None
        self.running = False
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
        self._set_play("idle")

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
