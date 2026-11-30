# -*- coding: utf-8 -*-
"""tutor_store.py - TutorStore y mejoras v1.3 para Torbox360 Mobile (Android).

v1.3: gestor de descargas multi-hilo integrado (ver download_manager.py).

Este modulo hace cuatro cosas, todas enganchadas en tiempo de ejecucion para
no tocar main.py ni reescribir torbox360_mobile.py:

  1. Escala UI hasta 200 % y Ajustes con scroll tactil (arrastrar + botones).
  2. Tarjeta "TutorStore" (icono tienda.png teñido segun el tema) y su vista
     estilo Xbox Store / TUTORMER con 5 tarjetas interactivas.
  3. open_url() nativo de Android con pyjnius (Intent.ACTION_VIEW).
  4. Lanzamiento de emuladores instalados (Dolphin, NetherSX2, PPSSPP).

touch_overlay.install() llama a install(); aplicar_parche.py agrega esa llamada.
Tambien se puede probar en PC:  python tutor_store.py
"""
from __future__ import annotations

import math
import os
import re
import subprocess
import sys
import time
import traceback
from pathlib import Path

import pygame

try:                                  # v1.3: gestor de descargas multi-hilo
    import download_manager as dm
except Exception:                     # la tienda sigue funcionando sin el
    dm = None

VERSION = "1.3"
KIND = "tutor_store"
CARD_TITLE = "TutorStore"
CARD_SUBTITLE = "Juegos y Emuladores"
UI_SCALES_V12 = [0.8, 0.9, 1.0, 1.25, 1.5, 1.75, 2.0]
BANNER_TEXT = ("Buscate vos tmb los juegos porfavor yo no puedo hacer todo JAJAJ "
               "bromita pero buscate en serio los juegos")

ANDROID = (
    hasattr(sys, "getandroidapilevel")
    or "ANDROID_ARGUMENT" in os.environ
    or "ANDROID_ROOT" in os.environ
)

# Las 5 tarjetas de la tienda.
ENTRIES = [
    {"key": "wasm", "title": "WASM Arcade", "subtitle": "511 Juegos Gratis",
     "tag": "DISPONIBLE AHORA",
     "desc": "511 juegos gratis para jugar directo en el navegador, sin instalar nada.",
     "url": "https://wasmarcade.com/", "packages": [],
     "colors": ((142, 68, 255), (26, 12, 64))},
    {"key": "itch", "title": "itch.io", "subtitle": "Juegos Indie & Retro",
     "tag": "INDIE & RETRO",
     "desc": "Miles de juegos indie y retro hechos por creadores independientes. Muchos son gratis.",
     "url": "https://itch.io/", "packages": [],
     "colors": ((255, 92, 92), (70, 16, 34))},
    {"key": "dolphin", "title": "Dolphin Emulator", "subtitle": "GC / Wii",
     "tag": "GAMECUBE / WII",
     "desc": "Emulador de GameCube y Wii. Abre la app si ya la tenes o la descarga oficial.",
     "url": "https://dolphin-emu.org/download/",
     "packages": ["org.dolphinemu.dolphinemu"],
     "colors": ((36, 150, 255), (8, 30, 80))},
    {"key": "ps2", "title": "NetherSX2", "subtitle": "PlayStation 2",
     "tag": "PLAYSTATION 2",
     "desc": "PlayStation 2 en tu celular. Abre la app instalada o la pagina de descarga del parche.",
     "url": "https://github.com/Trixarian/NetherSX2-patch/releases",
     "packages": ["xyz.aethersx2.android"],
     "colors": ((52, 84, 214), (8, 10, 44))},
    {"key": "psp", "title": "PPSSPP Gold", "subtitle": "PSP",
     "tag": "PSP",
     "desc": "Emulador de PSP rapido y estable. Abre PPSSPP Gold o la version gratuita si la tenes.",
     "url": "https://www.ppsspp.org/download/",
     "packages": ["org.ppsspp.ppssppgold", "org.ppsspp.ppsspp"],
     "colors": ((104, 104, 128), (16, 16, 30))},
    # v1.3: pega un enlace directo copiado (.apk .zip .7z .iso .chd ...) y lo descarga.
    # Cualquier tarjeta puede llevar "download": "https://.../archivo.apk" para que
    # ABRIR descargue ese archivo cuando la app todavia no esta instalada.
    {"key": "dl", "title": "Descargar enlace", "subtitle": "Gestor multi-hilo",
     "tag": "DESCARGAS", "action": "clipboard",
     "desc": ("Copia un enlace directo (.apk, .zip, .7z, .iso...) y toca aca: "
              "descarga con 6 hilos, pausa y reanudacion."),
     "url": "", "packages": [],
     "colors": ((38, 190, 120), (6, 44, 36))},
]

# -- acceso a los colores / funciones del launcher (o valores por defecto) -----
_G: dict = {}
_OV = None
_SKIP_FADE = False
_DEFAULTS = {
    "BG": (15, 21, 26), "GREEN": (68, 214, 44), "WHITE": (241, 245, 248),
    "MUTED": (160, 173, 181), "SURFACE": (11, 17, 21), "SURFACE_ALT": (24, 33, 40),
    "ON_ACCENT": (10, 16, 12), "AMBER": (255, 176, 32),
    "ICON_COLOR": (238, 247, 241), "SHADE_ALPHA": 175,
}


def _c(name):
    return _G.get(name, _DEFAULTS.get(name))


def _mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def _clamp(v, lo, hi):
    return max(lo, min(hi, v))


def _font(size, bold=True):
    size = max(8, int(size))
    getter = _G.get("get_font")
    if getter is not None:
        try:
            return getter(size, bold)
        except Exception:
            pass
    key = (size, bold)
    font = _FONTS.get(key)
    if font is None:
        try:
            font = pygame.font.SysFont("arial", size, bold)
        except Exception:
            font = pygame.font.Font(None, size)
        _FONTS[key] = font
    return font


_FONTS: dict = {}
_TXT: dict = {}


def _text(font, s, color):
    key = (id(font), s, tuple(color))
    surf = _TXT.get(key)
    if surf is None:
        if len(_TXT) > 600:
            _TXT.clear()
        surf = font.render(s, True, color)
        _TXT[key] = surf
    return surf


def _wrap(font, s, max_w):
    lines, cur = [], ""
    for word in s.split():
        trial = (cur + " " + word).strip()
        if font.size(trial)[0] <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


# ==============================================================================
# ABRIR URLS Y APPS EN ANDROID (pyjnius)
# ==============================================================================
def _activity():
    from jnius import autoclass
    for name in ("org.kivy.android.PythonActivity", "org.renpy.android.PythonActivity"):
        try:
            activity = autoclass(name).mActivity
            if activity is not None:
                return activity
        except Exception:
            continue
    raise RuntimeError("PythonActivity no disponible")


def open_url(url):
    """Abre una URL en el navegador del telefono (Intent.ACTION_VIEW)."""
    if ANDROID:
        try:
            from jnius import autoclass
            intent_class = autoclass("android.content.Intent")
            uri = autoclass("android.net.Uri").parse(url)
            intent = intent_class(intent_class.ACTION_VIEW, uri)
            intent.addFlags(intent_class.FLAG_ACTIVITY_NEW_TASK)
            _activity().startActivity(intent)
            return None
        except Exception:
            traceback.print_exc()
        for command in (["termux-open-url", url],
                        ["am", "start", "-a", "android.intent.action.VIEW", "-d", url]):
            try:
                done = subprocess.run(command, stdout=subprocess.DEVNULL,
                                      stderr=subprocess.DEVNULL, timeout=8)
                if done.returncode == 0:
                    return None
            except Exception:
                pass
        raise RuntimeError("No se pudo abrir la URL: " + url)
    import webbrowser
    if webbrowser.open(url, new=1):
        return None
    raise RuntimeError("No se pudo abrir la URL: " + url)


def is_installed(package):
    if not ANDROID:
        return False
    try:
        pm = _activity().getPackageManager()
        return pm.getLaunchIntentForPackage(package) is not None
    except Exception:
        return False


def launch_package(package):
    """Lanza una app instalada. True si Android acepto abrirla."""
    if not ANDROID:
        return False
    try:
        from jnius import autoclass
        intent_class = autoclass("android.content.Intent")
        activity = _activity()
        intent = activity.getPackageManager().getLaunchIntentForPackage(package)
        if intent is None:      # por si Android 11+ oculta el paquete al consultar
            intent = intent_class(intent_class.ACTION_MAIN)
            intent.addCategory(intent_class.CATEGORY_LAUNCHER)
            intent.setPackage(package)
        intent.addFlags(intent_class.FLAG_ACTIVITY_NEW_TASK)
        activity.startActivity(intent)
        return True
    except Exception:
        return False


def launch_entry(entry):
    """Abre la app (si esta instalada) o la web de la tarjeta. Devuelve un aviso."""
    for package in entry["packages"]:
        if launch_package(package):
            return "Abriendo " + entry["title"] + "..."
    open_url(entry["url"])
    if entry["packages"]:
        return "No esta instalado: abriendo la descarga"
    return "Abriendo en el navegador..."


# ==============================================================================
# ICONO "tienda" (PNG teñido segun el tema, o dibujado si falta el PNG)
# ==============================================================================
def _icon_tienda(size):
    color = _c("ICON_COLOR")
    surf = pygame.Surface((size, size), pygame.SRCALPHA)
    lw = max(2, int(size * 0.075))
    hx0, hx1 = int(size * 0.30), int(size * 0.70)
    hy0, hy1 = int(size * 0.06), int(size * 0.30)
    bev = int(size * 0.06)
    pygame.draw.lines(surf, color, False, [
        (hx0, hy1), (hx0, hy0 + bev), (hx0 + bev, hy0),
        (hx1 - bev, hy0), (hx1, hy0 + bev), (hx1, hy1)], lw)
    body = pygame.Rect(int(size * 0.07), int(size * 0.28), int(size * 0.86), int(size * 0.66))
    pygame.draw.rect(surf, color, body, lw, border_radius=int(size * 0.06))
    font = pygame.font.Font(None, int(size * 0.66))
    font.set_bold(True)
    font.set_italic(True)
    letter = font.render("T", True, color)
    surf.blit(letter, letter.get_rect(center=body.center))
    return surf


def _tinted_png(size):
    color = _c("ICON_COLOR")
    folders = []
    for key, sub in (("ICONS_DIR", None), ("RESOURCE_DIR", "Icons")):
        base = _G.get(key)
        if base is not None:
            folders.append(Path(base) / sub if sub else Path(base))
    here = Path(__file__).resolve().parent
    folders += [here / "Icons", here]
    for folder in folders:
        path = folder / "tienda.png"
        if not path.is_file():
            continue
        try:
            image = pygame.image.load(str(path)).convert_alpha()
            w, h = image.get_size()
            factor = min(size / w, size / h)
            image = pygame.transform.smoothscale(
                image, (max(1, int(w * factor)), max(1, int(h * factor))))
            image.fill((0, 0, 0, 255), special_flags=pygame.BLEND_RGB_MULT)
            image.fill((color[0], color[1], color[2], 0), special_flags=pygame.BLEND_RGB_ADD)
            return image
        except Exception:
            continue
    return None


def _tienda_icon(size):
    if size < 8:
        return None
    getter = _G.get("get_icon")
    if getter is not None:
        try:
            icon = getter("tienda", size)
            if icon is not None:
                return icon
        except Exception:
            pass
    return _tinted_png(size) or _icon_tienda(size)


# ==============================================================================
# DIBUJO PROCEDURAL (degradados, arte de las tarjetas, cabecera TUTORMER)
# ==============================================================================
def _smooth(surface, size):
    try:
        return pygame.transform.smoothscale(surface, size)
    except (ValueError, pygame.error):
        return pygame.transform.scale(surface, size)


def _gradient(w, h, top, bottom, alpha_top=255, alpha_bottom=255):
    small = pygame.Surface((2, 2), pygame.SRCALPHA)
    for x in (0, 1):
        small.set_at((x, 0), (top[0], top[1], top[2], alpha_top))
        small.set_at((x, 1), (bottom[0], bottom[1], bottom[2], alpha_bottom))
    return _smooth(small, (max(2, int(w)), max(2, int(h))))


def _rounded(surface, radius):
    mask = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
    pygame.draw.rect(mask, (255, 255, 255, 255), mask.get_rect(), border_radius=radius)
    surface.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
    return surface


def _ghost(surf, text, size, color, alpha, anchor="topright", pad=12):
    label = _font(size).render(text, True, color)
    label.set_alpha(alpha)
    rect = label.get_rect()
    if anchor == "topright":
        rect.topright = (surf.get_width() - pad, pad)
    else:
        rect.center = surf.get_rect().center
    surf.blit(label, rect)


def _art_wasm(w, h, c1, c2):
    surf = _gradient(w, h, c1, c2)
    sprite = ["00100000100", "00010001000", "00111111100", "01101110110",
              "11111111111", "10111111101", "10100000101", "00011011000"]
    p = max(2, h // 34)
    spots = [(0.10, 0.12), (0.58, 0.07), (0.30, 0.42), (0.76, 0.36), (0.07, 0.64), (0.50, 0.68)]
    for k, (fx, fy) in enumerate(spots):
        color = _mix(c1, (255, 255, 255), 0.16 + 0.07 * (k % 3))
        ox, oy = int(fx * w), int(fy * h)
        for r, row in enumerate(sprite):
            for col, ch in enumerate(row):
                if ch == "1":
                    surf.fill(color, (ox + col * p, oy + r * p, p, p))
    _ghost(surf, "511", int(h * 0.46), _mix(c1, (255, 255, 255), 0.55), 70)
    return surf


def _art_itch(w, h, c1, c2):
    surf = _gradient(w, h, c1, c2)
    heart = ["0110110", "1111111", "1111111", "0111110", "0011100", "0001000"]
    p = max(3, h // 16)
    ox, oy = int(w * 0.56), int(h * 0.10)
    color = _mix(c1, (255, 255, 255), 0.42)
    for r, row in enumerate(heart):
        for col, ch in enumerate(row):
            if ch == "1":
                surf.fill(color, (ox + col * p, oy + r * p, p, p))
    small = max(2, p // 2)
    for k in range(9):
        x = int((0.06 + 0.1 * k) * w) % max(1, w - small)
        y = int((0.55 + 0.09 * ((k * 5) % 5)) * h)
        surf.fill(_mix(c1, (255, 255, 255), 0.22), (x, y, small, small))
    return surf


def _art_dolphin(w, h, c1, c2):
    surf = _gradient(w, h, c1, c2)
    pygame.draw.circle(surf, _mix(c1, (255, 255, 255), 0.6),
                       (int(w * 0.76), int(h * 0.26)), max(6, int(h * 0.15)))
    step = max(4, w // 60)
    for layer in range(4):
        base = h * (0.52 + layer * 0.12)
        amp = h * 0.035
        period = max(8.0, w / (3.0 + layer))
        pts = [(x, base + amp * math.sin(x / period * 2 * math.pi + layer))
               for x in range(0, w + step, step)]
        pts += [(w, h), (0, h)]
        pygame.draw.polygon(surf, _mix(c1, c2, 0.25 + 0.2 * layer), pts)
    _ghost(surf, "Wii", int(h * 0.30), (255, 255, 255), 60, pad=int(h * 0.05))
    return surf


def _art_ps2(w, h, c1, c2):
    surf = _gradient(w, h, c1, c2)
    r = max(6, int(h * 0.075))
    lw = max(2, r // 3)

    def shape(kind, cx, cy, color):
        if kind == "circle":
            pygame.draw.circle(surf, color, (cx, cy), r, lw)
        elif kind == "cross":
            pygame.draw.line(surf, color, (cx - r, cy - r), (cx + r, cy + r), lw)
            pygame.draw.line(surf, color, (cx - r, cy + r), (cx + r, cy - r), lw)
        elif kind == "square":
            pygame.draw.rect(surf, color, (cx - r, cy - r, 2 * r, 2 * r), lw)
        else:
            pygame.draw.polygon(surf, color, [(cx, cy - r), (cx + r, cy + r), (cx - r, cy + r)], lw)

    spots = [("triangle", 0.12, 0.16, (110, 220, 170)), ("circle", 0.40, 0.10, (240, 110, 120)),
             ("cross", 0.72, 0.18, (120, 160, 255)), ("square", 0.22, 0.52, (240, 140, 220)),
             ("circle", 0.60, 0.58, (110, 220, 170)), ("triangle", 0.86, 0.50, (240, 110, 120)),
             ("cross", 0.40, 0.84, (240, 140, 220))]
    for kind, fx, fy, color in spots:
        shape(kind, int(fx * w), int(fy * h), _mix(color, c1, 0.45))
    _ghost(surf, "PS2", int(h * 0.40), (255, 255, 255), 55, pad=int(h * 0.04))
    return surf


def _art_psp(w, h, c1, c2):
    surf = _gradient(w, h, c1, c2)
    body = pygame.Rect(0, 0, int(w * 0.74), int(h * 0.40))
    body.center = (w // 2, int(h * 0.36))
    pygame.draw.rect(surf, _mix(c2, (255, 255, 255), 0.10), body, border_radius=max(6, h // 14))
    pygame.draw.rect(surf, _mix(c1, (255, 255, 255), 0.35), body, max(2, h // 90),
                     border_radius=max(6, h // 14))
    screen = body.inflate(-int(body.w * 0.34), -int(body.h * 0.22))
    pygame.draw.rect(surf, _mix(c2, (0, 0, 0), 0.4), screen, border_radius=max(3, h // 40))
    cx, cy = body.left + int(body.w * 0.09), body.centery
    unit = max(3, h // 40)
    pygame.draw.rect(surf, _mix(c1, (255, 255, 255), 0.5), (cx - unit * 2, cy - unit // 2, unit * 4, unit))
    pygame.draw.rect(surf, _mix(c1, (255, 255, 255), 0.5), (cx - unit // 2, cy - unit * 2, unit, unit * 4))
    bx = body.right - int(body.w * 0.09)
    for dx, dy in ((0, -2), (2, 0), (0, 2), (-2, 0)):
        pygame.draw.circle(surf, _mix(c1, (255, 255, 255), 0.5),
                           (bx + dx * unit, cy + dy * unit), max(2, unit // 2 + 1))
    _ghost(surf, "PSP", int(h * 0.30), (255, 255, 255), 55, anchor="center")
    return surf


def _art_dl(w, h, c1, c2):
    surf = _gradient(w, h, c1, c2)
    color = _mix(c1, (255, 255, 255), 0.45)
    cx, top = int(w * 0.76), int(h * 0.08)
    sh, sw = int(h * 0.26), max(6, int(h * 0.075))
    pygame.draw.rect(surf, color, (cx - sw // 2, top, sw, sh))
    head = int(h * 0.14)
    pygame.draw.polygon(surf, color, [(cx - head, top + sh), (cx + head, top + sh),
                                      (cx, top + sh + head)])
    bar_y, bar_h = int(h * 0.50), max(6, int(h * 0.06))
    seg = max(4, int(w * 0.035))
    gap = max(2, seg // 4)
    x, k = int(w * 0.50), 0
    while x + seg < w - int(w * 0.05):
        surf.fill(color if k < 7 else _mix(c2, c1, 0.35), (x, bar_y, seg, bar_h))
        x += seg + gap
        k += 1
    return surf


_ART = {"wasm": _art_wasm, "itch": _art_itch, "dolphin": _art_dolphin,
        "ps2": _art_ps2, "psp": _art_psp, "dl": _art_dl}
_CARDS: dict = {}


def _card_surface(entry, w, h, radius, tall_shade=0.62):
    """Arte + sombra inferior + esquinas redondeadas (cacheado)."""
    key = (entry["key"], w, h, radius)
    cached = _CARDS.get(key)
    if cached is not None:
        return cached
    if len(_CARDS) > 40:
        _CARDS.clear()
    c1, c2 = entry["colors"]
    surf = _ART[entry["key"]](w, h, c1, c2)
    shade_h = int(h * tall_shade)
    surf.blit(_gradient(w, shade_h, (0, 0, 0), (0, 0, 0), 0, 225), (0, h - shade_h))
    _rounded(surf, radius)
    try:
        surf = surf.convert_alpha()
    except Exception:
        pass
    _CARDS[key] = surf
    return surf


_AMBIENT: dict = {}


def _ambient(w, h, base, accent):
    key = (w, h, tuple(base), tuple(accent))
    cached = _AMBIENT.get(key)
    if cached is not None:
        return cached
    _AMBIENT.clear()
    dark = sum(base) / 3 < 128
    sw, sh = max(8, w // 14), max(8, h // 14)
    small = pygame.Surface((sw, sh), 0, 32)
    small.fill(_mix(base, (0, 0, 0), 0.35) if dark else _mix(base, (255, 255, 255), 0.2))
    for fx, fy, fr, t in ((0.15, 0.25, 0.35, 0.55), (0.82, 0.18, 0.30, 0.42),
                          (0.50, 0.78, 0.40, 0.50), (0.96, 0.88, 0.26, 0.35)):
        pygame.draw.circle(small, _mix(base, accent, t), (int(fx * sw), int(fy * sh)), int(fr * sw))
    mid = _smooth(small, (max(4, w // 3), max(4, h // 3)))
    big = _smooth(mid, (w, h))
    try:
        big = big.convert()
    except Exception:
        pass
    _AMBIENT[key] = big
    return big


_PIXEL = {
    "T": ["11111", "00100", "00100", "00100", "00100", "00100", "00100"],
    "U": ["10001", "10001", "10001", "10001", "10001", "10001", "01110"],
    "O": ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
    "R": ["11110", "10001", "10001", "11110", "10100", "10010", "10001"],
    "M": ["10001", "11011", "10101", "10101", "10001", "10001", "10001"],
    "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
}
_HEADER: dict = {}


def _header(w, hh, base, accent):
    key = (w, hh, tuple(base), tuple(accent), _c("ICON_COLOR"))
    cached = _HEADER.get(key)
    if cached is not None:
        return cached
    _HEADER.clear()
    surf = _gradient(w, hh, _mix(base, (0, 0, 0), 0.62), _mix(_mix(base, (0, 0, 0), 0.5), accent, 0.20))
    # "cubos" oscuros de fondo
    layer = pygame.Surface((w, hh), pygame.SRCALPHA)
    for i in range(16):
        cx = int((i * 0.137 + 0.05) % 1.0 * w)
        cy = int((0.2 + 0.37 * math.sin(i * 1.7) ** 2) * hh)
        size = int(hh * (0.35 + 0.25 * ((i * 7) % 5) / 5))
        shade = 18 + (i * 11) % 38
        pygame.draw.polygon(layer, (shade, shade, shade + 6, 150), [
            (cx, cy), (cx + size, cy - size // 3), (cx + size + size // 3, cy + size // 2),
            (cx + size // 3, cy + size)])
    surf.blit(layer, (0, 0))
    # logo TUTORMER en pixeles
    cell = max(3, int(hh * 0.078))
    gap = max(1, cell // 6)
    word = "TUTORMER"
    total_w = len(word) * 6 * cell - cell
    x0 = (w - total_w) // 2
    y0 = (hh - 7 * cell) // 2
    for shadow in (True, False):
        color = (0, 0, 0) if shadow else (250, 250, 250)
        off = max(2, cell // 2) if shadow else 0
        for n, letter in enumerate(word):
            for r, row in enumerate(_PIXEL[letter]):
                for col, ch in enumerate(row):
                    if ch == "1":
                        surf.fill(color, (x0 + n * 6 * cell + col * cell + off,
                                          y0 + r * cell + off, cell - gap, cell - gap))
    icon = _tienda_icon(int(hh * 0.60))
    if icon is not None:
        surf.blit(icon, (int(hh * 0.28), (hh - icon.get_height()) // 2))
    pygame.draw.line(surf, _mix(accent, (0, 0, 0), 0.45), (0, hh - 1), (w, hh - 1), 2)
    try:
        surf = surf.convert()
    except Exception:
        pass
    _HEADER[key] = surf
    return surf


# --- v1.3 descargas ---
# ==============================================================================
# DESCARGAS v1.3 (motor: download_manager.py)
# ==============================================================================
_DM = None


def _manager():
    """Administrador unico de descargas (siguen vivas aunque cierres la tienda)."""
    global _DM
    if _DM is None and dm is not None:
        _DM = dm.Manager()
        try:
            _DM.scan_pending()          # descargas a medias de una sesion anterior
        except Exception:
            traceback.print_exc()
    return _DM


def _fmt_eta(seconds):
    if seconds is None:
        return "--:--"
    seconds = int(seconds)
    if seconds >= 3600:
        return "%d:%02d:%02d" % (seconds // 3600, seconds % 3600 // 60, seconds % 60)
    return "%02d:%02d" % (seconds // 60, seconds % 60)


def _ellipsize(font, text, max_w):
    """Acorta por el medio para que se vea la extension (juego....apk)."""
    if font.size(text)[0] <= max_w or len(text) < 12:
        return text
    tail = text[-min(10, len(text) // 3):]
    head = text[:len(text) - len(tail)]
    while head and font.size(head + "..." + tail)[0] > max_w:
        head = head[:-1]
    return head + "..." + tail


def _extract_url(text):
    if not text:
        return None
    match = re.search(r"https?://[^\s\"'<>]+", str(text))
    return match.group(0) if match else None


def _read_clipboard():
    """Texto del portapapeles (Android: ClipboardManager por pyjnius)."""
    if ANDROID:
        try:
            activity = _activity()
            clip = activity.getSystemService("clipboard").getPrimaryClip()
            if clip is not None and clip.getItemCount() > 0:
                text = clip.getItemAt(0).coerceToText(activity)
                return str(text.toString()) if text is not None else None
        except Exception:
            traceback.print_exc()
        return None
    try:                                # PC: solo para pruebas
        import tkinter
        root = tkinter.Tk()
        root.withdraw()
        try:
            return root.clipboard_get()
        finally:
            root.destroy()
    except Exception:
        return None


# -- sonido de logro al terminar --------------------------------------------------
# 1) funcion/objeto de sonido del propio launcher (nombres probables, ver _G)
# 2) archivo achievement/logro/notif en la carpeta de recursos
# 3) campanita generada por codigo
# Todo va por canales del mixer (Sound.play): NO pausa pygame.mixer.music.
_SOUND_HOOKS = ("play_achievement_sound", "play_achievement", "achievement_sound",
                "play_notification_sound", "play_notification", "notification_sound",
                "play_unlock_sound")
_CHIME = None
_SND_FILES = None


def _launcher_sound():
    for name in _SOUND_HOOKS:
        obj = _G.get(name)
        if obj is None:
            continue
        try:
            if hasattr(obj, "play"):
                obj.play()
            elif callable(obj):
                obj()
            else:
                continue
            return True
        except Exception:
            continue
    return False


def _find_sound_file():
    global _SND_FILES
    if _SND_FILES is None:
        _SND_FILES = []
        roots = [Path(str(_G[k])) for k in ("SOUNDS_DIR", "SOUND_DIR", "RESOURCE_DIR",
                                             "ASSETS_DIR") if _G.get(k)]
        roots.append(Path(__file__).resolve().parent)
        for root in roots:
            try:
                depth0 = len(root.parts)
                for dirpath, dirs, files in os.walk(str(root)):
                    if len(Path(dirpath).parts) - depth0 > 3:
                        dirs[:] = []
                        continue
                    for fname in files:
                        low = fname.lower()
                        if low.endswith((".wav", ".ogg")) and \
                                re.search(r"achiev|logro|notif|unlock", low):
                            _SND_FILES.append(os.path.join(dirpath, fname))
            except Exception:
                pass
            if _SND_FILES:
                break
    return _SND_FILES[0] if _SND_FILES else None


def _make_chime():
    init = pygame.mixer.get_init()
    if not init or init[1] != -16:
        return None
    import array
    freq, _fmt, channels = init
    samples = array.array("h")
    for note, dur in ((880, 0.12), (1175, 0.12), (1568, 0.32)):
        n = int(freq * dur)
        for i in range(n):
            env = min(1.0, i / (freq * 0.01)) * (1.0 - i / n) ** 1.5
            value = int(9000 * env * math.sin(2 * math.pi * note * i / freq))
            for _ in range(channels):
                samples.append(value)
    return pygame.mixer.Sound(buffer=samples.tobytes())


def _play_done_sound():
    global _CHIME
    try:
        if _launcher_sound():
            return
        if not pygame.mixer.get_init():
            return
        path = _find_sound_file()
        if path:
            pygame.mixer.Sound(path).play()
            return
        if _CHIME is None:
            _CHIME = _make_chime()
        if _CHIME is not None:
            _CHIME.play()
    except Exception:
        traceback.print_exc()


# ==============================================================================
# LA TIENDA
# ==============================================================================
class Store:
    def __init__(self, ov):
        self.ov = ov
        self.index = 0
        self.scroll = 0.0
        self.vel = 0.0
        self.max_scroll = 0.0
        self.hits = []
        self.toast = None
        self.t0 = time.monotonic()
        self.press = None
        self.car_rect = pygame.Rect(0, 0, 0, 0)
        self.running = True
        self.installed = {}
        self.dl_open = False            # v1.3: panel de descargas
        self.dl_index = 0
        self.dl_cancel = None           # (id, hasta) = "toca de nuevo para cancelar"
        self._dl_live = set()           # descargas vistas en curso (sonido/instalar)
        self._veil = None
        _manager()
        self.refresh_installed()

    # -- estado --------------------------------------------------------------
    def refresh_installed(self):
        for entry in ENTRIES:
            self.installed[entry["key"]] = any(is_installed(p) for p in entry["packages"])

    def scale(self, w, h):
        s = getattr(self.ov, "scale", None) if self.ov is not None else None
        if not s:
            s = max(0.6, min(w / 1280.0, h / 720.0))
        return _clamp(float(s), 0.7, 2.0)

    def step(self, delta):
        self.index = (self.index + delta) % len(ENTRIES)

    def scroll_by(self, px):
        self.scroll = _clamp(self.scroll + px, 0.0, self.max_scroll)
        self.vel = 0.0

    def open_entry(self, index):
        entry = ENTRIES[index % len(ENTRIES)]
        if entry.get("action") == "clipboard":          # v1.3
            self.start_from_clipboard()
            return
        if entry.get("download") and not self.installed.get(entry["key"]):
            self.start_download(entry["download"])
            return
        try:
            message = launch_entry(entry)
        except Exception as exc:
            message = "Error: " + str(exc)[:70]
        self.toast = (message, time.monotonic() + 3.2)

    # -- eventos ---------------------------------------------------------------
    def handle(self, event):
        if self.dl_handle(event):                       # v1.3: panel de descargas abierto
            return
        kind = event.type
        if kind == pygame.QUIT:
            pygame.event.post(pygame.event.Event(pygame.QUIT))
            self.running = False
        elif kind == pygame.KEYDOWN:
            key = event.key
            _, h = self.size
            line = 90 * self.s
            if key in (pygame.K_ESCAPE, pygame.K_BACKSPACE, pygame.K_b):
                self.running = False
            elif key == pygame.K_LEFT:
                self.step(-1)
            elif key == pygame.K_RIGHT:
                self.step(1)
            elif key == pygame.K_UP:
                self.scroll_by(-line)
            elif key == pygame.K_DOWN:
                self.scroll_by(line)
            elif key == pygame.K_PAGEUP:
                self.scroll_by(-h * 0.8)
            elif key == pygame.K_PAGEDOWN:
                self.scroll_by(h * 0.8)
            elif key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
                self.open_entry(self.index)
        elif kind == pygame.JOYBUTTONDOWN:
            if event.button == 0:
                self.open_entry(self.index)
            elif event.button == 1:
                self.running = False
        elif kind == pygame.JOYHATMOTION:
            x, y = event.value
            if x:
                self.step(x)
            if y:
                self.scroll_by(-y * 90 * self.s)
        elif kind == pygame.MOUSEWHEEL:
            self.scroll_by(-event.y * 70 * self.s)
        elif kind == pygame.MOUSEBUTTONDOWN:
            button = getattr(event, "button", 1)
            if button == 1:
                self.on_down(event.pos)
            elif button == 4:
                self.scroll_by(-70 * self.s)
            elif button == 5:
                self.scroll_by(70 * self.s)
        elif kind == pygame.MOUSEMOTION:
            if self.press is not None:
                self.on_move(event.pos)
        elif kind == pygame.MOUSEBUTTONUP:
            if getattr(event, "button", 1) == 1 and self.press is not None:
                self.on_up(event.pos)

    def on_down(self, pos):
        now = time.monotonic()
        self.press = {"start": pos, "scroll0": self.scroll, "mode": None,
                      "samples": [(now, pos[1])]}
        self.vel = 0.0

    def on_move(self, pos):
        if self.dl_open:                                # v1.3: no hacer scroll detras del panel
            return
        press = self.press
        dx, dy = pos[0] - press["start"][0], pos[1] - press["start"][1]
        if press["mode"] is None and max(abs(dx), abs(dy)) > 14 * self.s:
            press["mode"] = "x" if abs(dx) > abs(dy) else "y"
        if press["mode"] == "y":
            self.scroll = _clamp(press["scroll0"] - dy, 0.0, self.max_scroll)
            now = time.monotonic()
            press["samples"].append((now, pos[1]))
            press["samples"] = [s for s in press["samples"] if now - s[0] < 0.12]

    def on_up(self, pos):
        press, self.press = self.press, None
        mode = press["mode"]
        if mode is None:
            self.tap(pos)
        elif mode == "y":
            samples = press["samples"]
            if len(samples) >= 2 and time.monotonic() - samples[-1][0] < 0.08:
                dt = max(0.016, samples[-1][0] - samples[0][0])
                self.vel = _clamp(-(samples[-1][1] - samples[0][1]) / dt, -4000.0, 4000.0)
        elif mode == "x":
            dx = pos[0] - press["start"][0]
            if self.car_rect.collidepoint(press["start"]) and abs(dx) > 60 * self.s:
                self.step(-1 if dx > 0 else 1)

    def tap(self, pos):
        for rect, action, arg in reversed(self.hits):
            if rect.collidepoint(pos):
                if action == "back":
                    self.running = False
                elif action == "up":
                    self.scroll_by(-self.size[1] * 0.6)
                elif action == "down":
                    self.scroll_by(self.size[1] * 0.6)
                elif action == "prev":
                    self.step(-1)
                elif action == "next":
                    self.step(1)
                elif action == "select":
                    self.index = arg
                elif action == "open":
                    self.open_entry(arg)
                elif action.startswith("dl_"):
                    self.dl_action(action, arg)
                return

    def update(self, dt):
        self.dl_update()
        if self.press is not None and self.press["mode"] == "y":
            return
        if abs(self.vel) > 20:
            self.scroll += self.vel * dt
            self.vel *= max(0.0, 1.0 - 3.6 * dt)
            if self.scroll <= 0 or self.scroll >= self.max_scroll:
                self.vel = 0.0
        else:
            self.vel = 0.0
        self.scroll = _clamp(self.scroll, 0.0, self.max_scroll)

    # -- dibujo ----------------------------------------------------------------
    def hit(self, rect, action, arg=None, clip=None):
        rect = rect.clip(clip) if clip is not None else rect
        if rect.width > 0 and rect.height > 0:
            self.hits.append((rect, action, arg))

    def draw(self, screen):
        w, h = self.size = screen.get_size()
        s = self.s = self.scale(w, h)
        accent, base = _c("GREEN"), _c("BG")
        text_c, muted = _c("WHITE"), _c("MUTED")
        self.hits = []
        screen.blit(_ambient(w, h, base, accent), (0, 0))

        mar = int(26 * s)
        hh = int(min(84 * s, h * 0.17))
        content = pygame.Rect(0, hh, w, h - hh)
        screen.set_clip(content)
        y = hh + int(18 * s) - int(self.scroll)

        # Titulo de seccion
        big, mid = _font(38 * s), _font(30 * s)
        t1 = _text(big, "Juegos de ", text_c)
        t2 = _text(mid, "TutorStore", accent)
        screen.blit(t1, (mar, y))
        screen.blit(t2, (mar + t1.get_width(), y + t1.get_height() - t2.get_height() - int(2 * s)))
        y += t1.get_height() + int(14 * s)

        # Carrusel: tarjeta destacada + 2 laterales
        n = len(ENTRIES)
        ch = int(max(220, min(h * 0.56, 350 * s)))
        hero_w = int(min(w * 0.60, ch * 1.62))
        side_w = int(ch * 0.60)
        gap = int(14 * s)
        radius = max(8, int(14 * s))
        hero = pygame.Rect(mar, y, hero_w, ch)
        self.draw_hero(screen, hero, ENTRIES[self.index], s, radius, accent)
        self.hit(hero, "open", self.index, content)
        x = hero.right + gap
        for k in (1, 2):
            idx = (self.index + k) % n
            rect = pygame.Rect(x, y, side_w, ch)
            if rect.left < w:
                self.draw_side(screen, rect, ENTRIES[idx], s, radius)
                self.hit(rect, "select", idx, content)
            x += side_w + gap
        self.car_rect = pygame.Rect(0, y, w, ch)
        # flechas < >
        arrow_r = int(21 * s)
        for sign in (-1, 1):
            cx = hero.left + int(30 * s) if sign < 0 else hero.right - int(30 * s)
            cy = hero.centery
            pygame.draw.circle(screen, (24, 28, 32), (cx, cy), arrow_r)
            pygame.draw.circle(screen, (205, 212, 216), (cx, cy), arrow_r, max(1, int(2 * s)))
            d = int(7 * s)
            back, tip = cx - sign * (d // 2), cx + sign * (d // 2)
            pts = [(back, cy - d), (tip, cy), (back, cy + d)]
            pygame.draw.lines(screen, (235, 240, 242), False, pts, max(2, int(3 * s)))
            hit = pygame.Rect(0, 0, int(arrow_r * 2.8), int(arrow_r * 2.8))
            hit.center = (cx, cy)
            self.hit(hit, "prev" if sign < 0 else "next", None, content)
        y += ch + int(12 * s)

        # Puntos de pagina
        dot_r = max(3, int(5 * s))
        total = n * dot_r * 4
        dx0 = hero.centerx - total // 2 + dot_r * 2
        for i in range(n):
            color = accent if i == self.index else _mix(base, muted, 0.5)
            pygame.draw.circle(screen, color, (dx0 + i * dot_r * 4, y + dot_r), dot_r)
        y += dot_r * 2 + int(22 * s)

        # Banner amistoso
        pad = int(18 * s)
        fb = _font(19 * s, False)
        icon_s = int(46 * s)
        text_w = w - 2 * mar - 2 * pad - icon_s - int(14 * s)
        lines = _wrap(fb, BANNER_TEXT, max(60, text_w))
        bh = max(icon_s, len(lines) * fb.get_linesize()) + 2 * pad
        banner = pygame.Rect(mar, y, w - 2 * mar, bh)
        if banner.bottom > hh and banner.top < h:
            self.panel(screen, banner, _c("SURFACE"), accent, radius, s)
            icon = _tienda_icon(icon_s)
            if icon is not None:
                screen.blit(icon, icon.get_rect(midleft=(banner.left + pad, banner.centery)))
            ty = banner.centery - len(lines) * fb.get_linesize() // 2
            for line in lines:
                screen.blit(_text(fb, line, _c("WHITE")), (banner.left + pad + icon_s + int(14 * s), ty))
                ty += fb.get_linesize()
        y += bh + int(26 * s)

        # Rejilla con las 5 tarjetas
        screen.blit(_text(_font(26 * s), "Todos los juegos y emuladores", text_c), (mar, y))
        y += _font(26 * s).get_linesize() + int(12 * s)
        cols = 3 if w >= 1100 else 2
        cgap = int(16 * s)
        cw = (w - 2 * mar - cgap * (cols - 1)) // cols
        cardh = int(cw * 0.60)
        for i, entry in enumerate(ENTRIES):
            r_, c_ = divmod(i, cols)
            rect = pygame.Rect(mar + c_ * (cw + cgap), y + r_ * (cardh + cgap), cw, cardh)
            if rect.bottom > hh and rect.top < h:
                self.draw_tile(screen, rect, entry, s, radius, accent, i == self.index)
                self.hit(rect, "open", i, content)
        rows = (len(ENTRIES) + cols - 1) // cols
        y += rows * (cardh + cgap)

        content_h = (y + int(self.scroll)) - hh
        self.max_scroll = max(0.0, content_h + int(110 * s) - (h - hh))
        screen.set_clip(None)

        screen.blit(_header(w, hh, base, accent), (0, 0))
        self.draw_floating(screen, s, accent)
        self.draw_downloads(screen, s, accent)
        self.draw_toast(screen, s, accent)
        fade = 1.0 - min(1.0, (time.monotonic() - self.t0) / 0.25)
        if fade > 0:
            veil = pygame.Surface((w, h))
            veil.set_alpha(int(255 * fade))
            screen.blit(veil, (0, 0))

    # -- descargas v1.3 -----------------------------------------------------------
    def say(self, message, secs=3.2):
        self.toast = (message, time.monotonic() + secs)

    def dl_items(self):
        mgr = _manager()
        if mgr is None:
            return []
        return [i for i in mgr.items if i.state != dm.CANCELLED]

    def dl_cur(self):
        items = self.dl_items()
        if not items:
            return None
        self.dl_index %= len(items)
        return items[self.dl_index]

    def dl_step(self, delta):
        n = len(self.dl_items())
        if n:
            self.dl_index = (self.dl_index + delta) % n
            self.dl_cancel = None

    def start_download(self, url):
        mgr = _manager()
        if mgr is None:
            self.say("Falta download_manager.py")
            return
        try:
            item = mgr.add(url)
        except Exception as exc:
            self.say("Descarga: " + str(exc)[:70], 4.0)
            return
        items = self.dl_items()
        self.dl_index = items.index(item) if item in items else 0
        self.dl_open = True
        self._dl_live.add(item.id)
        if mgr.notice:
            self.say(mgr.notice, 5.0)

    def start_from_clipboard(self):
        url = _extract_url(_read_clipboard())
        if url is None:
            self.say("Copia primero un enlace directo (http/https) y vuelve a tocar", 4.0)
            return
        self.start_download(url)

    def dl_handle(self, event):
        """Con el panel abierto captura teclado / mando. True = evento consumido."""
        if not self.dl_open:
            return False
        kind = event.type
        if kind == pygame.KEYDOWN:
            key = event.key
            if key in (pygame.K_ESCAPE, pygame.K_BACKSPACE, pygame.K_b):
                self.dl_open = False
            elif key == pygame.K_LEFT:
                self.dl_step(-1)
            elif key == pygame.K_RIGHT:
                self.dl_step(1)
            elif key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
                self.dl_action("dl_primary")
            return True
        if kind == pygame.JOYBUTTONDOWN:
            if event.button == 0:
                self.dl_action("dl_primary")
            elif event.button == 1:
                self.dl_open = False
            return True
        if kind == pygame.JOYHATMOTION:
            if event.value[0]:
                self.dl_step(event.value[0])
            return True
        return kind == pygame.MOUSEWHEEL

    def dl_action(self, action, arg=None):
        if action == "dl_toggle":
            self.dl_open = bool(self.dl_items())
            return
        if action == "dl_close":
            self.dl_open = False
            return
        it = self.dl_cur()
        if it is None or action == "dl_noop":
            return
        if action == "dl_prev":
            self.dl_step(-1)
        elif action == "dl_next":
            self.dl_step(1)
        elif action == "dl_primary":                    # Enter / A del mando
            if it.state in (dm.RUNNING, dm.PROBING):
                self.dl_action("dl_pause")
            elif it.state in (dm.PAUSED, dm.ERROR):
                self.dl_action("dl_resume")
            elif it.state == dm.DONE:
                if it.is_apk():
                    self.dl_action("dl_install")
                elif it.is_zip() and it.extract["state"] in ("idle", "error"):
                    self.dl_action("dl_extract")
                else:
                    self.dl_action("dl_openfile")
        elif action == "dl_pause":
            it.pause()
        elif action == "dl_resume":
            self.dl_cancel = None
            it.resume()
        elif action == "dl_cancel":
            now = time.monotonic()
            if self.dl_cancel and self.dl_cancel[0] == it.id and now < self.dl_cancel[1]:
                self.dl_cancel = None
                it.cancel()
                self.say("Descarga cancelada")
            else:
                self.dl_cancel = (it.id, now + 3.0)
        elif action == "dl_install":
            ok, message = dm.install_apk(it.final)
            self.say(message, 4.5)
        elif action == "dl_extract":
            if it.start_extract():
                self.say("Extrayendo en Juegos/ ...", 3.0)
        elif action == "dl_openfile":
            ex = it.extract
            target = ex["dest"] if ex["state"] == "done" and ex["dest"] else it.final
            ok, message = dm.open_file(target)
            if not ok:
                self.say(message, 4.5)
        elif action == "dl_remove":
            mgr = _manager()
            if mgr is not None and it.state == dm.DONE:
                mgr.remove(it)

    def dl_update(self):
        """Detecta descargas terminadas: sonido de logro + instalador / panel."""
        mgr = _manager()
        if mgr is None:
            return
        for it in list(mgr.items):
            if it.state in (dm.RUNNING, dm.PROBING, dm.PAUSING):
                self._dl_live.add(it.id)
            elif it.state == dm.DONE and not it.notified:
                it.notified = True
                self.say("Descarga completa: " + it.name, 4.0)
                if it.id in self._dl_live:              # solo si la vimos terminar en vivo
                    _play_done_sound()
                    items = self.dl_items()
                    if it in items:
                        self.dl_index = items.index(it)
                    self.dl_open = True
                    if it.is_apk():
                        ok, message = dm.install_apk(it.final)
                        self.say(message, 4.5)

    def dl_lines(self, it, snap):
        """(linea 1, color, linea 2) de detalle bajo la barra."""
        muted, white, amber = _c("MUTED"), _c("WHITE"), _c("AMBER")
        st = snap["state"]
        if snap["ranged"] or st == dm.RUNNING:
            threads = snap["threads"]
            mode = ("%d hilos en paralelo" % threads if threads > 1
                    else "1 hilo (el servidor no admite descarga por partes)")
        else:
            mode = ""
        if st == dm.RUNNING:
            if snap["retrying"]:
                return "Reintentando conexion...", amber, mode
            return ("%.2f MB/s      ETA %s" % (snap["speed_mbs"], _fmt_eta(snap["eta"])),
                    white, mode)
        if st == dm.PROBING:
            return "Conectando con el servidor...", white, ""
        if st == dm.PAUSING:
            return "Guardando progreso...", white, ""
        if st == dm.PAUSED:
            return "Pausado. El progreso esta guardado: toca REANUDAR.", white, mode
        if st == dm.ERROR:
            return it.error or "Error", amber, "El progreso se conserva: toca REANUDAR."
        ex = it.extract
        if ex["state"] == "running":
            return "Extrayendo %d / %d archivos..." % (ex["done"], ex["total"]), white, ""
        if ex["state"] == "done":
            return "Extraido en: " + ex["dest"], white, ""
        if ex["state"] == "error":
            return "Error al extraer: " + ex["error"], amber, "Guardado en: " + it.final
        return "Guardado en: " + str(it.final), white, ""

    def dl_buttons(self, it):
        st = it.state
        armed = bool(self.dl_cancel and self.dl_cancel[0] == it.id
                     and time.monotonic() < self.dl_cancel[1])
        cancel = ("TOCA DE NUEVO" if armed else "CANCELAR", "dl_cancel", "danger", True)
        hide = ("OCULTAR", "dl_close", "normal", True)
        if st in (dm.PROBING, dm.RUNNING):
            return [("PAUSAR", "dl_pause", "primary", True), cancel, hide]
        if st == dm.PAUSING:
            return [("PAUSANDO...", None, "normal", False), cancel, hide]
        if st in (dm.PAUSED, dm.ERROR):
            return [("REANUDAR", "dl_resume", "primary", True), cancel, hide]
        ex = it.extract
        if it.is_apk():
            main = ("INSTALAR", "dl_install", "primary", True)
        elif it.is_zip():
            if ex["state"] == "running":
                pct = int(100 * ex["done"] / ex["total"]) if ex["total"] else 0
                main = ("EXTRAYENDO %d%%" % pct, None, "normal", False)
            elif ex["state"] == "done":
                main = ("ABRIR", "dl_openfile", "primary", True)
            else:
                main = ("EXTRAER", "dl_extract", "primary", True)
        else:
            main = ("ABRIR", "dl_openfile", "primary", True)
        return [main, ("QUITAR", "dl_remove", "normal", True), hide]

    def dl_btn(self, screen, rect, label, action, kind, enabled, k, accent):
        radius = max(6, int(12 * k))
        if not enabled:
            fill, border, fg = _c("SURFACE_ALT"), _c("MUTED"), _c("MUTED")
        elif kind == "primary":
            fill, border, fg = accent, _mix(accent, (255, 255, 255), 0.4), _c("ON_ACCENT")
        elif kind == "danger":
            fill, border, fg = (190, 52, 46), (240, 120, 110), (255, 255, 255)
        else:
            fill, border, fg = _c("SURFACE_ALT"), accent, _c("WHITE")
        pygame.draw.rect(screen, fill, rect, border_radius=radius)
        if enabled and kind != "normal":                 # brillo estilo Xbox 360
            gloss = pygame.Surface((rect.w - 6, rect.h // 2 - 3), pygame.SRCALPHA)
            gloss.fill((255, 255, 255, 40))
            screen.blit(gloss, (rect.x + 3, rect.y + 3))
        pygame.draw.rect(screen, border, rect, max(2, int(2 * k)), border_radius=radius)
        txt = _font(22 * k).render(label, True, fg)
        screen.blit(txt, txt.get_rect(center=rect.center))
        if enabled and action:
            self.hits.append((rect, action, None))

    def draw_xbar(self, screen, rect, snap, k, accent):
        """Barra de progreso segmentada y brillante, estilo dashboard Xbox 360."""
        track, muted = _c("SURFACE_ALT"), _c("MUTED")
        radius = max(3, int(5 * k))
        pygame.draw.rect(screen, _mix(track, (0, 0, 0), 0.35), rect, border_radius=radius)
        inner = rect.inflate(-int(10 * k), -int(10 * k))
        seg_w, gap = max(5, int(18 * k)), max(2, int(3 * k))
        count = max(1, (inner.w + gap) // (seg_w + gap))
        active = snap["state"] in (dm.RUNNING, dm.DONE, dm.PROBING)
        fill = accent if active else _mix(accent, muted, 0.55)
        light = _mix(fill, (255, 255, 255), 0.38)
        dim = _mix(track, muted, 0.22)
        frac = _clamp(snap["percent"] / 100.0, 0.0, 1.0)
        shift = int(time.monotonic() * 14)
        for i in range(count):
            x = inner.left + i * (seg_w + gap)
            if snap["known"]:
                part = _clamp(frac * count - i, 0.0, 1.0)
            else:                                        # tamano desconocido: barrido
                part = 1.0 if snap["state"] == dm.RUNNING and (i - shift) % 12 < 3 else 0.0
            pygame.draw.rect(screen, dim, (x, inner.top, seg_w, inner.h))
            if part > 0:
                wpx = max(1, int(seg_w * part))
                pygame.draw.rect(screen, fill, (x, inner.top, wpx, inner.h))
                pygame.draw.rect(screen, light, (x, inner.top, wpx, inner.h // 2))
        pygame.draw.rect(screen, _mix(accent, (0, 0, 0), 0.45), rect,
                         max(2, int(2 * k)), border_radius=radius)

    def draw_dl_chip(self, screen, s, accent, items):
        """Boton 'DESCARGAS' (abajo al centro) cuando el panel esta oculto."""
        w, h = self.size
        active = [i for i in items if i.state in (dm.PROBING, dm.RUNNING, dm.PAUSING)]
        cur = active[0] if active else self.dl_cur()
        snap = cur.snapshot()
        if active:
            label = "DESCARGAS  %d%%  %.1f MB/s" % (snap["percent"], snap["speed_mbs"])
        else:
            label = "DESCARGAS (%d)" % len(items)
        txt = _font(19 * s).render(label, True, _c("WHITE"))
        bh = max(60, min(int(56 * s), 100))
        rect = pygame.Rect(0, 0, max(int(260 * s), txt.get_width() + int(44 * s)), bh)
        rect.midbottom = (w // 2, h - int(14 * s))
        self.button(screen, rect, accent, s)
        screen.blit(txt, txt.get_rect(center=(rect.centerx, rect.centery - int(4 * s))))
        if active and snap["known"]:
            bar_w = int((rect.w - int(24 * s)) * _clamp(snap["percent"] / 100.0, 0, 1))
            pygame.draw.rect(screen, accent, (rect.left + int(12 * s), rect.bottom - int(12 * s),
                                              max(2, bar_w), max(3, int(4 * s))))
        self.hits.append((rect, "dl_toggle", None))

    def draw_downloads(self, screen, s, accent):
        items = self.dl_items()
        if not items:
            self.dl_open = False
            return
        if not self.dl_open:
            self.draw_dl_chip(screen, s, accent, items)
            return
        w, h = self.size
        it = self.dl_cur()
        snap = it.snapshot()
        k = _clamp(min(s, (h - 24) / 410.0), 0.5, 2.0)
        if self._veil is None or self._veil.get_size() != (w, h):
            self._veil = pygame.Surface((w, h), pygame.SRCALPHA)
            self._veil.fill((0, 0, 0, 175))
        screen.blit(self._veil, (0, 0))
        pw, ph = min(w - int(40 * k), int(900 * k)), int(400 * k)
        panel = pygame.Rect(0, 0, pw, ph)
        panel.center = (w // 2, h // 2)
        self.hits = [(pygame.Rect(0, 0, w, h), "dl_close", None), (panel, "dl_noop", None)]
        self.panel(screen, panel, _c("SURFACE"), accent, max(8, int(16 * k)), k)
        pad = int(24 * k)
        x0, x1 = panel.left + pad, panel.right - pad
        white, muted, amber = _c("WHITE"), _c("MUTED"), _c("AMBER")
        y = panel.top + pad

        # cabecera + selector si hay varias descargas
        f_h = _font(20 * k)
        screen.blit(f_h.render("DESCARGAS", True, accent), (x0, y))
        if len(items) > 1:
            side, right = int(44 * k), x1
            for name, sign in (("dl_next", 1), ("dl_prev", -1)):
                r = pygame.Rect(0, 0, side, side)
                r.topright = (right, y - int(8 * k))
                self.button(screen, r, accent, k)
                d = side // 5
                cx, cy = r.center
                pygame.draw.polygon(screen, white, [(cx - sign * d, cy - d),
                                                    (cx + sign * d, cy), (cx - sign * d, cy + d)])
                self.hits.append((r, name, None))
                right = r.left - int(8 * k)
            counter = f_h.render("%d / %d" % (self.dl_index + 1, len(items)), True, muted)
            screen.blit(counter, (right - counter.get_width(), y))
        y += f_h.get_linesize() + int(12 * k)

        # nombre + estado
        styles = {dm.PROBING: ("CONECTANDO", accent, _c("ON_ACCENT")),
                  dm.RUNNING: ("DESCARGANDO", accent, _c("ON_ACCENT")),
                  dm.PAUSING: ("PAUSANDO", (255, 205, 0), (20, 20, 20)),
                  dm.PAUSED: ("PAUSADO", (255, 205, 0), (20, 20, 20)),
                  dm.ERROR: ("ERROR", (190, 52, 46), (255, 255, 255)),
                  dm.DONE: ("COMPLETO", accent, _c("ON_ACCENT"))}
        label, bg, fg = styles.get(snap["state"], ("...", muted, white))
        if snap["state"] == dm.RUNNING and snap["retrying"]:
            label, bg, fg = "REINTENTANDO", (255, 205, 0), (20, 20, 20)
        chip = self.chip(screen, label, _font(14 * k), (x1, y + int(4 * k)), bg, fg, k,
                         anchor="topright")
        f_n = _font(28 * k)
        name = _ellipsize(f_n, snap["name"], x1 - x0 - chip.width - int(14 * k))
        screen.blit(f_n.render(name, True, white), (x0, y))
        y += f_n.get_linesize() + int(6 * k)

        # porcentaje + MB
        f_p, f_m = _font(46 * k), _font(24 * k)
        pct = ("%d%%" % int(snap["percent"])) if snap["known"] else "..."
        ptxt = f_p.render(pct, True, accent)
        screen.blit(ptxt, (x0, y))
        mb = ("%.1f / %.1f MB" % (snap["done_mb"], snap["total_mb"]) if snap["known"]
              else "%.1f MB" % snap["done_mb"])
        mtxt = f_m.render(mb, True, white)
        screen.blit(mtxt, (x1 - mtxt.get_width(),
                           y + ptxt.get_height() - mtxt.get_height() - int(6 * k)))
        y += ptxt.get_height() + int(8 * k)

        bar = pygame.Rect(x0, y, x1 - x0, int(38 * k))
        self.draw_xbar(screen, bar, snap, k, accent)
        y = bar.bottom + int(12 * k)

        # detalle: velocidad / ETA / hilos / ruta / errores
        line1, color1, line2 = self.dl_lines(it, snap)
        f_s, f_i = _font(20 * k, False), _font(17 * k, False)
        screen.blit(f_s.render(_ellipsize(f_s, line1, x1 - x0), True, color1), (x0, y))
        y += f_s.get_linesize()
        if line2:
            screen.blit(f_i.render(_ellipsize(f_i, line2, x1 - x0), True, muted), (x0, y))

        # botones grandes
        btns = self.dl_buttons(it)
        gap, bh = int(14 * k), int(64 * k)
        bw = min(int(320 * k), (x1 - x0 - gap * (len(btns) - 1)) // len(btns))
        bx = x0
        for text, action, kind, enabled in btns:
            rect = pygame.Rect(bx, panel.bottom - pad - bh, bw, bh)
            self.dl_btn(screen, rect, text, action, kind, enabled, k, accent)
            bx += bw + gap

    def panel(self, screen, rect, fill, border, radius, s):
        surf = pygame.Surface(rect.size, pygame.SRCALPHA)
        pygame.draw.rect(surf, (fill[0], fill[1], fill[2], 225), surf.get_rect(), border_radius=radius)
        pygame.draw.rect(surf, border, surf.get_rect(), max(2, int(2 * s)), border_radius=radius)
        screen.blit(surf, rect.topleft)

    def chip(self, screen, label, font, pos, bg, fg, s, anchor="topleft"):
        txt = _text(font, label, fg)
        rect = pygame.Rect(0, 0, txt.get_width() + int(14 * s), txt.get_height() + int(8 * s))
        setattr(rect, anchor, pos)
        pygame.draw.rect(screen, bg, rect, border_radius=max(3, int(5 * s)))
        screen.blit(txt, txt.get_rect(center=rect.center))
        return rect

    def draw_hero(self, screen, rect, entry, s, radius, accent):
        if rect.right < 0 or rect.left > screen.get_width():
            return
        screen.blit(_card_surface(entry, rect.w, rect.h, radius), rect.topleft)
        pygame.draw.rect(screen, accent, rect, max(2, int(3 * s)), border_radius=radius)
        pad = int(22 * s)
        ft, fs, fd = _font(32 * s), _font(19 * s), _font(17 * s, False)
        lines = _wrap(fd, entry["desc"], rect.w - 2 * pad)[:3]
        block = (fd.get_linesize() * len(lines) + ft.get_linesize() + fs.get_linesize()
                 + int(40 * s))
        y = rect.bottom - pad - block
        self.chip(screen, entry["tag"], _font(12 * s), (rect.left + pad, y),
                  (255, 205, 0), (20, 20, 20), s)
        y += int(36 * s)
        screen.blit(_text(ft, entry["title"], (255, 255, 255)), (rect.left + pad, y))
        y += ft.get_linesize()
        screen.blit(_text(fs, entry["subtitle"], _mix(accent, (255, 255, 255), 0.35)), (rect.left + pad, y))
        y += fs.get_linesize() + int(4 * s)
        for line in lines:
            screen.blit(_text(fd, line, (235, 238, 240)), (rect.left + pad, y))
            y += fd.get_linesize()

    def draw_side(self, screen, rect, entry, s, radius):
        screen.blit(_card_surface(entry, rect.w, rect.h, radius), rect.topleft)
        f = _font(19 * s)
        title = _text(f, entry["title"], (255, 255, 255))
        previous = screen.get_clip()
        screen.set_clip(rect.clip(previous))
        screen.blit(title, (rect.left + int(14 * s), rect.bottom - int(14 * s) - title.get_height()))
        screen.set_clip(previous)

    def draw_tile(self, screen, rect, entry, s, radius, accent, featured):
        screen.blit(_card_surface(entry, rect.w, rect.h, radius, 0.55), rect.topleft)
        pygame.draw.rect(screen, accent if featured else _mix(accent, (0, 0, 0), 0.55), rect,
                         max(2, int((3 if featured else 2) * s)), border_radius=radius)
        pad = int(14 * s)
        ft, fs = _font(22 * s), _font(15 * s, False)
        title = _text(ft, entry["title"], (255, 255, 255))
        sub = _text(fs, entry["subtitle"], (225, 230, 234))
        by = rect.bottom - pad
        screen.blit(sub, (rect.left + pad, by - sub.get_height()))
        screen.blit(title, (rect.left + pad, by - sub.get_height() - title.get_height()))
        if entry.get("action") == "clipboard":
            status, bg = "MULTI-HILO", (255, 205, 0)
        elif self.installed.get(entry["key"]):
            status, bg = "INSTALADO", accent
        elif entry["packages"]:
            status, bg = "DESCARGA", (255, 205, 0)
        else:
            status, bg = "WEB", (240, 244, 245)
        self.chip(screen, status, _font(12 * s), (rect.left + pad, rect.top + pad), bg,
                  (16, 16, 16), s)
        self.chip(screen, "DESCARGAR" if entry.get("action") == "clipboard" else "ABRIR",
                  _font(14 * s), (rect.right - pad, rect.bottom - pad),
                  accent, _c("ON_ACCENT"), s, anchor="bottomright")

    def draw_floating(self, screen, s, accent):
        w, h = self.size
        font = _font(19 * s)
        label = _text(font, "<  Volver (B)", _c("WHITE"))
        bh = max(60, min(int(56 * s), 100))
        back = pygame.Rect(int(18 * s), h - int(14 * s) - bh, label.get_width() + int(44 * s), bh)
        self.button(screen, back, accent, s)
        screen.blit(label, label.get_rect(center=back.center))
        self.hits.append((back, "back", None))
        if self.max_scroll > 0:
            right = w - int(18 * s)
            for name, sign in (("down", 1), ("up", -1)):
                rect = pygame.Rect(0, 0, bh, bh)
                rect.bottomright = (right, h - int(14 * s))
                self.button(screen, rect, accent, s)
                d = bh // 5
                cx, cy = rect.center
                pts = [(cx - d, cy - sign * d // 2), (cx + d, cy - sign * d // 2),
                       (cx, cy + sign * d // 2 + sign * d // 3)]
                pygame.draw.polygon(screen, _c("WHITE"), pts)
                self.hits.append((rect, name, None))
                right = rect.left - int(10 * s)

    def button(self, screen, rect, accent, s):
        pygame.draw.rect(screen, _c("SURFACE"), rect, border_radius=max(6, int(12 * s)))
        pygame.draw.rect(screen, accent, rect, max(2, int(2 * s)), border_radius=max(6, int(12 * s)))

    def draw_toast(self, screen, s, accent):
        if not self.toast:
            return
        message, until = self.toast
        if time.monotonic() > until:
            self.toast = None
            return
        w, h = self.size
        txt = _text(_font(19 * s), message, _c("WHITE"))
        rect = pygame.Rect(0, 0, txt.get_width() + int(40 * s), txt.get_height() + int(24 * s))
        rect.midbottom = (w // 2, h - int(90 * s))
        self.panel(screen, rect, _c("SURFACE"), accent, max(6, int(12 * s)), s)
        screen.blit(txt, txt.get_rect(center=rect.center))


def _surface(ov):
    if ov is not None and getattr(ov, "virtual", None) is not None:
        return ov.virtual
    return pygame.display.get_surface()


def run(g=None, overlay=None):
    """Bucle propio de la tienda. Bloquea hasta que el usuario sale (B / Volver)."""
    ov = overlay if overlay is not None else _OV
    store = Store(ov)
    previous = getattr(ov, "raw_mouse", False) if ov is not None else False
    if ov is not None:
        ov.raw_mouse = True
        ov._raw_finger = None
        ov.drag = None
    clock = pygame.time.Clock()
    try:
        while store.running:
            dt = min(0.05, clock.tick(60) / 1000.0)
            screen = _surface(ov)
            if screen is None:
                break
            store.size = screen.get_size()
            store.s = store.scale(*store.size)
            for event in pygame.event.get():
                store.handle(event)
            if not store.running:
                break
            store.update(dt)
            store.draw(screen)
            pygame.display.flip()
    finally:
        if ov is not None:
            ov.raw_mouse = previous
            ov.drag = None
    return None


# ==============================================================================
# AJUSTES CON SCROLL (reemplaza draw_settings) Y ENGANCHES EN TouchOverlay
# ==============================================================================
_SET = {"title": None, "scroll": 0.0, "max": 0.0, "sel": None, "page": 200.0,
        "rows": [], "up": None, "down": None, "view": None, "scrollable": False}


def settings_scroll_by(px):
    _SET["scroll"] = _clamp(_SET["scroll"] + px, 0.0, _SET["max"])


def draw_settings(screen, fonts, title, rows, selected, scale):
    g = _G
    cached_text, rounded_rect = g["cached_text"], g["rounded_rect"]
    GREEN, SURFACE, SURFACE_ALT = g["GREEN"], g["SURFACE"], g["SURFACE_ALT"]
    WHITE, MUTED, FOCUS, ON_ACCENT = g["WHITE"], g["MUTED"], g["FOCUS"], g["ON_ACCENT"]
    width, height = screen.get_size()
    screen.blit(g["get_shade"]((width, height), g["SHADE_ALPHA"]), (0, 0))

    body_font = fonts["notice_body"]
    title_surface = cached_text(fonts["notice_title"], title, WHITE)
    pad = int(26 * scale)
    panel_w = min(int(620 * scale), width - int(60 * scale))
    row_h = body_font.get_linesize() + int(16 * scale)
    gap = int(6 * scale)
    footer = cached_text(
        fonts["help"], "IZQ / DER: CAMBIAR     ENTER / A: ELEGIR     ESC / B: VOLVER", MUTED)
    chrome = (pad * 2 + title_surface.get_height() + int(14 * scale)
              + int(10 * scale) + footer.get_height())
    content_h = len(rows) * (row_h + gap)
    top_margin, bottom_reserve = int(12 * scale), int(84 * scale)
    avail = max(int(160 * scale), height - top_margin - bottom_reserve)
    view_h = min(content_h, max(row_h, avail - chrome))
    panel_h = chrome + view_h
    rect = pygame.Rect(0, 0, panel_w, panel_h)
    rect.centerx = width // 2
    rect.top = top_margin + max(0, (avail - panel_h) // 2)
    rounded_rect(screen, SURFACE, rect, int(16 * scale))
    rounded_rect(screen, GREEN, rect, int(16 * scale), max(2, int(2 * scale)))

    st = _SET
    scrollable = content_h > view_h
    st["max"] = float(max(0, content_h - view_h))
    st["page"] = max(40.0, view_h * 0.7)
    st["scrollable"] = scrollable
    if st["title"] != title:
        st["title"], st["scroll"], st["sel"] = title, 0.0, None
    if st["sel"] != selected:
        st["sel"] = selected
        top = selected * (row_h + gap)
        if top < st["scroll"]:
            st["scroll"] = float(top)
        elif top + row_h > st["scroll"] + view_h:
            st["scroll"] = float(top + row_h - view_h)
    st["scroll"] = _clamp(st["scroll"], 0.0, st["max"])

    y = rect.top + pad
    screen.blit(title_surface, (rect.left + pad, y))
    st["up"] = st["down"] = None
    if scrollable:                       # botones de subir / bajar
        side = max(int(40 * scale), title_surface.get_height() + int(8 * scale))
        for name, sign, slot in (("down", 1, 1), ("up", -1, 2)):
            b = pygame.Rect(0, 0, side, side)
            b.topright = (rect.right - pad - (slot - 1) * (side + int(8 * scale)), y - int(4 * scale))
            can = st["scroll"] < st["max"] if sign > 0 else st["scroll"] > 0
            rounded_rect(screen, SURFACE_ALT, b, int(10 * scale))
            rounded_rect(screen, GREEN if can else MUTED, b, int(10 * scale), max(1, int(2 * scale)))
            d = side // 5
            cx, cy = b.center
            pygame.draw.polygon(screen, WHITE if can else MUTED, [
                (cx - d, cy - sign * d // 2), (cx + d, cy - sign * d // 2),
                (cx, cy + sign * d // 2 + sign * d // 3)])
            st[name] = b
    y += title_surface.get_height() + int(14 * scale)

    gutter = int(16 * scale) if scrollable else 0
    view = pygame.Rect(rect.left + pad, y, panel_w - pad * 2, view_h)
    st["view"], st["rows"] = view, []
    previous_clip = screen.get_clip()
    screen.set_clip(view)
    row_w = view.w - gutter
    for index, (label, value, action, adjustable) in enumerate(rows):
        ry = view.top + index * (row_h + gap) - int(st["scroll"])
        if ry + row_h < view.top or ry > view.bottom:
            continue
        row = pygame.Rect(view.left, ry, row_w, row_h)
        st["rows"].append((index, row.copy(), row.clip(view)))
        is_sel = index == selected
        rounded_rect(screen, GREEN if is_sel else SURFACE_ALT, row, int(10 * scale))
        label_color = ON_ACCENT if is_sel else (WHITE if action is not None else MUTED)
        text = cached_text(body_font, label, label_color)
        screen.blit(text, (row.left + int(16 * scale), row.centery - text.get_height() // 2))
        if value:
            shown = f"<  {value}  >" if (adjustable and is_sel) else str(value)
            vs = cached_text(body_font, shown, ON_ACCENT if is_sel else FOCUS)
            screen.blit(vs, (row.right - int(16 * scale) - vs.get_width(),
                             row.centery - vs.get_height() // 2))
    if scrollable:                       # barra de desplazamiento
        track = pygame.Rect(view.right - int(8 * scale), view.top, int(6 * scale), view.h)
        pygame.draw.rect(screen, SURFACE_ALT, track, border_radius=int(3 * scale))
        thumb_h = max(int(30 * scale), int(view.h * view_h / content_h))
        thumb_y = track.top + int((track.h - thumb_h) * st["scroll"] / max(1.0, st["max"]))
        pygame.draw.rect(screen, GREEN, (track.left, thumb_y, track.w, thumb_h),
                         border_radius=int(3 * scale))
    screen.set_clip(previous_clip)
    screen.blit(footer, (rect.left + pad, view.bottom + int(10 * scale)))


def _tap_settings(self, pos, args, rects, cards, captured):
    st = _SET
    for name, sign in (("up", -1), ("down", 1)):
        button = st[name]
        if button is not None and button.inflate(12, 12).collidepoint(pos):
            settings_scroll_by(sign * st["page"])
            return []
    view = st["view"]
    if view is None or not view.collidepoint(pos):
        return []
    rows, current = args["rows"], args["selected"]
    found = None
    for index, full, clipped in st["rows"]:
        if clipped.collidepoint(pos):
            found = (index, full)
            break
    if found is None:
        return []
    index, full = found
    if index >= len(rows) or rows[index][2] is None:
        return []
    _label, value, _action, adjustable = rows[index]
    low, high = sorted((current, index))
    moves = sum(1 for i in range(low + 1, high + 1) if rows[i][2] is not None)
    out = self.steps(moves if index > current else -moves, pygame.K_UP, pygame.K_DOWN)
    if adjustable:
        s = args["scale"]
        text_w = args["fonts"]["notice_body"].size(f"<  {value}  >")[0]
        zone = max(text_w + int(40 * s), int(160 * s))
        left = full.right - zone
        if pos[0] >= left:
            code = pygame.K_LEFT if pos[0] < left + zone // 2 else pygame.K_RIGHT
            return out + [self.key(code)]
    return out + [self.key(pygame.K_RETURN)]


def _patch_overlay(cls):
    if getattr(cls, "_tutor_patched", False):
        return
    cls._tutor_patched = True
    cls.tap_settings = _tap_settings
    original_move, original_translate = cls.move, cls.translate

    def move(self, pointer, pos):
        drag = self.drag
        if drag and drag["id"] == pointer and _SET["scrollable"]:
            layer = self.top_layer()
            if layer is not None and layer[0] == "draw_settings":
                drag["time"] = time.monotonic()
                if drag["axis"] is None:
                    dx = pos[0] - drag["start"][0]
                    dy = pos[1] - drag["start"][1]
                    if max(abs(dx), abs(dy)) < max(18, 26 * self.scale):
                        return []
                    drag["axis"] = "x" if abs(dx) >= abs(dy) else "y"
                    drag["count"] = 0
                    drag["lasty"] = drag["start"][1]
                if drag["axis"] == "y":
                    last = drag.get("lasty", pos[1])
                    drag["lasty"] = pos[1]
                    settings_scroll_by(last - pos[1])      # el contenido sigue al dedo
                    drag["count"] = 1                      # no cuenta como "paso"
                    return []
        return original_move(self, pointer, pos)

    def translate(self, event):
        kind = event.type
        if getattr(self, "raw_mouse", False):
            out = _raw_translate(self, event)
            if out is not None:
                return out
        elif kind == pygame.MOUSEWHEEL:
            layer = self.top_layer()
            if layer is not None and layer[0] == "draw_settings" and _SET["scrollable"]:
                settings_scroll_by(-event.y * 60 * self.scale)
                return []
        return original_translate(self, event)

    cls.move, cls.translate = move, translate


def _raw_translate(self, event):
    """Mientras la tienda esta abierta: toques -> eventos de raton en coords logicas."""
    kind = event.type
    if kind in (pygame.FINGERDOWN, pygame.FINGERMOTION, pygame.FINGERUP):
        real = pygame.display.get_surface()
        if real is None:
            return []
        w, h = real.get_size()
        pos = self.to_logical(event.x * w, event.y * h)
        finger = getattr(event, "finger_id", 0)
        current = getattr(self, "_raw_finger", None)
        if kind == pygame.FINGERDOWN:
            if current is not None and current != finger:
                return []
            self._raw_finger, self._raw_last = finger, pos
            return [pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=pos, button=1, touch=False)]
        if finger != current:
            return []
        last = getattr(self, "_raw_last", pos)
        self._raw_last = pos
        if kind == pygame.FINGERMOTION:
            return [pygame.event.Event(pygame.MOUSEMOTION, pos=pos, buttons=(1, 0, 0),
                                       rel=(pos[0] - last[0], pos[1] - last[1]), touch=False)]
        self._raw_finger = None
        return [pygame.event.Event(pygame.MOUSEBUTTONUP, pos=pos, button=1, touch=False)]
    if kind in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP, pygame.MOUSEMOTION):
        if getattr(event, "touch", False):
            return []                       # copia del toque: ya llego como FINGER*
        data = dict(event.dict)
        data["pos"] = self.to_logical(*event.pos)
        return [pygame.event.Event(kind, data)]
    if kind == pygame.KEYDOWN and event.key == getattr(pygame, "K_AC_BACK", None):
        return [self.key(pygame.K_ESCAPE)]
    return None


# ==============================================================================
# INSTALACION (la llama touch_overlay.install justo despues de patch_platform)
# ==============================================================================
def install(g, overlay=None, overlay_cls=None):
    global _G, _OV
    _G, _OV = g, overlay

    # 1) Escala UI hasta 200 % (se modifica la lista en su sitio).
    scales = g.get("UI_SCALES")
    if isinstance(scales, list) and max(scales) < 2.0:
        scales[:] = UI_SCALES_V12

    # 2) Icono "tienda" teñido segun el tema activo.
    g["ICON_DRAWERS"]["tienda"] = _icon_tienda
    original_load = g["_load_custom_icon"]

    def _load_custom_icon(key, size):
        if key == "tienda":
            return _tinted_png(size)        # None -> usa ICON_DRAWERS["tienda"]
        return original_load(key, size)

    g["_load_custom_icon"] = _load_custom_icon

    # 3) Subtitulo "Juegos y Emuladores" en la tarjeta TutorStore.
    original_card = g["draw_cover_card"]

    def draw_cover_card(surface, rect, title, image, *args, **kwargs):
        if title == CARD_TITLE and not kwargs.get("tag"):
            kwargs["tag"] = CARD_SUBTITLE
        return original_card(surface, rect, title, image, *args, **kwargs)

    g["draw_cover_card"] = draw_cover_card

    # 4) Ajustes con scroll tactil.
    g["draw_settings"] = draw_settings

    # 5) Abrir TutorStore como si fuera una app: sin fundido de musica y sin hilo.
    original_preflight = g["preflight"]

    def preflight(item):
        global _SKIP_FADE
        if getattr(item, "kind", None) == KIND:
            _SKIP_FADE = True
            return None
        return original_preflight(item)

    g["preflight"] = preflight

    music = g.get("BackgroundMusic")
    if music is not None:
        original_fade = music.fade_out_for_app

        def fade_out_for_app(self, duration=1.0):
            global _SKIP_FADE
            if _SKIP_FADE:
                _SKIP_FADE = False
                return False
            return original_fade(self, duration)

        music.fade_out_for_app = fade_out_for_app

    original_factory = g["make_launch_factory"]

    def make_launch_factory(item):
        if getattr(item, "kind", None) == KIND:
            return (lambda: None), KIND
        return original_factory(item)

    g["make_launch_factory"] = make_launch_factory

    base = g["LaunchController"]

    class StoreLauncher(base):
        def launch(self, label, group, process_factory):
            if group == KIND:
                try:
                    run(g, _OV)
                except Exception as exc:
                    traceback.print_exc()
                    with self.lock:
                        self.state["error"] = "TutorStore: " + str(exc)
                return True
            return base.launch(self, label, group, process_factory)

    g["LaunchController"] = StoreLauncher

    # 6) URLs nativas en Android (tambien el respaldo de torbox360_mobile).
    g["_open_url_default"] = open_url

    # 7) Tactil: scroll en Ajustes + toques/arrastres crudos dentro de la tienda.
    if overlay_cls is not None:
        _patch_overlay(overlay_cls)


if __name__ == "__main__":          # vista previa en PC: python tutor_store.py
    pygame.init()
    pygame.display.set_mode((1280, 590), pygame.RESIZABLE)
    run()
    pygame.quit()
