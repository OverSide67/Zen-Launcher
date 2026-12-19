"""Цвета, акценты и процедурный аватар (без зависимостей от tkinter, чтобы тестировать)."""
from __future__ import annotations

import hashlib

BG = "#120e2b"
BG_TOP, BG_BOTTOM = "#150f35", "#3a1f86"
PANEL = "#1b1540"
PANEL_BORDER = "#3a2d7a"
FIELD = "#100c26"
TEXT = "#f1edff"
MUTED = "#a79fd0"
DANGER = "#ff6b6b"

ACCENTS = ["#9b6cff", "#4fcf5f", "#ff9a3c", "#33c3f0", "#ff6fb5", "#a6e22e", "#ff5a5a"]
TAB_COLORS = {"home": "#3fb04c", "settings": "#7a52e0", "console": "#2b8fd6"}


def _rgb(h: str) -> tuple[int, int, int]:
    return int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16)


def shade(color: str, f: float) -> str:
    """f < 1 затемняет, f > 1 осветляет (1.5 — на половину пути к белому)."""
    r, g, b = _rgb(color)
    if f <= 1:
        r, g, b = int(r * f), int(g * f), int(b * f)
    else:
        k = f - 1
        r, g, b = (min(255, int(c + (255 - c) * k)) for c in (r, g, b))
    return f"#{r:02x}{g:02x}{b:02x}"


def mix(a: str, b: str, t: float) -> str:
    (r1, g1, b1), (r2, g2, b2) = _rgb(a), _rgb(b)
    return f"#{int(r1 + (r2 - r1) * t):02x}{int(g1 + (g2 - g1) * t):02x}{int(b1 + (b2 - b1) * t):02x}"


_SKINS = ["#f1c27d", "#e0ac69", "#c68642", "#8d5524", "#ffdbac"]
_SHIRTS = ["#7b4cff", "#2fbf71", "#ff9f1c", "#2ec4f1", "#ff5d8f", "#e63946", "#f4d35e"]
_PANTS = ["#2b2d42", "#1d3557", "#3a2e5f", "#264653", "#4a4e69"]
_HAIR = ["#3b2a1a", "#1b1b1b", "#8a5a2b", "#d9a441", "#7a3b2e"]


def avatar_palette(nick: str) -> dict:
    """Один и тот же ник всегда даёт одного и того же персонажа."""
    h = int(hashlib.md5((nick or "steve").lower().encode()).hexdigest(), 16)
    pick = lambda arr, shift: arr[(h >> shift) % len(arr)]  # noqa: E731
    return {"skin": pick(_SKINS, 0), "shirt": pick(_SHIRTS, 8), "pants": pick(_PANTS, 16), "hair": pick(_HAIR, 24)}


def draw_character(cv, cx: float, top: float, u: float, pal: dict, tag: str = "char") -> None:
    """Блочный персонаж 8x32 «юнитов» (голова 8, торс 12, ноги 12), рисуется прямоугольниками."""
    def box(x0, y0, x1, y1, fill):
        cv.create_rectangle(cx + x0 * u, top + y0 * u, cx + x1 * u, top + y1 * u, fill=fill,
                            outline=shade(fill, 0.55), width=1, tags=tag)

    sleeve = shade(pal["shirt"], 1.12)
    box(-4, 8, 4, 20, pal["shirt"])                      # торс
    box(-8, 8, -4, 20, sleeve)                           # левая рука
    box(4, 8, 8, 20, sleeve)                             # правая рука
    box(-8, 17, -4, 20, pal["skin"])                     # кисти
    box(4, 17, 8, 20, pal["skin"])
    box(-4, 20, 0, 32, pal["pants"])                     # ноги
    box(0, 20, 4, 32, shade(pal["pants"], 1.1))
    box(-4, 30, 0, 32, "#25232f")                        # ботинки
    box(0, 30, 4, 32, "#25232f")
    box(-4, 0, 4, 8, pal["skin"])                        # голова
    box(-4, 0, 4, 3, pal["hair"])                        # волосы
    box(-4, 3, -3, 5, pal["hair"])
    box(3, 3, 4, 5, pal["hair"])
    for x0 in (-3, 1):                                   # глаза
        box(x0, 4, x0 + 2, 5, "#ffffff")
    box(-2, 4, -1, 5, "#3b2f8f")
    box(1, 4, 2, 5, "#3b2f8f")
    box(-1, 6, 1, 7, shade(pal["skin"], 0.7))            # рот
