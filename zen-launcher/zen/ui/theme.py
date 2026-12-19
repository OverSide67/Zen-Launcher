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
TAB_COLORS = {"home": "#3fb04c", "mods": "#a65ce8", "settings": "#7a52e0", "console": "#2b8fd6"}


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



def draw_skin_character(cv, cx: float, top: float, u: float, skin, tag: str = "char") -> None:
    """Render the downloaded 64x64 Minecraft skin as a small textured 3D/isometric avatar."""
    width, height = skin.size
    if width not in (64, 128) or height not in (32, 64, 128):
        raise ValueError("Unsupported Minecraft skin texture size")
    scale = width // 64
    if height == 32:
        # Legacy 64x32 skins are accepted; their missing second layers stay transparent.
        pass

    def color_at(x: int, y: int, overlay=None) -> str:
        px = skin.getpixel((x * scale, y * scale))
        if len(px) == 3:
            px = (*px, 255)
        if overlay:
            ox, oy = overlay
            if (ox + x < 64 and oy + y < height // scale):
                top_px = skin.getpixel(((ox + x) * scale, (oy + y) * scale))
                if len(top_px) == 3:
                    top_px = (*top_px, 255)
                a = top_px[3] / 255.0
                px = tuple(int(top_px[i] * a + px[i] * (1 - a)) for i in range(3)) + (255,)
        if px[3] == 0:
            return ""
        return f"#{px[0]:02x}{px[1]:02x}{px[2]:02x}"

    def face(x0: float, y0: float, fw: int, fh: int, tex_x: int, tex_y: int,
             overlay=None, side_tex=None, top_tex=None) -> None:
        d = max(1, int(round(2 * u)))
        # Right side face, then top face, then the front face.
        if side_tex:
            sx, sy = side_tex
            for yy in range(fh):
                for xx in range(d and 2):
                    col = color_at(sx + xx, sy + yy, overlay)
                    if col:
                        x1, y1 = x0 + fw * u + xx * u, y0 + yy * u
                        cv.create_polygon(x1, y1, x1 + d, y1 - d / 2,
                                          x1 + d, y1 + u - d / 2, x1, y1 + u,
                                          fill=shade(col, 0.72), outline="", tags=tag)
        if top_tex:
            tx, ty = top_tex
            for yy in range(2):
                for xx in range(fw):
                    col = color_at(tx + xx, ty + yy, overlay)
                    if col:
                        x1, y1 = x0 + xx * u, y0
                        cv.create_polygon(x1, y1, x1 + u, y1,
                                          x1 + u + d, y1 - d / 2, x1 + d, y1 - d / 2,
                                          fill=shade(col, 1.12), outline="", tags=tag)
        for yy in range(fh):
            for xx in range(fw):
                col = color_at(tex_x + xx, tex_y + yy, overlay)
                if col:
                    cv.create_rectangle(x0 + xx * u, y0 + yy * u,
                                        x0 + (xx + 1) * u + 0.4, y0 + (yy + 1) * u + 0.4,
                                        fill=col, outline="", tags=tag)

    # Legs and arms are drawn behind the torso; head is drawn last.
    face(cx - 4 * u, top + 20 * u, 4, 12, 4, 20, (4, 36) if height >= 64 * scale else None,
         (0, 20), (4, 16))
    face(cx, top + 20 * u, 4, 12, 20, 52 if height >= 64 * scale else 20,
         (4, 52) if height >= 64 * scale else None, (16, 52) if height >= 64 * scale else (0, 20),
         (20, 48) if height >= 64 * scale else (4, 16))
    face(cx - 8 * u, top + 8 * u, 4, 12, 44, 20, (44, 36) if height >= 64 * scale else None,
         (40, 20), (44, 16))
    face(cx + 4 * u, top + 8 * u, 4, 12, 36, 52 if height >= 64 * scale else 20,
         (52, 52) if height >= 64 * scale else None, (32, 52) if height >= 64 * scale else (40, 20),
         (36, 48) if height >= 64 * scale else (44, 16))
    face(cx - 4 * u, top + 8 * u, 8, 12, 20, 20, (20, 36) if height >= 64 * scale else None,
         (28, 20), (20, 16))
    face(cx - 4 * u, top, 8, 8, 8, 8, (40, 8) if height >= 64 * scale else None,
         (0, 8), (8, 0))
