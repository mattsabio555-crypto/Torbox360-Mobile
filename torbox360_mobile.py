# -*- coding: utf-8 -*-
"""Torbox360 Mobile v1.1 (base Torbox360 v5.6.2 - Tormer Edition)
Launcher basado en Pygame para Windows / MSYS2 y Android (python-for-android).
Conserva perfiles, ajustes, mandos, tarjetas, carátulas y gestión de procesos
heredados de v3.0; añade galería de juegos, YouTube TV, SFX y logros.
"""

from __future__ import annotations

import atexit
import ctypes
import hashlib
import io
import json
import math
import os
import queue
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import wave
import zlib
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional
from xml.sax.saxutils import escape as xml_escape

os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
import pygame


# -----------------------------------------------------------------------------
# RUTAS PORTABLES: todo cuelga de la carpeta donde está el programa, así que
# se puede descomprimir en cualquier lugar (otro disco, un pendrive, etc.).
# -----------------------------------------------------------------------------
def get_base_dir() -> Path:
    if getattr(sys, "frozen", False):
        # Ejecutable empaquetado (PyInstaller): carpeta del .exe, NO la carpeta
        # temporal de extracción (que es donde apuntaría __file__).
        return Path(sys.executable).resolve().parent
    # Script normal (python torbox360.py, también desde MSYS2): carpeta del .py.
    return Path(__file__).resolve().parent


def get_resource_dir() -> Path:
    """Recursos empaquetados con --add-data: sys._MEIPASS en --onefile, o la
    carpeta del .py en desarrollo. Los datos del usuario siguen en BASE_DIR."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass)
    return Path(__file__).resolve().parent


APP_VERSION = "1.7"

# Android (python-for-android / Buildozer / Termux) y modo de prueba movil en PC.
IS_ANDROID = (
    hasattr(sys, "getandroidapilevel")
    or "ANDROID_ARGUMENT" in os.environ
    or "ANDROID_ROOT" in os.environ
)
MOBILE_CANVAS = IS_ANDROID or os.environ.get("TORBOX_MOVIL") == "1"

BASE_DIR = get_base_dir()
RESOURCE_DIR = get_resource_dir()
# Ajustes y perfil: en Android viven en el almacenamiento privado de la app
# (ANDROID_PRIVATE), que sobrevive a las actualizaciones del .apk.
_private_dir = os.environ.get("ANDROID_PRIVATE")
DATA_DIR = Path(_private_dir) if (IS_ANDROID and _private_dir) else BASE_DIR
try:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
except OSError:
    DATA_DIR = BASE_DIR
APP_USER_MODEL_ID = "Torbox.Torbox360.Launcher.5"
LOGO_FILE = "torbox_orbe.png"
COVERS_DIR = BASE_DIR / "Covers"
GAMES_DIR = BASE_DIR / "Juegos"
ASSETS_DIR = BASE_DIR / "Assets"
EMULATORS_DIR = BASE_DIR / "Emuladores"
TOOLS_DIR = BASE_DIR / "Tools"
XENIA_DIR = EMULATORS_DIR / "Xenia"
XENIA_DASHBOARD_EXE = XENIA_DIR / "Xenia-Dashboard.exe"
# Emuladores para juegos .iso/.xex/.zar, por orden de preferencia.
XENIA_GAME_EXES = [XENIA_DIR / "xenia_canary.exe", XENIA_DIR / "xenia.exe"]
XENIA_IMAGE_NAMES = ["Xenia-Dashboard.exe", "xenia_canary.exe", "xenia.exe"]

CLOUD_URL = "https://www.xbox.com/play"   # Xbox Cloud Gaming
BROWSER_URL = "https://www.google.com"    # Tarjeta "Navegador"
YOUTUBE_TV_URL = "https://www.youtube.com/tv"
CLOUD_PROFILE = BASE_DIR / "CloudProfile"
BROWSER_PROFILE = BASE_DIR / "BrowserProfile"
YOUTUBE_PROFILE = BASE_DIR / "YouTubeTVProfile"
PROFILE_FILE = DATA_DIR / "perfil.json"
MUSIC_DIR = BASE_DIR / "Musica"
AMBIENT_MUSIC_FILE = MUSIC_DIR / "Torbox_NXE_Ambient.wav"
SOUNDS_DIR = BASE_DIR / "Sounds"
XENIA_CONTENT_DIR = XENIA_DIR / "content" / "0000000000000000"
INTRO_NAMES = ("intro.mp4", "intro.mkv", "intro.webm", "intro.mov", "intro.avi")
LOG_FILE = BASE_DIR / "torbox_error.log"

# Grupos de lanzamiento (para el botón Guía / ESC y la limpieza de procesos).
BROWSER_GROUPS = {"cloud", "browser", "youtube_tv"}
GUIDE_GROUPS = {"cloud", "browser", "youtube_tv", "xenia", "xenia_dashboard"}
# Tarjetas fijas del carrusel: Cloud, Xenia Dashboard y Navegador.
BUILTIN_CARDS = 4


def find_xenia_exe() -> Path:
    """Emulador para juegos: xenia_canary.exe y, si no está, xenia.exe."""
    for candidate in XENIA_GAME_EXES:
        if candidate.is_file():
            return candidate
    return XENIA_GAME_EXES[0]


# -----------------------------------------------------------------------------
# AJUSTES PERSISTENTES (torbox_settings.json junto al programa) Y USUARIOS.
# -----------------------------------------------------------------------------
SETTINGS_FILE = DATA_DIR / "torbox_settings.json"
DEFAULT_PROFILE = "Tormer360"
MAX_NAME_LEN = 16
MAX_PROFILES = 8
UI_SCALES = [0.8, 0.9, 1.0, 1.25, 1.5, 1.75, 2.0]
FPS_LIMITS = [30, 60, 120]
STICK_THRESHOLDS = {1: 0.88, 2: 0.80, 3: 0.70, 4: 0.60, 5: 0.50}
THEME_NAMES = ("xbox_dark", "xbox_360", "wii_clean", "spider_red")
THEME_LABELS = {
    "xbox_dark": "Xbox Dark",
    "xbox_360": "Xbox 360",
    "wii_clean": "Wii Clean",
    "spider_red": "Spider Red",
}
KB_ROWS = ["abcdefghij", "klmnopqrst", "uvwxyz0123", "456789-_.ñ"]
KB_SPECIAL = ["Mayús", "Espacio", "Borrar", "Aceptar"]
ONBOARDING_ACCENTS = [
    ("Xbox verde", (68, 214, 44)), ("Azul", (38, 150, 255)),
    ("Naranja", (255, 142, 45)), ("Violeta", (174, 105, 255)),
    ("Rojo", (235, 70, 80)), ("Turquesa", (40, 205, 190)),
]
AVATARS_DIR = BASE_DIR / "Avatares"
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
PICKER_ROWS = 7
SETTINGS_TITLES = {
    "main": "Ajustes", "user": "Usuario", "control": "Control",
    "screen": "Pantalla", "video": "Video", "audio": "Audio",
    "network": "Red",
}


def clean_name(text) -> str:
    """Nombre de usuario válido: sin espacios de más y con largo máximo."""
    return " ".join(str(text).split())[:MAX_NAME_LEN].strip()


def default_settings() -> dict:
    return {
        "profiles": [DEFAULT_PROFILE], "active": 0,
        "fullscreen": True, "ui_scale": 1.0,
        "show_fps": False, "debug_fps": False,
        "animated_bg": True, "fps_limit": 60,
        "show_intro": True,
        "first_run_completed": False,
        "theme": "xbox_dark",
        "sound_on": True, "volume": 100, "sfx_volume": 100,
        "music_enabled": True,
        "music_volume": 35, "stick_level": 3,
        "avatars": {},
        "cover_cache": {},
    }


def load_settings() -> dict:
    """Lee ajustes sin permitir que un JSON ausente/dañado cierre la aplicación."""
    data = default_settings()
    try:
        raw = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except Exception:
        return data
    if not isinstance(raw, dict):
        return data
    names = []
    entries = raw.get("profiles", [])
    for entry in entries if isinstance(entries, list) else []:
        name = clean_name(entry) if isinstance(entry, str) else ""
        if name and name.casefold() not in [n.casefold() for n in names]:
            names.append(name)
    if names:
        data["profiles"] = names[:MAX_PROFILES]

    def number(key, default, caster):
        try:
            return caster(raw.get(key, default))
        except (TypeError, ValueError):
            return default

    data["active"] = max(0, min(number("active", 0, int), len(data["profiles"]) - 1))
    for key in (
        "fullscreen", "show_fps", "debug_fps", "animated_bg", "sound_on",
        "music_enabled", "show_intro", "first_run_completed",
    ):
        if isinstance(raw.get(key), bool):
            data[key] = raw[key]
    theme_name = raw.get("theme", "xbox_dark")
    data["theme"] = theme_name if theme_name in THEME_NAMES else "xbox_dark"
    scale_value = number("ui_scale", 1.0, float)
    data["ui_scale"] = min(UI_SCALES, key=lambda v: abs(v - scale_value))
    fps_value = number("fps_limit", 60, int)
    data["fps_limit"] = fps_value if fps_value in FPS_LIMITS else 60
    legacy_volume = max(
        0, min(100, int(round(number("volume", 100, int) / 10.0)) * 10)
    )
    data["sfx_volume"] = max(
        0, min(100, int(round(number("sfx_volume", legacy_volume, int) / 5.0)) * 5)
    )
    data["volume"] = data["sfx_volume"]
    data["music_volume"] = max(
        0, min(100, int(round(number("music_volume", 35, int) / 5.0)) * 5)
    )
    data["stick_level"] = max(1, min(5, number("stick_level", 3, int)))
    avatars = raw.get("avatars", {})
    if isinstance(avatars, dict):
        data["avatars"] = {
            str(k): v for k, v in avatars.items()
            if str(k) in data["profiles"] and isinstance(v, str) and v
        }
    cover_cache = raw.get("cover_cache", {})
    if isinstance(cover_cache, dict):
        data["cover_cache"] = {
            str(key).casefold(): Path(filename).name
            for key, filename in cover_cache.items()
            if isinstance(key, str)
            and isinstance(filename, str)
            and Path(filename).name == filename
            and Path(filename).suffix.lower() in COVER_EXTENSIONS
        }
    # --- TORBOX v1.7: elementos agregados con la tarjeta "+" ---
    for _tbx_key, _tbx_type in (("custom_items", list), ("custom_emulators", dict)):
        _tbx_value = raw.get(_tbx_key)
        if isinstance(_tbx_value, _tbx_type):
            data[_tbx_key] = _tbx_value
    return data


def save_settings(settings: dict) -> bool:
    """Guarda los ajustes de forma atómica; el archivo es pequeño y local."""
    return _queue_json_write(SETTINGS_FILE, settings)


def _queue_json_write(path: Path, data: dict) -> bool:
    temporary = path.with_suffix(path.suffix + ".tmp")
    try:
        temporary.write_text(
            json.dumps(data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        temporary.replace(path)
        return True
    except Exception:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        return False


def compute_scale(surface, factor=1.0) -> float:
    width, height = surface.get_size()
    # En movil el diseno se mide contra un lienzo HD 1280x720: la interfaz queda
    # ~25 % mas grande (relativa a la pantalla) que con la referencia 1600x900.
    ref_w, ref_h = (1280.0, 720.0) if MOBILE_CANVAS else (1600.0, 900.0)
    base = max(0.65, min(min(width / ref_w, height / ref_h), 1.6))
    return max(0.5, min(base * factor, 2.0))


_AVATAR_CACHE: dict = {}


def circle_image(path, size, check_mtime=True):
    """Imagen recortada en cuadrado central y con máscara circular (o None si falla)."""
    cache_key = (str(path), size)
    cached = _AVATAR_CACHE.get(cache_key)
    if cached is not None and not check_mtime:
        return cached[1]
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return None
    if cached is not None and cached[0] == mtime:
        return cached[1]
    result = None
    try:
        image = pygame.image.load(str(path)).convert_alpha()
        width, height = image.get_size()
        side = min(width, height)
        if side > 0 and size > 0:
            square = image.subsurface(((width - side) // 2, (height - side) // 2, side, side)).copy()
            result = pygame.transform.smoothscale(square, (size, size))
            big_mask = pygame.Surface((size * 4, size * 4), pygame.SRCALPHA)
            pygame.draw.circle(big_mask, (255, 255, 255, 255), (size * 2, size * 2), size * 2)
            mask = pygame.transform.smoothscale(big_mask, (size, size))
            result.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
    except Exception:
        result = None
    if len(_AVATAR_CACHE) >= 128:
        _AVATAR_CACHE.pop(next(iter(_AVATAR_CACHE)))
    _AVATAR_CACHE[cache_key] = (mtime, result)
    return result


def list_image_candidates(limit=120):
    """Imágenes de Avatares, Descargas, Imágenes y Escritorio, las más nuevas primero."""
    home = Path.home()
    sources = [
        ("Avatares", AVATARS_DIR), ("Descargas", home / "Downloads"),
        ("Imágenes", home / "Pictures"), ("Escritorio", home / "Desktop"),
    ]
    found = []
    for label, folder in sources:
        try:
            for entry in folder.iterdir():
                if entry.is_file() and entry.suffix.lower() in IMAGE_EXTENSIONS:
                    found.append((entry.stat().st_mtime, label, entry))
        except OSError:
            continue
    found.sort(key=lambda item: item[0], reverse=True)
    return [(label, path) for _, label, path in found[:limit]]


def import_avatar(profile, path):
    """Copia la imagen a Avatares (si no está ahí) y devuelve el nombre de archivo."""
    AVATARS_DIR.mkdir(parents=True, exist_ok=True)
    if path.parent.resolve() == AVATARS_DIR.resolve():
        return path.name
    safe = "".join(c for c in profile if c.isalnum() or c in "-_") or "usuario"
    target = AVATARS_DIR / f"{safe}_{int(time.time())}{path.suffix.lower()}"
    shutil.copy2(str(path), str(target))
    return target.name


def ellipsize(font, text, max_width):
    if font.size(text)[0] <= max_width:
        return text
    while len(text) > 1 and font.size(text + "…")[0] > max_width:
        text = text[:-1]
    return text + "…"


# -----------------------------------------------------------------------------
# NAVEGADOR (Edge con respaldo a Chrome) Y UTILIDADES DE PROCESOS.
# -----------------------------------------------------------------------------
def _env_path(var: str, *parts: str) -> Optional[Path]:
    root = os.environ.get(var)
    return Path(root, *parts) if root else None


def _registry_app_path(exe_name: str) -> Optional[Path]:
    """Ruta registrada en 'App Paths' de Windows (instalaciones no estándar)."""
    if os.name != "nt":
        return None
    try:
        import winreg
        key_path = r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\\" + exe_name
        for hive in (winreg.HKEY_LOCAL_MACHINE, winreg.HKEY_CURRENT_USER):
            try:
                with winreg.OpenKey(hive, key_path) as key:
                    value, _ = winreg.QueryValueEx(key, "")
                    if value:
                        return Path(value)
            except OSError:
                continue
    except Exception:
        pass
    return None


def _registry_default_browser_path() -> Optional[Path]:
    """Obtiene el ejecutable asociado a HTTPS en Windows, si es Chromium."""
    if os.name != "nt":
        return None
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice",
        ) as key:
            prog_id, _ = winreg.QueryValueEx(key, "ProgId")
        if not isinstance(prog_id, str) or not prog_id.strip():
            return None
        command_key = rf"{prog_id.strip()}\shell\open\command"
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, command_key) as key:
            command, _ = winreg.QueryValueEx(key, "")
        if not isinstance(command, str):
            return None
        command = os.path.expandvars(command.strip())
        match = re.match(
            r'^\s*"([^"]+?\.exe)"|^\s*(.+?\.exe)(?:\s|$)',
            command,
            flags=re.IGNORECASE,
        )
        executable = (match.group(1) or match.group(2)) if match else None
        if not executable:
            return None
        path = Path(executable.strip())
        if path.name.casefold() == "firefox.exe" or not path.is_file():
            return None
        return path
    except (OSError, ImportError, ValueError):
        return None


def find_browser() -> Optional[Path]:
    """Edge, Chrome y luego el Chromium predeterminado configurado en Windows."""
    groups = [
        [
            _env_path("PROGRAMFILES(X86)", "Microsoft", "Edge", "Application", "msedge.exe"),
            _env_path("PROGRAMFILES", "Microsoft", "Edge", "Application", "msedge.exe"),
            _env_path("LOCALAPPDATA", "Microsoft", "Edge", "Application", "msedge.exe"),
            _registry_app_path("msedge.exe"),
            Path(shutil.which("msedge.exe") or "") if shutil.which("msedge.exe") else None,
            Path(shutil.which("msedge") or "") if shutil.which("msedge") else None,
        ],
        [
            _env_path("PROGRAMFILES", "Google", "Chrome", "Application", "chrome.exe"),
            _env_path("PROGRAMFILES(X86)", "Google", "Chrome", "Application", "chrome.exe"),
            _env_path("LOCALAPPDATA", "Google", "Chrome", "Application", "chrome.exe"),
            _registry_app_path("chrome.exe"),
            Path(shutil.which("chrome.exe") or "") if shutil.which("chrome.exe") else None,
            Path(shutil.which("chrome") or "") if shutil.which("chrome") else None,
        ],
    ]
    for group in groups:
        for candidate in group:
            try:
                if candidate is not None and candidate.is_file():
                    return candidate
            except OSError:
                continue
    return _registry_default_browser_path()


def browser_app_command(browser: Path, url: str, profile_dir: Path) -> list:
    """Chromium en modo aplicación y pantalla completa.

    El perfil propio (--user-data-dir) es clave: sin él, si el usuario ya tiene
    Edge abierto, el proceso que lanzamos le pasa la ventana al Edge existente y
    termina al instante; el launcher no podría seguirlo ni cerrarlo.
    """
    return [
        str(browser),
        f"--user-data-dir={profile_dir}",
        "--new-window",
        "--start-fullscreen",
        f"--app={url}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-session-crashed-bubble",
        "--hide-crash-restore-bubble",
    ]


_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def taskkill_pid(pid: int, wait: bool = False):
    """Cierra un proceso y todo su árbol de hijos."""
    if os.name != "nt" or not pid:
        return
    cmd = ["taskkill", "/F", "/PID", str(pid), "/T"]
    try:
        if wait:
            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           creationflags=_NO_WINDOW, timeout=6)
        else:
            subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             creationflags=_NO_WINDOW)
    except Exception:
        pass


def taskkill_image(name: str, wait: bool = False):
    if os.name != "nt":
        return
    cmd = ["taskkill", "/F", "/IM", name, "/T"]
    try:
        if wait:
            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           creationflags=_NO_WINDOW, timeout=6)
        else:
            subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                             creationflags=_NO_WINDOW)
    except Exception:
        pass


def kill_profile_orphans(profile_dir: Path):
    """Cierra restos de Edge/Chrome que sigan usando NUESTRO perfil.

    Solo toca procesos cuya línea de comandos contiene la ruta del perfil del
    launcher, así que nunca cierra las ventanas normales del usuario.
    """
    if os.name != "nt":
        return
    path = str(profile_dir).replace("'", "''")
    script = (
        "Get-CimInstance Win32_Process | Where-Object { "
        "($_.Name -eq 'msedge.exe' -or $_.Name -eq 'chrome.exe') -and $_.CommandLine "
        f"-and $_.CommandLine.Contains('{path}') }} | ForEach-Object {{ "
        "Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }"
    )
    try:
        subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=_NO_WINDOW, timeout=10,
        )
    except Exception:
        pass


def kill_xenia_stale():
    """Evita ventanas de Xenia duplicadas por una ejecución anterior."""
    for name in XENIA_IMAGE_NAMES:
        taskkill_image(name, wait=True)


class JobObject:
    """Job Object de Windows con KILL_ON_JOB_CLOSE.

    Todo proceso asignado muere automáticamente cuando el launcher termina, aunque
    se cierre de golpe. Así nunca quedan Xenia / Edge / Chrome huérfanos.
    """

    def __init__(self):
        self.handle = None
        self._kernel32 = None
        if os.name != "nt":
            return
        try:
            from ctypes import wintypes

            class IO_COUNTERS(ctypes.Structure):
                _fields_ = [(n, ctypes.c_ulonglong) for n in (
                    "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                    "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]

            class BASIC(ctypes.Structure):
                _fields_ = [
                    ("PerProcessUserTimeLimit", ctypes.c_int64),
                    ("PerJobUserTimeLimit", ctypes.c_int64),
                    ("LimitFlags", wintypes.DWORD),
                    ("MinimumWorkingSetSize", ctypes.c_size_t),
                    ("MaximumWorkingSetSize", ctypes.c_size_t),
                    ("ActiveProcessLimit", wintypes.DWORD),
                    ("Affinity", ctypes.c_size_t),
                    ("PriorityClass", wintypes.DWORD),
                    ("SchedulingClass", wintypes.DWORD),
                ]

            class EXTENDED(ctypes.Structure):
                _fields_ = [
                    ("BasicLimitInformation", BASIC),
                    ("IoInfo", IO_COUNTERS),
                    ("ProcessMemoryLimit", ctypes.c_size_t),
                    ("JobMemoryLimit", ctypes.c_size_t),
                    ("PeakProcessMemoryUsed", ctypes.c_size_t),
                    ("PeakJobMemoryUsed", ctypes.c_size_t),
                ]

            k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            k32.CreateJobObjectW.restype = wintypes.HANDLE
            k32.CreateJobObjectW.argtypes = [wintypes.LPVOID, wintypes.LPCWSTR]
            k32.SetInformationJobObject.restype = wintypes.BOOL
            k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD]
            k32.AssignProcessToJobObject.restype = wintypes.BOOL
            k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
            k32.CloseHandle.argtypes = [wintypes.HANDLE]

            handle = k32.CreateJobObjectW(None, None)
            if not handle:
                return
            info = EXTENDED()
            info.BasicLimitInformation.LimitFlags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            ok = k32.SetInformationJobObject(handle, 9, ctypes.byref(info), ctypes.sizeof(info))
            if not ok:
                k32.CloseHandle(handle)
                return
            self.handle = handle
            self._kernel32 = k32
        except Exception:
            self.handle = None

    def assign(self, process) -> bool:
        if not self.handle or self._kernel32 is None or process is None:
            return False
        try:
            return bool(self._kernel32.AssignProcessToJobObject(self.handle, int(process._handle)))
        except Exception:
            return False

    def close(self):
        """Cerrar el handle mata todos los procesos que sigan dentro del job."""
        if self.handle and self._kernel32 is not None:
            try:
                self._kernel32.CloseHandle(self.handle)
            except Exception:
                pass
        self.handle = None


THEME_PALETTES = {
    "xbox_dark": {
        "bg": (15, 21, 26), "topo": (32, 42, 50),
        "accent": (68, 214, 44), "accent_dark": (20, 112, 31),
        "emerald": (16, 124, 16), "error": (220, 76, 76),
        "text": (241, 245, 248), "muted": (160, 173, 181),
        "surface": (11, 17, 21), "surface_alt": (24, 33, 40),
        "on_accent": (10, 16, 12), "focus": (190, 205, 211),
        "tag_bg": (242, 245, 245), "tag_text": (18, 24, 28),
        "cover_start": (12, 70, 31), "cover_end": (20, 145, 37),
        "amber": (255, 176, 32), "shade_alpha": 175,
    },
    "xbox_360": {
        "bg": (78, 88, 96), "topo": (111, 124, 132),
        "accent": (104, 180, 53), "accent_dark": (39, 111, 42),
        "emerald": (24, 115, 43), "error": (190, 48, 55),
        "text": (27, 38, 45), "muted": (45, 60, 68),
        "surface": (235, 239, 239), "surface_alt": (211, 220, 222),
        "on_accent": (12, 29, 15), "focus": (36, 50, 58),
        "tag_bg": (250, 252, 251), "tag_text": (24, 38, 44),
        "cover_start": (39, 111, 42), "cover_end": (119, 190, 62),
        "amber": (164, 93, 12), "shade_alpha": 92,
    },
    "wii_clean": {
        "bg": (229, 244, 250), "topo": (185, 218, 234),
        "accent": (0, 119, 190), "accent_dark": (0, 79, 132),
        "emerald": (0, 91, 150), "error": (190, 48, 55),
        "text": (22, 43, 57), "muted": (42, 68, 84),
        "surface": (250, 253, 255), "surface_alt": (218, 237, 247),
        "on_accent": (255, 255, 255), "focus": (35, 62, 80),
        "tag_bg": (255, 255, 255), "tag_text": (22, 43, 57),
        "cover_start": (0, 97, 157), "cover_end": (45, 166, 218),
        "amber": (150, 88, 10), "shade_alpha": 82,
    },
    "spider_red": {
        "bg": (8, 15, 37), "topo": (24, 38, 70),
        "accent": (226, 42, 59), "accent_dark": (141, 18, 39),
        "emerald": (178, 27, 47), "error": (255, 92, 96),
        "text": (242, 245, 250), "muted": (163, 177, 201),
        "surface": (11, 19, 43), "surface_alt": (24, 35, 64),
        "on_accent": (255, 255, 255), "focus": (181, 196, 220),
        "tag_bg": (242, 245, 250), "tag_text": (15, 23, 45),
        "cover_start": (89, 15, 42), "cover_end": (192, 34, 54),
        "amber": (255, 184, 67), "shade_alpha": 175,
    },
}

ACTIVE_THEME = "xbox_dark"
LIGHT_THEME = False
BG = (15, 21, 26)
TOPO = (32, 42, 50)
GREEN = (68, 214, 44)
GREEN_DARK = (20, 112, 31)
EMERALD = (16, 124, 16)
ERROR_RED = (220, 76, 76)
WHITE = (241, 245, 248)
MUTED = (160, 173, 181)
AMBER = (255, 176, 32)
SURFACE = (11, 17, 21)
SURFACE_ALT = (24, 33, 40)
ON_ACCENT = (10, 16, 12)
FOCUS = (190, 205, 211)
TAG_BG = (242, 245, 245)
TAG_TEXT = (18, 24, 28)
COVER_START = (12, 70, 31)
COVER_END = (20, 145, 37)
SHADE_ALPHA = 175
PROFILE_ACCENT = GREEN

FPS = 60
TOAST_SECONDS = 2.5
COVER_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
GAME_EXTENSIONS = {".iso", ".xex", ".zar", ".exe", ".lnk", ".bat"}


@dataclass
class MenuItem:
    title: str
    kind: str
    target: Optional[Path] = None
    cover_key: Optional[str] = None


# Emuladores de Android que se lanzan con su paquete (el primero instalado gana).
ANDROID_EMULATORS = {
    "dolphin": {
        "title": "Dolphin Emulator",
        "packages": ("org.dolphinemu.dolphinemu",),
    },
    "nethersx2": {
        "title": "NetherSX2",
        "packages": ("xyz.aethersx2.android",),
    },
    "ppsspp": {
        "title": "PPSSPP Gold",
        "packages": ("org.ppsspp.ppssppgold", "org.ppsspp.ppsspp"),
    },
}
EMULATOR_DOWNLOAD_SITE = "TUTORJECTS.net"


def builtin_items() -> list:
    """Tarjetas fijas del carrusel segun la plataforma."""
    cloud = MenuItem("Xbox Cloud Gaming", "cloud", cover_key="xcloud")
    browser = MenuItem("Navegador", "browser", cover_key="browser")
    if IS_ANDROID:
        emulators = [
            MenuItem(info["title"], "android_app", cover_key=key)
            for key, info in ANDROID_EMULATORS.items()
        ]
        return [cloud, *emulators, browser]
    return [
        cloud,
        MenuItem("Xenia Dashboard 360", "xenia_dashboard", cover_key="xenia"),
        browser,
    ]


BUILTIN_CARDS = len(builtin_items())


# -----------------------------------------------------------------------------
# AUDIO PROCEDURAL: crea WAV en memoria; no necesita archivos externos.
# -----------------------------------------------------------------------------
def build_wav_bytes(
    frequencies: list[tuple[float, float]],
    duration: float,
    volume: float = 0.35,
    sample_rate: int = 22050,
    attack: float = 0.04,
    release: float = 0.28,
    sweep: float = 0.0,
) -> bytes:
    frame_count = max(1, int(sample_rate * duration))
    raw = io.BytesIO()
    with wave.open(raw, "wb") as wav_file:
        wav_file.setnchannels(1)
        wav_file.setsampwidth(2)
        wav_file.setframerate(sample_rate)
        frames = bytearray()
        for index in range(frame_count):
            t = index / sample_rate
            progress = index / max(1, frame_count - 1)
            if attack > 0 and t < attack:
                envelope = t / attack
            else:
                envelope = 1.0
            if release > 0 and t > duration - release:
                envelope *= max(0.0, (duration - t) / release)

            value = 0.0
            for freq, amplitude in frequencies:
                current_freq = freq + (sweep * progress)
                value += math.sin(2.0 * math.pi * current_freq * t) * amplitude
            value = value / max(1.0, sum(abs(a) for _, a in frequencies))
            value *= envelope * volume
            sample = int(max(-1.0, min(1.0, value)) * 32767)
            frames.extend(struct.pack("<h", sample))
        wav_file.writeframes(frames)
    return raw.getvalue()


def make_sound(frequencies, duration, volume=0.3, attack=0.02, release=0.15, sweep=0.0):
    """Crea un efecto corto en memoria; nunca falla el arranque si no hay mixer."""
    try:
        data = build_wav_bytes(
            frequencies, duration, volume=volume, attack=attack,
            release=release, sweep=sweep
        )
        return pygame.mixer.Sound(file=io.BytesIO(data))
    except Exception:
        return None


def load_console_sound(name, frequencies, duration, volume=0.22,
                       attack=0.015, release=0.16, sweep=0.0):
    """Prioriza Sounds/<name>.wav|ogg; sintetiza un fallback en memoria."""
    for extension in (".wav", ".ogg"):
        candidate = SOUNDS_DIR / (name + extension)
        try:
            if candidate.is_file():
                return pygame.mixer.Sound(str(candidate))
        except Exception:
            continue
    return make_sound(
        frequencies, duration, volume=volume, attack=attack,
        release=release, sweep=sweep,
    )


ACHIEVEMENTS = {
    "first_start": ("Primer inicio", 10),
    "xbox360_game": ("Una partida de Xbox 360", 25),
    "cloud_gaming": ("Jugando en la nube", 20),
    "game_library": ("Explorador de biblioteca", 15),
    "youtube_tv": ("YouTube TV", 15),
}


def load_profile_data() -> dict:
    """Lee Gamerscore y logros por perfil; recupera valores seguros ante JSON inválido."""
    try:
        raw = json.loads(PROFILE_FILE.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return {"profiles": {}, "primer_inicio": True}
        profiles = raw.get("profiles", {})
        if not isinstance(profiles, dict):
            profiles = {}
        cleaned = {}
        for name, entry in profiles.items():
            if not isinstance(name, str) or not isinstance(entry, dict):
                continue
            try:
                score = max(0, int(entry.get("gamerscore", 0)))
            except Exception:
                score = 0
            unlocked = entry.get("unlocked", [])
            if not isinstance(unlocked, list):
                unlocked = []
            cleaned[name] = {
                "gamerscore": score,
                "unlocked": [key for key in unlocked if isinstance(key, str) and key in ACHIEVEMENTS],
            }
        accent = raw.get("accent")
        if not (
            isinstance(accent, list) and len(accent) == 3
            and all(isinstance(value, int) and 0 <= value <= 255 for value in accent)
        ):
            accent = None
        return {
            "profiles": cleaned,
            "primer_inicio": raw.get("primer_inicio") is True,
            "accent": accent,
        }
    except Exception:
        return {"profiles": {}, "primer_inicio": True}


def save_profile_data(data: dict) -> bool:
    """Encola el perfil; json/archivo se persisten fuera del hilo de Pygame."""
    return _queue_json_write(PROFILE_FILE, data)


def profile_gamerscore(data: dict, user_name: str) -> int:
    try:
        return int(data.get("profiles", {}).get(user_name, {}).get("gamerscore", 0))
    except Exception:
        return 0


def unlock_profile_achievement(data: dict, user_name: str, key: str):
    """Desbloquea una sola vez por usuario. Devuelve (título, puntos) o None."""
    if key not in ACHIEVEMENTS:
        return None
    profiles = data.setdefault("profiles", {})
    entry = profiles.setdefault(user_name, {"gamerscore": 0, "unlocked": []})
    unlocked = entry.setdefault("unlocked", [])
    if key in unlocked:
        return None
    title, points = ACHIEVEMENTS[key]
    unlocked.append(key)
    entry["gamerscore"] = max(0, int(entry.get("gamerscore", 0))) + points
    save_profile_data(data)
    return title, points


class BackgroundMusic:
    """Reproductor secuencial; escaneo y generación no bloquean Pygame."""

    EXTENSIONS = {".mp3", ".ogg", ".wav"}
    SAMPLE_RATE = 22050
    DURATION = 20
    CHORDS = (
        (130.81, 164.81, 196.00, 261.63),
        (110.00, 130.81, 164.81, 220.00),
        (87.31, 110.00, 130.81, 174.61),
        (98.00, 123.47, 146.83, 196.00),
    )

    def __init__(self, volume, enabled=True):
        self.volume = max(0.0, min(1.0, float(volume)))
        self.enabled = bool(enabled)
        self.tracks = []
        self.index = 0
        self.error = ""
        self.scan_done = False
        self._stop = threading.Event()
        self._library_ready = threading.Event()
        self._prepared_tracks = []
        self._load_requests = queue.Queue()
        self._load_results = queue.Queue()
        self._load_id = 0
        self._pending_fade = False
        self._audio_stream = None
        self.generator_path = MUSIC_DIR / ".Torbox_NXE_Ambient.wav.tmp"
        self.generated = False
        self.paused_by_user = False
        self.paused_by_app = False
        self.app_active = False
        self.transitioning_out = False
        self.fadeout_deadline = None
        self.ramp_started = None
        self.ramp_from = 0.0
        self.ready = False
        self._load_worker = threading.Thread(
            target=self._load_worker_loop, name="Torbox-MusicLoader", daemon=True,
        )
        self._prepare_worker = threading.Thread(
            target=self._prepare_library, name="Torbox-MusicScanner", daemon=True,
        )
        self._load_worker.start()
        self._prepare_worker.start()

    @property
    def title(self):
        if self.tracks:
            return self.tracks[self.index].stem
        if not self.scan_done:
            return "Preparando música ambiental..."
        if self.error:
            return "No se pudo acceder a la carpeta Musica"
        return "Coloca archivos .mp3/.ogg en la carpeta Musica"

    def _prepare_library(self):
        tracks = []
        has_entries = False
        try:
            MUSIC_DIR.mkdir(parents=True, exist_ok=True)
            with os.scandir(MUSIC_DIR) as entries:
                for entry in entries:
                    has_entries = True
                    if (
                        entry.is_file()
                        and Path(entry.name).suffix.lower() in self.EXTENSIONS
                    ):
                        tracks.append(MUSIC_DIR / entry.name)
            tracks.sort(key=lambda path: path.name.casefold())
            if not tracks and not has_entries and not AMBIENT_MUSIC_FILE.exists():
                self._generate_ambient_file()
                self.generated = AMBIENT_MUSIC_FILE.is_file()
                if self.generated:
                    tracks.append(AMBIENT_MUSIC_FILE)
        except (OSError, wave.Error) as exc:
            self.error = str(exc)
        self._prepared_tracks = tracks
        self._library_ready.set()

    def _generate_ambient_file(self):
        total = self.SAMPLE_RATE * self.DURATION
        chord_span = self.SAMPLE_RATE * 5
        self.generator_path.unlink(missing_ok=True)
        try:
            with wave.open(str(self.generator_path), "wb") as output:
                output.setnchannels(1)
                output.setsampwidth(2)
                output.setframerate(self.SAMPLE_RATE)
                for start in range(0, total, 4096):
                    if self._stop.is_set():
                        break
                    end = min(total, start + 4096)
                    samples = []
                    for sample_index in range(start, end):
                        t = sample_index / self.SAMPLE_RATE
                        chord_pos = (sample_index % chord_span) / chord_span
                        chord_index = (sample_index // chord_span) % len(self.CHORDS)
                        next_index = (chord_index + 1) % len(self.CHORDS)
                        blend = max(0.0, min(1.0, (chord_pos - 0.86) / 0.14))
                        envelope = min(1.0, t / 1.5, (self.DURATION - t) / 1.5)
                        value = 0.0
                        for note_index in range(4):
                            first = self.CHORDS[chord_index][note_index]
                            second = self.CHORDS[next_index][note_index]
                            frequency = first + (second - first) * blend
                            value += math.sin(2.0 * math.pi * frequency * t) * (
                                0.18 / (note_index + 1)
                            )
                            value += math.sin(
                                2.0 * math.pi * frequency * 2.0 * t
                            ) * 0.025
                        sample = int(
                            max(-1.0, min(1.0, value * envelope * 0.16)) * 32767
                        )
                        samples.append(sample)
                    output.writeframesraw(
                        struct.pack("<" + "h" * len(samples), *samples)
                    )
            if self._stop.is_set():
                self.generator_path.unlink(missing_ok=True)
            else:
                self.generator_path.replace(AMBIENT_MUSIC_FILE)
        except (OSError, wave.Error) as exc:
            self.error = str(exc)
            try:
                self.generator_path.unlink(missing_ok=True)
            except OSError:
                pass

    def _load_worker_loop(self):
        max_bytes = 64 * 1024 * 1024
        while not self._stop.is_set():
            request = self._load_requests.get()
            if request is None:
                return
            while True:
                try:
                    request = self._load_requests.get_nowait()
                except queue.Empty:
                    break
                if request is None:
                    return
            request_id, path = request
            try:
                with open(path, "rb") as audio_file:
                    audio_data = audio_file.read(max_bytes + 1)
                if len(audio_data) > max_bytes:
                    self._load_results.put(
                        (request_id, None, "El archivo supera el límite de 64 MB.")
                    )
                elif not audio_data:
                    self._load_results.put((request_id, None, "El archivo está vacío."))
                else:
                    self._load_results.put((request_id, audio_data, ""))
            except OSError as exc:
                self._load_results.put((request_id, None, str(exc)))

    def set_volume(self, value):
        self.volume = max(0.0, min(1.0, int(value) / 100.0))
        if self.enabled and pygame.mixer.get_init() and not self.app_active:
            try:
                pygame.mixer.music.set_volume(self.volume)
            except pygame.error:
                pass

    def set_enabled(self, enabled):
        enabled = bool(enabled)
        if enabled == self.enabled:
            return
        self.enabled = enabled
        self.transitioning_out = False
        self.fadeout_deadline = None
        self.ramp_started = None
        self.paused_by_app = False
        self.paused_by_user = False
        if not pygame.mixer.get_init():
            return
        try:
            if not enabled:
                self._load_id += 1
                pygame.mixer.music.stop()
                self.ready = False
            elif not self.app_active:
                self._load_current(fade=True)
        except pygame.error:
            self.ready = False

    def _load_current(self, fade=False):
        if not self.enabled or not self.tracks or not pygame.mixer.get_init():
            return
        self._load_id += 1
        self._pending_fade = bool(fade)
        self.ready = False
        self.paused_by_user = False
        self.ramp_started = None
        self._load_requests.put((self._load_id, self.tracks[self.index]))

    def previous(self):
        if self.tracks:
            self.index = (self.index - 1) % len(self.tracks)
            self._load_current()

    def next(self):
        if self.tracks:
            self.index = (self.index + 1) % len(self.tracks)
            self._load_current()

    def toggle(self):
        if not self.enabled or not self.tracks or not pygame.mixer.get_init():
            return
        if self.app_active or self.transitioning_out:
            return
        if self.paused_by_user:
            try:
                pygame.mixer.music.set_volume(0.0)
                pygame.mixer.music.unpause()
                self.paused_by_user = False
                self.ramp_started = time.monotonic()
            except pygame.error:
                self._load_current(fade=True)
        elif self.ready:
            try:
                pygame.mixer.music.pause()
                self.paused_by_user = True
            except pygame.error:
                self._load_current()
        else:
            self._load_current(fade=True)

    def fade_out_for_app(self, duration=1.0):
        if (
            not self.enabled or self.paused_by_user or self.app_active
            or self.transitioning_out or not self.ready
            or not pygame.mixer.get_init()
        ):
            return False
        try:
            if not pygame.mixer.music.get_busy():
                return False
            self.transitioning_out = True
            self.fadeout_deadline = time.monotonic() + duration
            pygame.mixer.music.fadeout(max(1, int(duration * 1000)))
            return True
        except pygame.error:
            self.transitioning_out = False
            self.fadeout_deadline = None
            return False

    def cancel_transition(self):
        self.transitioning_out = False
        self.fadeout_deadline = None
        if self.enabled and not self.app_active and not self.paused_by_user:
            self._load_current(fade=True)

    def pause_for_app(self):
        if self.app_active:
            return
        self.app_active = True
        if self.transitioning_out:
            self.paused_by_app = True
            return
        if self.paused_by_user:
            return
        try:
            if self.ready and pygame.mixer.music.get_busy():
                pygame.mixer.music.pause()
                self.paused_by_app = True
        except pygame.error:
            pass

    def resume_from_app(self):
        if not self.app_active:
            return
        self.app_active = False
        should_resume = (
            self.enabled and not self.paused_by_user
            and (
                self.paused_by_app or self.transitioning_out
                or (not self.ready and bool(self.tracks))
            )
        )
        self.paused_by_app = False
        self.transitioning_out = False
        self.fadeout_deadline = None
        if not should_resume:
            return
        self._load_current(fade=True)

    def tick(self):
        if self._library_ready.is_set() and not self.scan_done:
            self.tracks = self._prepared_tracks
            self.scan_done = True
            if self.tracks and self.enabled:
                self._load_current(fade=True)
        while True:
            try:
                request_id, audio_data, error = self._load_results.get_nowait()
            except queue.Empty:
                break
            if request_id != self._load_id:
                continue
            if error or audio_data is None:
                self.error = error or "No se pudo leer la pista de música."
                self.ready = False
                continue
            try:
                track = self.tracks[self.index]
                audio_stream = io.BytesIO(audio_data)
                pygame.mixer.music.load(
                    audio_stream, track.suffix.lower(),
                )
                self._audio_stream = audio_stream
                pygame.mixer.music.set_volume(
                    0.0 if self._pending_fade else self.volume
                )
                pygame.mixer.music.play()
                self.ready = True
                self.error = ""
                if self.app_active:
                    pygame.mixer.music.pause()
                    self.paused_by_app = True
                if self._pending_fade:
                    self.ramp_from = 0.0
                    self.ramp_started = time.monotonic()
            except (pygame.error, OSError, ValueError) as exc:
                self.error = str(exc)
                self.ready = False
            finally:
                del audio_data
        if (
            self.ready and self.enabled and not self.app_active
            and not self.paused_by_user and not self.transitioning_out
            and pygame.mixer.get_init()
        ):
            try:
                if not pygame.mixer.music.get_busy():
                    self.next()
            except pygame.error:
                pass
        if self.ramp_started is not None and not self.app_active:
            progress = min(1.0, (time.monotonic() - self.ramp_started) / 0.8)
            try:
                pygame.mixer.music.set_volume(self.volume * progress)
            except pygame.error:
                pass
            if progress >= 1.0:
                self.ramp_started = None

    def close(self):
        self._stop.set()
        self._load_id += 1
        self._load_requests.put(None)


# -----------------------------------------------------------------------------
# ESCANEO DE JUEGOS Y CARÁTULAS.
# -----------------------------------------------------------------------------
def _is_title_id(value: str) -> bool:
    value = str(value).strip()
    return len(value) == 8 and all(ch in "0123456789abcdefABCDEF" for ch in value)


def _game_display_name_and_cover(path: Path, root: Path):
    """Devuelve un nombre legible y clave de carátula (nombre o Title ID)."""
    stem = path.stem
    parent_name = path.parent.name
    title_id = None
    try:
        relative_parts = path.relative_to(root).parts
    except Exception:
        relative_parts = path.parts
    for part in relative_parts:
        if _is_title_id(part):
            title_id = part.upper()
            break
    if stem.casefold() in {"default", "default_game", "game"} and parent_name:
        display = parent_name
    else:
        display = stem
    if title_id:
        cover_key = title_id
        if display.casefold() in {"default", "default_game", "game", "000d0000"}:
            display = title_id
    else:
        cover_key = display
    return display, cover_key


def _walk_game_files(root: Path):
    """Escaneo tolerante: una carpeta inaccesible no interrumpe el resto."""
    if not root.is_dir():
        return []
    found = []
    skip_dirs = {"cache", "shadercache", "logs", "temp", "temporary"}
    for current, dirs, files in os.walk(root, topdown=True, onerror=lambda _exc: None):
        dirs[:] = [d for d in dirs if d.casefold() not in skip_dirs]
        for filename in files:
            path = Path(current) / filename
            if path.suffix.lower() in GAME_EXTENSIONS:
                found.append(path)
    return found


def scan_games() -> list[MenuItem]:
    """Tarjetas fijas + archivos lanzables de Juegos y Xenia/content."""
    items = [
        MenuItem("Xbox Cloud Gaming", "cloud", cover_key="xcloud"),
        MenuItem("Xenia Dashboard 360", "xenia_dashboard", cover_key="xenia"),
        MenuItem("Navegador", "browser", cover_key="browser"),
        MenuItem("TutorStore", "tutor_store", cover_key="tienda"),
        MenuItem("Agregar", "tbx_add", cover_key="tbx_add"),  # TORBOX v1.7
    ]
    game_files = _walk_game_files(GAMES_DIR)
    xenia_files = _walk_game_files(XENIA_CONTENT_DIR)
    found = game_files + xenia_files

    unique = {}
    for path in found:
        try:
            key = str(path.resolve()).casefold()
        except Exception:
            key = str(path).casefold()
        unique.setdefault(key, path)

    sorted_files = sorted(unique.values(), key=lambda p: (p.stem.casefold(), str(p).casefold()))
    xenia_file_parents = set()
    for path in xenia_files:
        try:
            relative = path.resolve().relative_to(XENIA_CONTENT_DIR.resolve())
            if relative.parts:
                xenia_file_parents.add(relative.parts[0].casefold())
        except Exception:
            pass

    for path in sorted_files:
        suffix = path.suffix.lower()
        is_xenia_path = False
        try:
            path.resolve().relative_to(XENIA_CONTENT_DIR.resolve())
            is_xenia_path = True
        except Exception:
            pass
        if suffix in {".iso", ".xex", ".zar"} or is_xenia_path:
            kind = "xenia_game"
        else:
            kind = "native_game"
        root = XENIA_CONTENT_DIR if is_xenia_path else GAMES_DIR
        display, cover_key = _game_display_name_and_cover(path, root)
        items.append(MenuItem(display, kind, path, cover_key))

    # Algunos dumps de Content solo contienen carpetas de paquete (p. ej. ID/00007000)
    # y no exponen un .xex en el árbol. También se ofrecen como destino a Xenia.
    try:
        for title_dir in sorted(XENIA_CONTENT_DIR.iterdir(), key=lambda p: p.name.casefold()):
            if not title_dir.is_dir() or not _is_title_id(title_dir.name):
                continue
            if title_dir.name.casefold() in xenia_file_parents:
                continue  # ya hay un archivo lanzable detectado dentro de ese Title ID
            items.append(MenuItem(title_dir.name.upper(), "xenia_game", title_dir,
                                  title_dir.name.upper()))
    except (OSError, PermissionError):
        pass
    # --- TORBOX v1.7 ---
    return globals().get("_tbx_emu_extend", lambda _items: _items)(items)


def index_covers() -> dict[str, Path]:
    result: dict[str, Path] = {}
    if not COVERS_DIR.exists():
        return result
    try:
        for path in COVERS_DIR.iterdir():
            if path.is_file() and path.suffix.lower() in COVER_EXTENSIONS:
                result.setdefault(path.stem.casefold(), path)
    except (OSError, PermissionError):
        pass
    return result


def _cover_lookup_key(value) -> str:
    return "".join(char for char in str(value).casefold() if char.isalnum())


def _png_chunk(kind: bytes, data: bytes) -> bytes:
    return (
        struct.pack(">I", len(data)) + kind + data
        + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    )


def _write_generated_cover(path: Path, title: str) -> None:
    """Escribe una carátula PNG abstracta sin Pygame ni librerías adicionales."""
    width, height = 360, 480
    digest = hashlib.sha256(title.casefold().encode("utf-8", errors="replace")).digest()
    accent = (55 + digest[0] % 80, 145 + digest[1] % 90, 45 + digest[2] % 55)
    pixels = bytearray()
    center_x, center_y = width // 2, int(height * 0.39)
    outer_radius, inner_radius = 104, 91
    for y in range(height):
        pixels.append(0)
        vertical = y / max(1, height - 1)
        base = (
            int(8 + 8 * vertical),
            int(15 + 13 * vertical),
            int(23 + 16 * vertical),
        )
        dy = y - center_y
        for x in range(width):
            dx = x - center_x
            distance_sq = dx * dx + dy * dy
            if inner_radius * inner_radius <= distance_sq <= outer_radius * outer_radius:
                color = accent
            elif distance_sq < inner_radius * inner_radius:
                glow = max(0.0, 1.0 - distance_sq / (inner_radius * inner_radius))
                color = tuple(int(base[i] + accent[i] * glow * 0.30) for i in range(3))
            elif abs(x - center_x) < 2 and int(height * 0.69) < y < int(height * 0.88):
                color = tuple(int(component * 0.8) for component in accent)
            else:
                color = base
            pixels.extend(color)
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", header)
        + _png_chunk(b"IDAT", zlib.compress(bytes(pixels), 6))
        + _png_chunk(b"IEND", b"")
    )
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_bytes(png)
    temporary.replace(path)


class CoverArtManager:
    """Escanea y obtiene carátulas en un único worker, sin tocar superficies Pygame."""

    MAX_IMAGE_BYTES = 8 * 1024 * 1024
    API_URL = "https://en.wikipedia.org/w/api.php"
    IMAGE_HOST = "upload.wikimedia.org"
    USER_AGENT = "Torbox360/5.0 (game cover lookup)"

    def __init__(self, cache=None):
        self.cache = {
            str(key).casefold(): Path(filename).name
            for key, filename in (cache or {}).items()
            if isinstance(key, str) and isinstance(filename, str)
            and Path(filename).name == filename
            and Path(filename).suffix.lower() in COVER_EXTENSIONS
        }
        self.requests = queue.Queue()
        self.events = queue.Queue()
        self.worker = threading.Thread(
            target=self._worker_loop, name="Torbox-CoverScanner", daemon=True,
        )
        self.worker.start()

    def request_scan(self, items, manual_cover_keys=(), refresh=False):
        self.requests.put((
            bool(refresh), list(items),
            {str(key).casefold() for key in manual_cover_keys},
        ))

    def request_image(self, key, path):
        self.requests.put(("image", str(key).casefold(), str(path)))

    @staticmethod
    def _item_names(item):
        names = [item.cover_key, item.title]
        if item.target is not None:
            names.extend((item.target.stem, item.target.parent.name))
        return [str(name) for name in names if name]

    def _has_manual_cover(self, item, manual_cover_keys):
        exact = {name.casefold() for name in self._item_names(item)}
        normalized = {_cover_lookup_key(name) for name in exact}
        for key in manual_cover_keys:
            if key in exact or _cover_lookup_key(key) in normalized:
                return True
        return False

    def _find_wikipedia_image(self, title):
        query = urllib.parse.urlencode({
            "action": "query", "generator": "search",
            "gsrsearch": f"{title} video game", "gsrnamespace": 0,
            "gsrlimit": 5, "prop": "pageimages", "piprop": "thumbnail",
            "pithumbsize": 640, "format": "json",
        })
        request = urllib.request.Request(
            f"{self.API_URL}?{query}",
            headers={"User-Agent": self.USER_AGENT, "Accept": "application/json"},
        )
        with urllib.request.urlopen(request, timeout=6) as response:
            payload = json.loads(response.read(1024 * 1024).decode("utf-8"))
        pages = payload.get("query", {}).get("pages", {})
        if isinstance(pages, dict):
            candidates = sorted(pages.values(), key=lambda page: page.get("index", 999))
        elif isinstance(pages, list):
            candidates = pages
        else:
            candidates = []
        for page in candidates:
            image_url = page.get("thumbnail", {}).get("source")
            if not image_url:
                continue
            parsed = urllib.parse.urlsplit(image_url)
            if parsed.scheme != "https" or parsed.hostname != self.IMAGE_HOST:
                continue
            suffix = Path(parsed.path).suffix.lower()
            if suffix not in {".jpg", ".jpeg", ".png", ".webp"}:
                continue
            image_request = urllib.request.Request(
                image_url, headers={"User-Agent": self.USER_AGENT},
            )
            with urllib.request.urlopen(image_request, timeout=8) as response:
                image = response.read(self.MAX_IMAGE_BYTES + 1)
            if len(image) > self.MAX_IMAGE_BYTES:
                continue
            valid = (
                (suffix in {".jpg", ".jpeg"} and image.startswith(b"\xff\xd8"))
                or (suffix == ".png" and image.startswith(b"\x89PNG\r\n\x1a\n"))
                or (suffix == ".webp" and image.startswith(b"RIFF") and image[8:12] == b"WEBP")
            )
            if valid:
                return image, suffix
        return None

    def _save_cover(self, key, title):
        filename_key = hashlib.sha256(
            key.casefold().encode("utf-8", errors="replace")
        ).hexdigest()[:20]
        COVERS_DIR.mkdir(parents=True, exist_ok=True)
        data = self._find_wikipedia_image(title)
        if data is not None:
            image, suffix = data
            path = COVERS_DIR / f"auto_{filename_key}{suffix}"
            temporary = path.with_suffix(path.suffix + ".tmp")
            temporary.write_bytes(image)
            temporary.replace(path)
            return path
        path = COVERS_DIR / f"auto_{filename_key}.png"
        _write_generated_cover(path, title)
        return path

    def _worker_loop(self):
        while True:
            request = self.requests.get()
            if request is None:
                return
            if request[0] == "image":
                _, cache_key, filename = request
                try:
                    with open(filename, "rb") as image_file:
                        image_data = image_file.read(self.MAX_IMAGE_BYTES + 1)
                    if 0 < len(image_data) <= self.MAX_IMAGE_BYTES:
                        self.events.put(("image", cache_key, image_data))
                except OSError:
                    pass
                continue
            refresh, items, manual_cover_keys = request
            self.events.put(("started",))
            if refresh:
                items = scan_games()
            cover_paths = index_covers()
            manual_cover_keys.update(cover_paths)
            self.events.put((
                "library", items,
                {key: path.name for key, path in cover_paths.items()},
            ))
            completed = 0
            for item in items:
                if item.kind not in {"xenia_game", "native_game"}:
                    continue
                key = str(item.cover_key or item.title).strip()
                if not key or self._has_manual_cover(item, manual_cover_keys):
                    continue
                cache_key = key.casefold()
                cached_name = self.cache.get(cache_key)
                cached_path = COVERS_DIR / cached_name if cached_name else None
                if cached_path is not None and cached_path.is_file():
                    self.events.put(("cover", cache_key, cached_name))
                    completed += 1
                    continue
                try:
                    cover_path = self._save_cover(key, item.title)
                except (OSError, ValueError, urllib.error.URLError, json.JSONDecodeError):
                    try:
                        cover_path = COVERS_DIR / (
                            "auto_" + hashlib.sha256(
                                cache_key.encode("utf-8", errors="replace")
                            ).hexdigest()[:20] + ".png"
                        )
                        _write_generated_cover(cover_path, item.title)
                    except OSError:
                        continue
                filename = cover_path.name
                self.cache[cache_key] = filename
                self.events.put(("cover", cache_key, filename))
                completed += 1
            self.events.put(("complete", completed))

    def close(self):
        self.requests.put(None)


# -----------------------------------------------------------------------------
# RED: comprobación al inicio y luego cada 60 segundos, sin hilos ni procesos.
# -----------------------------------------------------------------------------
class InternetMonitor:
    def __init__(self):
        self.connected = False
        self._stop = threading.Event()
        self._worker = threading.Thread(
            target=self._monitor_loop,
            name="Torbox-InternetMonitor",
            daemon=True,
        )
        self._worker.start()

    @staticmethod
    def _check() -> bool:
        try:
            with socket.create_connection(("8.8.8.8", 53), timeout=0.8):
                return True
        except OSError:
            return False

    def _monitor_loop(self):
        while not self._stop.is_set():
            self.connected = self._check()
            if self._stop.wait(60.0):
                break

    def close(self):
        self._stop.set()


# -----------------------------------------------------------------------------
# WI-FI REAL DE WINDOWS (netsh wlan).
# Las consultas iniciadas por el usuario corren en hilos daemon con timeout;
# el bucle de Pygame solo lee instantáneas (snapshot) y nunca espera a un proceso.
# La salida de netsh está localizada (español, inglés...) y usa la página de
# códigos OEM, así que se interpreta por posición / patrones, no por etiquetas.
# -----------------------------------------------------------------------------
WIFI_NETSH_TIMEOUT = 4.0       # segundos máximos por llamada a netsh
WIFI_MIN_PSK = 8               # largo mínimo de una clave WPA / WPA2
WIFI_MAX_PSK = 63              # largo máximo de una frase de paso
WIFI_VISIBLE_ROWS = 7          # filas de redes visibles como máximo

# Teclado en pantalla de contraseñas: minúsculas, mayúsculas y símbolos.
WIFI_KB_LAYERS = (
    ("1234567890", "qwertyuiop", "asdfghjklñ", "zxcvbnm,.-"),
    ("1234567890", "QWERTYUIOP", "ASDFGHJKLÑ", "ZXCVBNM,.-"),
    ("!@#$%^&*()", "-_=+[]{};:", "'\",.<>/?\\|", "`~áéíóúüñ¿"),
)
WIFI_KB_COLS = 10
WIFI_KB_SPECIAL = ("shift", "sym", "space", "back", "show", "ok")

_KV_RE = re.compile(r"^\s*([^:]+?)\s*:\s*(.*?)\s*$")
_SSID_NET_RE = re.compile(r"^\s*SSID\s+\d+\s*:\s*(.*?)\s*$", re.IGNORECASE)
_BSSID_RE = re.compile(r"^\s*BSSID\s+\d+\s*:", re.IGNORECASE)
_PERCENT_RE = re.compile(r"(\d{1,3})\s*%")
_GUID_RE = re.compile(r"[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}")
_AUTH_VALUE_RE = re.compile(
    r"(open|abiert|ouvert|offen|apert|abert|wpa|wep|owe|sae|shared|enhanced|802\.1x)",
    re.IGNORECASE,
)
_OPEN_STEMS = ("open", "abiert", "ouvert", "offen", "apert", "abert")
_ENTERPRISE_STEMS = ("enterprise", "empresa", "entreprise", "unternehmen", "802.1x")
_STATE_KEYS = {"state", "estado", "état", "etat", "zustand", "stato"}
_STATE_CONNECTED = {
    "connected", "conectado", "conectada", "connecté", "connectée",
    "verbunden", "connesso", "connessa",
}

_OEM_CODEC: Optional[str] = None


def _console_codec() -> str:
    """Códec de la consola OEM (cp850 en Windows en español, cp437 en inglés...)."""
    global _OEM_CODEC
    if _OEM_CODEC is None:
        codec = "utf-8"
        if os.name == "nt":
            try:
                oem = int(ctypes.windll.kernel32.GetOEMCP())
                codec = "utf-8" if oem == 65001 else f"cp{oem}"
                "".encode(codec)  # valida que Python conoce esa página de códigos
            except Exception:
                codec = "cp850"
        _OEM_CODEC = codec
    return _OEM_CODEC


def decode_console(data: bytes) -> str:
    if not data:
        return ""
    try:
        return data.decode(_console_codec(), errors="replace")
    except Exception:
        return data.decode("utf-8", errors="replace")


def first_line(text: str, limit: int = 140) -> str:
    for line in text.splitlines():
        line = line.strip()
        if line:
            return line[:limit]
    return ""


def run_netsh(*args: str, timeout: float = WIFI_NETSH_TIMEOUT):
    """Ejecuta `netsh wlan <args>` sin ventana. Devuelve (código, texto); nunca lanza.

    Los argumentos se pasan ya con sus comillas (name="Mi Red") y como una sola
    cadena: es exactamente la sintaxis documentada de netsh y evita que el
    quoting de la lista de argumentos de Python la rompa con espacios.
    """
    if os.name != "nt":
        return 1, "Wi-Fi solo está disponible en Windows."
    try:
        proc = subprocess.run(
            "netsh wlan " + " ".join(args),
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL, timeout=timeout,
            creationflags=_NO_WINDOW,
        )
        return proc.returncode, decode_console(proc.stdout)
    except subprocess.TimeoutExpired:
        return 124, "netsh no respondió a tiempo."
    except FileNotFoundError:
        return 127, "No se encontró netsh.exe."
    except Exception as exc:
        return 1, str(exc)


def parse_connected_ethernet(text: str) -> list:
    """Extrae adaptadores cableados conectados del formato tabular de netsh."""
    connected = []
    wireless_terms = ("wi-fi", "wifi", "wireless", "wlan", "inalambr", "inalámbr")
    wired_terms = ("ethernet", "lan", "cable", "wired", "área local", "area local")
    for raw in text.splitlines():
        parts = raw.split(None, 3)
        if len(parts) < 4 or parts[1].casefold() not in _STATE_CONNECTED:
            continue
        name = parts[3].strip()
        normalized = name.casefold()
        if not name or any(term in normalized for term in wireless_terms):
            continue
        if not any(term in normalized for term in wired_terms):
            continue
        label = "Ethernet" if "ethernet" in normalized else name
        connected.append(f"{label} — Conectado (Red local)")
    return list(dict.fromkeys(connected))


def active_ethernet_adapters() -> list:
    """Lee interfaces activas solo ante un resultado Wi-Fi no disponible."""
    if os.name != "nt":
        return []
    try:
        proc = subprocess.run(
            ["netsh", "interface", "show", "interface"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL, timeout=WIFI_NETSH_TIMEOUT,
            creationflags=_NO_WINDOW,
        )
    except (OSError, subprocess.TimeoutExpired):
        return []
    return parse_connected_ethernet(decode_console(proc.stdout))


def wlan_error_hint(text: str) -> str:
    """Detecta (sin depender del idioma) los fallos típicos de netsh wlan."""
    low = text.casefold()
    if "privacy-location" in low:
        return ("Windows necesita el permiso de ubicación para listar redes Wi-Fi: "
                "Configuración > Privacidad y seguridad > Ubicación.")
    if "wlansvc" in low:
        return "El servicio «Configuración automática de WLAN» (WlanSvc) no está en ejecución."
    return ""


def classify_wlan_security(auth: str):
    """(tipo, etiqueta). Tipos: open, psk (WPA/WPA2 personal), sae (WPA3 personal)
    o unsupported (WEP, empresariales, OWE...: solo conectan si ya hay perfil)."""
    a = auth.casefold().strip()
    if not a:
        return "unsupported", "?"
    enterprise = any(stem in a for stem in _ENTERPRISE_STEMS)
    if "owe" in a or "enhanced" in a:
        return "unsupported", "OWE"
    if any(stem in a for stem in _OPEN_STEMS):
        return "open", "Abierta"
    if "wpa3" in a:
        return ("unsupported", "WPA3 Empresa") if enterprise else ("sae", "WPA3")
    if "wpa2" in a:
        return ("unsupported", "WPA2 Empresa") if enterprise else ("psk", "WPA2")
    if "wpa" in a:
        return ("unsupported", "WPA Empresa") if enterprise else ("psk", "WPA")
    if "wep" in a or "shared" in a:
        return "unsupported", "WEP"
    return "unsupported", auth.strip()[:12]


def parse_wlan_networks(text: str) -> list:
    """Interpreta `netsh wlan show networks mode=bssid` (cualquier idioma).

    Cada bloque `SSID n : nombre` trae, antes de sus BSSID, tipo de red,
    autenticación y cifrado (en ese orden). La señal es el máximo de sus BSSID.
    """
    blocks = []
    block = None
    for raw in text.splitlines():
        line = raw.rstrip()
        match = _SSID_NET_RE.match(line)
        if match:
            block = {"ssid": match.group(1).strip(), "header": [], "signal": 0, "in_bssid": False}
            blocks.append(block)
            continue
        if block is None:
            continue
        if _BSSID_RE.match(line):
            block["in_bssid"] = True
            continue
        kv = _KV_RE.match(line)
        if not kv:
            continue
        value = kv.group(2)
        percent = re.fullmatch(_PERCENT_RE, value)
        if percent:
            block["signal"] = max(block["signal"], min(100, int(percent.group(1))))
        elif value and not block["in_bssid"]:
            block["header"].append(value)

    found: dict = {}
    for block in blocks:
        ssid = block["ssid"]
        if not ssid:
            continue  # red oculta: no se puede elegir por nombre
        header = block["header"]
        auth_index = next((i for i, v in enumerate(header) if _AUTH_VALUE_RE.search(v)), None)
        if auth_index is None and len(header) > 1:
            auth_index = 1
        auth = header[auth_index] if auth_index is not None else ""
        cipher = header[auth_index + 1] if auth_index is not None and auth_index + 1 < len(header) else ""
        kind, label = classify_wlan_security(auth)
        entry = {"ssid": ssid, "signal": block["signal"], "auth": auth,
                 "cipher": cipher, "kind": kind, "label": label}
        previous = found.get(ssid)
        if previous is None or entry["signal"] > previous["signal"]:
            found[ssid] = entry
    return sorted(found.values(), key=lambda n: (-n["signal"], n["ssid"].casefold()))


def parse_wlan_interface(text: str) -> dict:
    """Interpreta `netsh wlan show interfaces`: red conectada, señal y adaptador."""
    result = {"connected": False, "ssid": "", "signal": 0, "adapter": bool(_GUID_RE.search(text))}
    state_ok = False
    for raw in text.splitlines():
        kv = _KV_RE.match(raw)
        if not kv:
            continue
        key = kv.group(1).strip().casefold()
        value = kv.group(2).strip()
        if key == "ssid":  # «BSSID» es otra clave: no coincide
            if value and not result["ssid"]:
                result["ssid"] = value
        elif key in _STATE_KEYS:
            if value.casefold() in _STATE_CONNECTED:
                state_ok = True
        else:
            percent = re.fullmatch(_PERCENT_RE, value)
            if percent and not result["signal"]:
                result["signal"] = min(100, int(percent.group(1)))
    result["connected"] = bool(result["ssid"]) and (state_ok or result["signal"] > 0)
    if result["connected"]:
        result["adapter"] = True
    return result


def parse_wlan_profiles(text: str) -> list:
    """Nombres de perfiles guardados (`netsh wlan show profiles`, cualquier idioma)."""
    names = []
    for raw in text.splitlines():
        if not raw[:1].isspace():
            continue
        kv = _KV_RE.match(raw)
        if kv and kv.group(2):
            names.append(kv.group(2))
    return names


def build_wlan_profile_xml(net: dict, password: Optional[str]) -> str:
    """Perfil XML de Windows para `netsh wlan add profile` (abierta, WPA/WPA2 o WPA3)."""
    ssid = net["ssid"]
    name = xml_escape(ssid)
    ssid_hex = ssid.encode("utf-8").hex().upper()
    kind = net.get("kind", "psk")
    shared = ""
    if kind == "open":
        auth, enc = "open", "none"
    else:
        if kind == "sae":
            auth, enc = "WPA3SAE", "AES"
        else:
            auth = "WPA2PSK" if net.get("label") != "WPA" else "WPAPSK"
            enc = "TKIP" if "tkip" in str(net.get("cipher", "")).casefold() else "AES"
        shared = (
            "<sharedKey><keyType>passPhrase</keyType><protected>false</protected>"
            f"<keyMaterial>{xml_escape(password or '')}</keyMaterial></sharedKey>"
        )
    return (
        '<?xml version="1.0"?>\n'
        '<WLANProfile xmlns="http://www.microsoft.com/networking/WLAN/profile/v1">\n'
        f"<name>{name}</name>\n"
        f"<SSIDConfig><SSID><hex>{ssid_hex}</hex><name>{name}</name></SSID></SSIDConfig>\n"
        "<connectionType>ESS</connectionType>\n"
        "<connectionMode>auto</connectionMode>\n"
        "<MSM><security>\n"
        f"<authEncryption><authentication>{auth}</authentication>"
        f"<encryption>{enc}</encryption><useOneX>false</useOneX></authEncryption>\n"
        f"{shared}\n"
        "</security></MSM>\n"
        "</WLANProfile>\n"
    )


class WifiManager:
    """Estado Wi-Fi compartido. Los hilos escriben bajo `lock`; la interfaz solo
    lee `snapshot()` (las listas publicadas no se mutan: se reemplazan enteras)."""

    def __init__(self):
        self.lock = threading.Lock()
        self.supported = (os.name == "nt")
        self.scanning = False
        self.scanned = False
        self.scan_id = 0
        self.networks: list = []
        self.ethernet: list = []
        self.error = ""
        self.current = ""
        self.signal = 0
        self.connecting = ""
        self.profiles: frozenset = frozenset()
        self._events: list = []

    # ---- utilidades -------------------------------------------------------
    def _spawn(self, target, *args) -> bool:
        try:
            threading.Thread(target=target, args=args, daemon=True).start()
            return True
        except Exception:
            return False

    def _push(self, kind: str, ssid: str, text: str):
        with self.lock:
            self._events.append({"kind": kind, "ssid": ssid, "text": text})

    def take_events(self) -> list:
        with self.lock:
            if not self._events:
                return []
            events, self._events = self._events, []
            return events

    def snapshot(self) -> dict:
        with self.lock:
            return {
                "scanning": self.scanning, "scanned": self.scanned,
                "scan_id": self.scan_id, "networks": self.networks,
                "ethernet": self.ethernet,
                "error": self.error, "current": self.current,
                "signal": self.signal, "connecting": self.connecting,
                "profiles": self.profiles,
            }

    # ---- búsqueda de redes -------------------------------------------------
    def scan(self) -> bool:
        """Busca redes en segundo plano. False si ya hay una búsqueda o conexión."""
        with self.lock:
            if self.scanning or self.connecting:
                return False
            self.scanning = True
        if not self._spawn(self._scan_worker):
            with self.lock:
                self.scanning = False
            return False
        return True

    def _scan_worker(self):
        error = ""
        networks: list = []
        ethernet: list = []
        current, signal = "", 0
        profiles = None
        try:
            if not self.supported:
                error = "La gestión de Wi-Fi solo está disponible en Windows."
            else:
                _rc, out_i = run_netsh("show", "interfaces")
                info = parse_wlan_interface(out_i)
                hint = wlan_error_hint(out_i)
                if info["connected"]:
                    current, signal = info["ssid"], info["signal"]
                if hint:
                    error = hint
                elif not info["adapter"]:
                    error = "No se detectó ningún adaptador Wi-Fi en este equipo."
                else:
                    rc_n, out_n = run_netsh("show", "networks", "mode=bssid")
                    networks = parse_wlan_networks(out_n)
                    hint = wlan_error_hint(out_n)
                    if hint:
                        error = hint
                    elif not networks and rc_n != 0:
                        error = first_line(out_n) or "No se pudo leer la lista de redes."
                    rc_p, out_p = run_netsh("show", "profiles")
                    if rc_p == 0:
                        profiles = frozenset(p.casefold() for p in parse_wlan_profiles(out_p))
                if error or not networks:
                    ethernet = active_ethernet_adapters()
        except Exception as exc:
            error = str(exc) or "Error inesperado al buscar redes."
            networks = []
        finally:
            with self.lock:
                self.networks = networks
                self.ethernet = ethernet
                self.error = error
                self.current, self.signal = current, signal
                if profiles is not None:
                    self.profiles = profiles
                self.scanned = True
                self.scan_id += 1
                self.scanning = False

    def refresh_current(self):
        """Averigua en segundo plano la red actual (para el tooltip de la barra)."""
        if self.supported:
            self._spawn(self._current_worker)

    def _current_worker(self):
        try:
            _rc, out = run_netsh("show", "interfaces")
            info = parse_wlan_interface(out)
            with self.lock:
                if not self.connecting:
                    self.current = info["ssid"] if info["connected"] else ""
                    self.signal = info["signal"] if info["connected"] else 0
        except Exception:
            pass

    # ---- conexión ----------------------------------------------------------
    def connect(self, net: dict, password: Optional[str] = None) -> bool:
        """Conecta en segundo plano. `password` solo se usa si hay que crear el perfil."""
        with self.lock:
            if self.connecting:
                return False
            self.connecting = net["ssid"]
        self._push("connecting", net["ssid"], f"Conectando a {net['ssid']}...")
        if not self._spawn(self._connect_worker, dict(net), password):
            with self.lock:
                self.connecting = ""
            self._push("failed", net["ssid"], "No se pudo iniciar la conexión.")
            return False
        return True

    def _add_profile(self, net: dict, password: Optional[str]):
        """Crea el perfil con un XML temporal (se borra siempre). (ok, mensaje)."""
        path = ""
        message = ""
        try:
            fd, path = tempfile.mkstemp(prefix="torbox_wifi_", suffix=".xml")
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(build_wlan_profile_xml(net, password))
            # Primero solo para el usuario actual (no pide administrador).
            for scope in ("current", "all"):
                rc, out = run_netsh("add", "profile", f'filename="{path}"', f"user={scope}", timeout=6.0)
                if rc == 0:
                    return True, ""
                message = first_line(out)
            return False, message
        except Exception as exc:
            return False, str(exc)
        finally:
            if path:
                try:
                    os.remove(path)
                except OSError:
                    pass

    def _connect_worker(self, net: dict, password: Optional[str]):
        ssid = net["ssid"]
        outcome = ("failed", f"No se pudo conectar a {ssid}")
        temporary_profile = False
        try:
            if '"' in ssid:
                outcome = ("failed", "El nombre de la red tiene comillas y no se puede usar desde Torbox360.")
                return
            rc, out = run_netsh("show", "profiles")
            if rc == 0:
                saved = {p.casefold() for p in parse_wlan_profiles(out)}
            else:
                saved = set(self.profiles)
            if password is not None or ssid.casefold() not in saved:
                if password is None and net.get("kind") != "open":
                    outcome = ("failed", "Falta la contraseña de la red.")
                    return
                # netsh connect exige un perfil, también en redes abiertas.
                ok, message = self._add_profile(net, password)
                if not ok:
                    outcome = ("failed", message or "Windows rechazó el perfil de la red.")
                    return
                temporary_profile = True  # solo se conserva si la conexión funciona
            rc, out = run_netsh("connect", f'name="{ssid}"', timeout=8.0)
            if rc != 0:
                outcome = ("failed", first_line(out) or f"No se pudo conectar a {ssid}")
                return
            time.sleep(2.0)
            _rc, out = run_netsh("show", "interfaces")
            info = parse_wlan_interface(out)
            if info["connected"] and info["ssid"].casefold() == ssid.casefold():
                temporary_profile = False
                with self.lock:
                    self.current, self.signal = ssid, info["signal"]
                    self.profiles = self.profiles | {ssid.casefold()}
                outcome = ("connected", f"Conectado a {ssid}")
            else:
                outcome = (
                    "failed",
                    f"Windows no confirmó la conexión a {ssid}; revisá la contraseña o el estado de la red.",
                )
        except Exception as exc:
            outcome = ("failed", str(exc) or f"No se pudo conectar a {ssid}")
        finally:
            if temporary_profile:
                # Una clave mala no debe quedar guardada en Windows.
                run_netsh("delete", "profile", f'name="{ssid}"', timeout=5.0)
            with self.lock:
                self.connecting = ""
            self._push(outcome[0], ssid, outcome[1])

    # ---- olvidar red ---------------------------------------------------------
    def forget(self, ssid: str) -> bool:
        with self.lock:
            if self.connecting or self.scanning:
                return False
        return self._spawn(self._forget_worker, ssid)

    def _forget_worker(self, ssid: str):
        if '"' in ssid:
            self._push("error", ssid, "El nombre de la red tiene comillas: quitala desde Windows.")
            return
        rc, out = run_netsh("delete", "profile", f'name="{ssid}"', timeout=5.0)
        if rc == 0:
            with self.lock:
                self.profiles = self.profiles - {ssid.casefold()}
                if self.current.casefold() == ssid.casefold():
                    self.current, self.signal = "", 0
            self._push("forgotten", ssid, f"Red olvidada: {ssid}")
        else:
            detail = first_line(out) or "Windows no permitió borrarla."
            self._push("error", ssid, f"No se pudo olvidar la red. {detail}")


class WindowsMasterVolume:
    """Control de volumen opcional vía pycaw o teclas multimedia Win32."""

    def __init__(self):
        self.endpoint = None
        self.user32 = None
        self.level = 50
        self.muted = False
        self._last_snapshot = 0.0
        if os.name != "nt":
            return
        try:
            self.user32 = ctypes.windll.user32
        except Exception:
            self.user32 = None
        try:
            from pycaw.pycaw import AudioUtilities
            self.endpoint = AudioUtilities.GetSpeakers().EndpointVolume
            self.level = int(round(self.endpoint.GetMasterVolumeLevelScalar() * 100))
            self.muted = bool(self.endpoint.GetMute())
        except Exception:
            self.endpoint = None

    def _send_key(self, virtual_key):
        if self.user32 is None:
            return False
        try:
            self.user32.keybd_event(virtual_key, 0, 0, 0)
            self.user32.keybd_event(virtual_key, 0, 0x0002, 0)
            return True
        except Exception:
            return False

    def adjust(self, direction):
        new_level = max(0, min(100, self.level + (5 if direction > 0 else -5)))
        if new_level == self.level:
            return
        if self.endpoint is not None:
            try:
                self.endpoint.SetMasterVolumeLevelScalar(new_level / 100.0, None)
                self.level = new_level
                self.muted = False
                self._last_snapshot = time.monotonic()
                return
            except Exception:
                self.endpoint = None
        virtual_key = 0xAF if direction > 0 else 0xAE  # VK_VOLUME_UP / DOWN
        if self._send_key(virtual_key):
            self.level = new_level
            self.muted = False
            self._last_snapshot = time.monotonic()

    def toggle_mute(self):
        if self.endpoint is not None:
            try:
                self.muted = not bool(self.endpoint.GetMute())
                self.endpoint.SetMute(int(self.muted), None)
                self._last_snapshot = time.monotonic()
                return
            except Exception:
                self.endpoint = None
        if self._send_key(0xAD):  # VK_VOLUME_MUTE
            self.muted = not self.muted
            self._last_snapshot = time.monotonic()

    def snapshot(self):
        now = time.monotonic()
        if self.endpoint is not None and now - self._last_snapshot >= 1.0:
            try:
                self.level = int(round(self.endpoint.GetMasterVolumeLevelScalar() * 100))
                self.muted = bool(self.endpoint.GetMute())
                self._last_snapshot = now
            except Exception:
                self.endpoint = None
        return {"level": self.level, "muted": self.muted}


# -----------------------------------------------------------------------------
# LANZAMIENTO ASÍNCRONO Y BOTÓN GUÍA GLOBAL (ESC).
# -----------------------------------------------------------------------------
class LaunchController:
    def __init__(self):
        self.lock = threading.RLock()
        self.state = {
            "active": False,
            "started": 0.0,
            "label": "",
            "group": "",
            "process": None,
            "minimized": False,
            "restore_requested": False,
            "error": None,
            "cancelled": False,
        }
        self.window_handle = None
        self.user32 = None
        self._esc_was_down = False
        self.job = JobObject()
        if os.name == "nt":
            try:
                self.user32 = ctypes.windll.user32
            except Exception:
                self.user32 = None
    def set_window_handle(self, hwnd):
        self.window_handle = hwnd

    def is_active(self) -> bool:
        with self.lock:
            return bool(self.state["active"])

    def snapshot(self) -> dict:
        with self.lock:
            return dict(self.state)

    def has_active_child(self) -> bool:
        with self.lock:
            if not self.state["active"]:
                return False
            process = self.state["process"]
        if process is None:
            return False
        try:
            return process.poll() is None
        except Exception:
            return False

    def close_active(self, require_process=False) -> bool:
        """Cierra el proceso lanzado si se puede seguir y solicita volver al menú."""
        with self.lock:
            if not self.state["active"]:
                return False
            process = self.state["process"]
            group = self.state["group"]
            if require_process and process is None:
                return False
            self.state["cancelled"] = True
            self.state["restore_requested"] = True

        if process is not None:
            try:
                if process.poll() is None:
                    self._kill_target_processes(group, process)
                    process.terminate()
            except Exception:
                try:
                    self._kill_target_processes(group, process)
                except Exception:
                    pass
        return True

    def launch(self, label: str, group: str, process_factory: Callable[[], subprocess.Popen]):
        # Una sola aplicación a la vez: evita ventanas duplicadas.
        with self.lock:
            if self.state["active"]:
                return False
            self.state.update({
                "active": True,
                "started": time.monotonic(),
                "label": label,
                "group": group,
                "process": None,
                "minimized": False,
                "restore_requested": False,
                "error": None,
                "cancelled": False,
            })
        if group in BROWSER_GROUPS:
            # Ceder el foco antes de crear la ventana web para que el navegador
            # aparezca al frente; el bucle Pygame sigue ejecutándose normalmente.
            self.minimize_window()
            with self.lock:
                self.state["minimized"] = True
        threading.Thread(
            target=self._launch_worker,
            args=(process_factory, label, group),
            daemon=True,
        ).start()
        return True

    def _launch_worker(self, process_factory, label, group):
        try:
            process = process_factory()
            if process is None:
                if group in BROWSER_GROUPS:
                    # os.startfile abre el navegador predeterminado, cuyo proceso
                    # no se puede seguir; ESC permite volver al launcher.
                    return
                raise RuntimeError("El proceso lanzado no devolvió un identificador")
            # Todo lo lanzado entra al Job Object: muere si el launcher se cierra.
            self.job.assign(process)
            with self.lock:
                # Puede haberse pulsado ESC mientras Popen estaba arrancando.
                self.state["process"] = process
                was_cancelled = self.state["cancelled"]
            if was_cancelled:
                self._kill_target_processes(group, process)
                try:
                    process.terminate()
                except Exception:
                    pass
            process.wait()
            with self.lock:
                self.state["restore_requested"] = True
        except Exception as exc:
            with self.lock:
                self.state["error"] = str(exc)
                self.state["restore_requested"] = True

    def _kill_target_processes(self, group: str, process=None, wait: bool = False):
        """Cierra el árbol de procesos lanzado (y los restos propios de Xenia)."""
        if os.name != "nt":
            return
        # Navegadores: solo el árbol que lanzamos con nuestro perfil; nunca se
        # cierra por nombre, para no tocar las ventanas normales del usuario.
        if process is not None and getattr(process, "pid", None):
            taskkill_pid(process.pid, wait=wait)
        if group in ("xenia", "xenia_dashboard"):
            for image_name in XENIA_IMAGE_NAMES:
                taskkill_image(image_name, wait=wait)
        elif group == "cloud":
            kill_profile_orphans(CLOUD_PROFILE) if wait else None
        elif group == "browser":
            kill_profile_orphans(BROWSER_PROFILE) if wait else None
        elif group == "youtube_tv":
            kill_profile_orphans(YOUTUBE_PROFILE) if wait else None

    def _restore_window(self):
        if self.user32 and self.window_handle:
            try:
                self.user32.ShowWindow(self.window_handle, 9)  # SW_RESTORE
                self.user32.SetForegroundWindow(self.window_handle)
                return
            except Exception:
                pass
        try:
            safe_set_display_mode(True)
        except Exception:
            pass

    def minimize_window(self):
        if self.user32 and self.window_handle:
            try:
                self.user32.ShowWindow(self.window_handle, 6)  # SW_MINIMIZE
                return
            except Exception:
                pass
        try:
            pygame.display.iconify()
        except Exception:
            pass

    def poll_global_escape(self):
        """Lee ESC desde el bucle principal, incluso si otra app tiene el foco."""
        if not self.user32:
            return
        try:
            is_down = bool(self.user32.GetAsyncKeyState(0x1B) & 0x8000)
        except Exception:
            is_down = False
        pressed = is_down and not self._esc_was_down
        self._esc_was_down = is_down
        if not pressed:
            return
        with self.lock:
            active = self.state["active"]
            group = self.state["group"]
            if active and group in GUIDE_GROUPS:
                self.state["cancelled"] = True
                self.state["restore_requested"] = True
                process = self.state["process"]
            else:
                process = None
        if active and group in GUIDE_GROUPS:
            self._kill_target_processes(group, process)
            if process is not None:
                try:
                    process.terminate()
                except Exception:
                    pass

    def shutdown(self):
        """Salida limpia: cierra lo que esté abierto y libera el Job Object."""
        with self.lock:
            active = self.state["active"]
            group = self.state["group"]
            process = self.state["process"]
        if active:
            self._kill_target_processes(group, process, wait=True)
            if process is not None:
                try:
                    process.terminate()
                except Exception:
                    pass
        # Cerrar el job mata cualquier proceso hijo que haya quedado vivo.
        self.job.close()


# -----------------------------------------------------------------------------
# UTILIDADES VISUALES.
# -----------------------------------------------------------------------------
def clamp(value, minimum, maximum):
    return max(minimum, min(maximum, value))


def rounded_rect(surface, color, rect, radius=12, width=0):
    pygame.draw.rect(surface, color, rect, width=width, border_radius=radius)


_FONT_CACHE: dict = {}
_FONT_SETS: dict = {}


def get_font(size, bold=False, family="Segoe UI"):
    """Fuentes en caché: crear SysFont en cada fotograma es muy caro."""
    key = (family, int(size), bool(bold))
    font = _FONT_CACHE.get(key)
    if font is None:
        font = pygame.font.SysFont(family, int(size), bold=bold)
        _FONT_CACHE[key] = font
    return font


def fit_font(font, text, max_width, starting_size, bold=True):
    size = starting_size
    while size > 10:
        candidate = get_font(size, bold)
        if candidate.size(text)[0] <= max_width:
            return candidate
        size -= 1
    return get_font(max(10, size), bold, "Arial")


def fit_title(text, max_width, starting_size, min_size=11):
    """Devuelve (fuente, texto) garantizando que el texto cabe en max_width."""
    size = max(min_size, int(starting_size))
    while size >= min_size:
        font = get_font(size, True)
        if font.size(text)[0] <= max_width:
            return font, text
        size -= 1
    font = get_font(min_size, True)
    return font, ellipsize(font, text, max_width)


def draw_topographic_background(surface, now: float, scale: float):
    width, height = surface.get_size()
    surface.fill(BG)
    phase = now * 0.22
    line_step = max(24, int(34 * scale))
    for row in range(-4, 22):
        points = []
        base_y = row * line_step + int(25 * scale)
        for x in range(-30, width + 50, max(14, int(18 * scale))):
            xf = x / max(1, width)
            wave_a = math.sin(x * 0.0040 + phase + row * 0.49) * (24 * scale)
            wave_b = math.sin(x * 0.0085 - phase * 0.62 + row * 0.21) * (9 * scale)
            wave_c = math.sin(x * 0.0017 + row * 0.77) * (10 * scale)
            y = base_y + wave_a + wave_b + wave_c + math.sin(xf * math.pi * 2 + row) * 7 * scale
            points.append((x, int(y)))
        if len(points) > 1:
            pygame.draw.lines(surface, TOPO, False, points, max(1, int(scale)))

    # Isolíneas circulares suaves que recuerdan un mapa topográfico.
    for center_x, center_y, base_radius in (
        (width * 0.28, height * 0.08, 38),
        (width * 0.82, height * 0.20, 30),
    ):
        for ring in range(1, 7):
            radius = int((base_radius + ring * 18) * scale)
            rect = pygame.Rect(0, 0, radius * 2, int(radius * 1.25))
            rect.center = (int(center_x), int(center_y))
            pygame.draw.ellipse(surface, TOPO, rect, max(1, int(scale)))


# -----------------------------------------------------------------------------
# ICONOS SIN FONDO: se dibujan por código (suavizados) sobre el degradado de la
# tarjeta. Si existe Icons/<clave>.png (PNG con transparencia) se usa ese en su
# lugar. Claves: xcloud, xenia, browser, browse, windows, gamepass, system.
# -----------------------------------------------------------------------------
ICONS_DIR = BASE_DIR / "Icons"
ICON_COLOR = (238, 247, 241)
_ICON_CACHE: dict = {}


def apply_theme(theme_name):
    """Activa una paleta y descarta superficies que contienen colores anteriores."""
    global ACTIVE_THEME, BG, TOPO, GREEN, GREEN_DARK, EMERALD, ERROR_RED
    global WHITE, MUTED, AMBER, SURFACE, SURFACE_ALT, ON_ACCENT, FOCUS
    global TAG_BG, TAG_TEXT, COVER_START, COVER_END, SHADE_ALPHA
    global ICON_COLOR, LIGHT_THEME
    if theme_name not in THEME_PALETTES:
        theme_name = "xbox_dark"
    palette = THEME_PALETTES[theme_name]
    ACTIVE_THEME = theme_name
    LIGHT_THEME = theme_name in ("xbox_360", "wii_clean")
    BG = palette["bg"]
    TOPO = palette["topo"]
    GREEN = palette["accent"]
    GREEN_DARK = palette["accent_dark"]
    EMERALD = palette["emerald"]
    ERROR_RED = palette["error"]
    WHITE = palette["text"]
    MUTED = palette["muted"]
    AMBER = palette["amber"]
    SURFACE = palette["surface"]
    SURFACE_ALT = palette["surface_alt"]
    ON_ACCENT = palette["on_accent"]
    FOCUS = palette["focus"]
    TAG_BG = palette["tag_bg"]
    TAG_TEXT = palette["tag_text"]
    COVER_START = palette["cover_start"]
    COVER_END = palette["cover_end"]
    SHADE_ALPHA = palette["shade_alpha"]
    ICON_COLOR = palette["text"]
    for cache_name in (
        "_ICON_CACHE", "_TEXT_CACHE", "_FRAME_SURFACE_POOL",
        "_FRAME_SURFACE_CURSOR", "_GLOW_CACHE", "_SHADE_CACHE",
    ):
        cache = globals().get(cache_name)
        if isinstance(cache, dict):
            cache.clear()


def _brush_path(surface, color, points, width):
    radius = max(1, int(width / 2))
    for x, y in points:
        pygame.draw.circle(surface, color, (int(x), int(y)), radius)


def _bezier(p0, p1, p2, steps=120):
    points = []
    for i in range(steps + 1):
        t = i / steps
        u = 1.0 - t
        points.append((
            u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0],
            u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1],
        ))
    return points


def _line_points(p0, p1, steps=80):
    return [
        (p0[0] + (p1[0] - p0[0]) * i / steps, p0[1] + (p1[1] - p0[1]) * i / steps)
        for i in range(steps + 1)
    ]


def _icon_xbox(S):
    # Esfera Xbox: aro con una X curva dentro.
    surf = pygame.Surface((S, S), pygame.SRCALPHA)
    c = S / 2.0
    R = S * 0.47
    ring = max(2, int(S * 0.05))
    pygame.draw.circle(surf, ICON_COLOR, (int(c), int(c)), int(R), ring)
    strokes = pygame.Surface((S, S), pygame.SRCALPHA)
    k = R * 0.92
    bend = R * 0.14
    width = S * 0.12
    _brush_path(strokes, ICON_COLOR, _bezier((c - k, c - k), (c + bend, c - bend), (c + k, c + k)), width)
    _brush_path(strokes, ICON_COLOR, _bezier((c + k, c - k), (c - bend, c - bend), (c - k, c + k)), width)
    mask = pygame.Surface((S, S), pygame.SRCALPHA)
    pygame.draw.circle(mask, (255, 255, 255, 255), (int(c), int(c)), int(R - ring / 2))
    strokes.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
    surf.blit(strokes, (0, 0))
    return surf


def _icon_xbox360(S):
    # Esfera Xbox con el anillo orbital inclinado de la 360.
    surf = pygame.Surface((S, S), pygame.SRCALPHA)
    c = S / 2.0
    sphere_size = int(S * 0.60)
    sphere = _icon_xbox(sphere_size)
    surf.blit(sphere, sphere.get_rect(center=(int(c), int(c))))
    a, b = S * 0.47, S * 0.16
    tilt = math.radians(-28)
    cos_t, sin_t = math.cos(tilt), math.sin(tilt)
    sphere_r = sphere_size * 0.5
    width = S * 0.045
    points = []
    steps = 240
    for i in range(steps + 1):
        t = 2.0 * math.pi * i / steps
        ex, ey = a * math.cos(t), b * math.sin(t)
        x = c + ex * cos_t - ey * sin_t
        y = c + ex * sin_t + ey * cos_t
        # La mitad "de atrás" del anillo queda oculta detrás de la esfera.
        if math.sin(t) < 0 and math.hypot(x - c, y - c) < sphere_r + width:
            continue
        points.append((x, y))
    _brush_path(surf, ICON_COLOR, points, width)
    return surf


def _icon_browser(S):
    # Globo terráqueo vectorial: círculo, meridiano, ecuador y dos paralelos.
    surf = pygame.Surface((S, S), pygame.SRCALPHA)
    c = S / 2.0
    R = S * 0.40
    w = max(2, int(S * 0.05))
    pygame.draw.circle(surf, ICON_COLOR, (int(c), int(c)), int(R), w)
    # Meridiano curvo (elipse) y eje vertical.
    pygame.draw.ellipse(
        surf, ICON_COLOR,
        pygame.Rect(int(c - R * 0.44), int(c - R), int(R * 0.88), int(R * 2)), w,
    )
    pygame.draw.line(surf, ICON_COLOR, (int(c), int(c - R)), (int(c), int(c + R)), w)
    # Ecuador y paralelos (cuerdas del círculo).
    for offset in (-0.52, 0.0, 0.52):
        d = R * offset
        half = math.sqrt(max(0.0, R * R - d * d))
        pygame.draw.line(
            surf, ICON_COLOR,
            (int(c - half), int(c + d)), (int(c + half), int(c + d)), w,
        )
    return surf


def _icon_youtube(S):
    """Pantalla de reproducción para la tarjeta YouTube TV."""
    surf = pygame.Surface((S, S), pygame.SRCALPHA)
    rect = pygame.Rect(int(S * 0.10), int(S * 0.23), int(S * 0.80), int(S * 0.54))
    pygame.draw.rect(surf, ICON_COLOR, rect, border_radius=max(3, int(S * 0.13)))
    pygame.draw.polygon(surf, BG, [
        (int(S * 0.43), int(S * 0.35)),
        (int(S * 0.43), int(S * 0.65)),
        (int(S * 0.68), int(S * 0.50)),
    ])
    return surf


def _icon_windows(S):
    # Logo de Windows 10/11: cuatro paneles.
    surf = pygame.Surface((S, S), pygame.SRCALPHA)
    gap = S * 0.05
    side = S * 0.76
    x0 = (S - side) / 2.0
    pane = (side - gap) / 2.0
    for row in range(2):
        for col in range(2):
            rect = pygame.Rect(
                int(x0 + col * (pane + gap)), int(x0 + row * (pane + gap)),
                int(pane), int(pane),
            )
            pygame.draw.rect(surf, ICON_COLOR, rect)
    return surf


def _icon_power(S):
    # Botón de apagado: arco abierto arriba + barra vertical.
    surf = pygame.Surface((S, S), pygame.SRCALPHA)
    c = S / 2.0
    R = S * 0.33
    width = S * 0.09
    arc = []
    for step in range(0, 281):
        deg = 40 + step
        rad = math.radians(deg)
        arc.append((c + R * math.sin(rad), c - R * math.cos(rad)))
    _brush_path(surf, ICON_COLOR, arc, width)
    _brush_path(surf, ICON_COLOR, _line_points((c, c - R * 1.18), (c, c - R * 0.05)), width)
    return surf


def _icon_cloud(S):
    # Nube con símbolo de reproducción (Game Pass Cloud).
    surf = pygame.Surface((S, S), pygame.SRCALPHA)
    pygame.draw.rect(
        surf, ICON_COLOR,
        pygame.Rect(int(S * 0.16), int(S * 0.47), int(S * 0.70), int(S * 0.26)),
        border_radius=int(S * 0.13),
    )
    pygame.draw.circle(surf, ICON_COLOR, (int(S * 0.36), int(S * 0.47)), int(S * 0.15))
    pygame.draw.circle(surf, ICON_COLOR, (int(S * 0.57), int(S * 0.40)), int(S * 0.20))
    pygame.draw.polygon(surf, (0, 0, 0, 0), [
        (int(S * 0.46), int(S * 0.43)),
        (int(S * 0.46), int(S * 0.65)),
        (int(S * 0.64), int(S * 0.54)),
    ])
    return surf


def _icon_folder(S):
    # Carpeta (Explorar tus juegos).
    surf = pygame.Surface((S, S), pygame.SRCALPHA)
    pygame.draw.rect(
        surf, ICON_COLOR,
        pygame.Rect(int(S * 0.14), int(S * 0.25), int(S * 0.32), int(S * 0.16)),
        border_radius=int(S * 0.04),
    )
    pygame.draw.rect(
        surf, ICON_COLOR,
        pygame.Rect(int(S * 0.14), int(S * 0.32), int(S * 0.72), int(S * 0.44)),
        border_radius=int(S * 0.06),
    )
    pygame.draw.line(
        surf, (0, 0, 0, 0),
        (int(S * 0.14), int(S * 0.44)), (int(S * 0.86), int(S * 0.44)),
        max(1, int(S * 0.025)),
    )
    return surf


def _icon_home(S):
    surf = pygame.Surface((S, S), pygame.SRCALPHA)
    pygame.draw.polygon(surf, ICON_COLOR, [
        (int(S * 0.10), int(S * 0.50)), (int(S * 0.50), int(S * 0.14)), (int(S * 0.90), int(S * 0.50)),
    ])
    pygame.draw.rect(surf, ICON_COLOR, pygame.Rect(int(S * 0.22), int(S * 0.48), int(S * 0.56), int(S * 0.38)))
    pygame.draw.rect(surf, (0, 0, 0, 0), pygame.Rect(int(S * 0.43), int(S * 0.60), int(S * 0.14), int(S * 0.26)))
    return surf


def _icon_info(S):
    surf = pygame.Surface((S, S), pygame.SRCALPHA)
    pygame.draw.circle(surf, ICON_COLOR, (S // 2, S // 2), int(S * 0.42), max(2, int(S * 0.06)))
    pygame.draw.circle(surf, ICON_COLOR, (S // 2, int(S * 0.30)), max(2, int(S * 0.055)))
    pygame.draw.rect(
        surf, ICON_COLOR,
        pygame.Rect(int(S * 0.465), int(S * 0.42), max(2, int(S * 0.07)), int(S * 0.30)),
        border_radius=max(1, int(S * 0.03)),
    )
    return surf


def _icon_settings(S):
    surf = pygame.Surface((S, S), pygame.SRCALPHA)
    c = S / 2.0
    for tooth in range(8):
        angle = tooth * math.pi / 4.0
        dx, dy = math.cos(angle), math.sin(angle)
        px, py = -dy, dx
        r0, r1, w = S * 0.26, S * 0.45, S * 0.075
        pygame.draw.polygon(surf, ICON_COLOR, [
            (int(c + dx * r0 + px * w), int(c + dy * r0 + py * w)),
            (int(c + dx * r1 + px * w), int(c + dy * r1 + py * w)),
            (int(c + dx * r1 - px * w), int(c + dy * r1 - py * w)),
            (int(c + dx * r0 - px * w), int(c + dy * r0 - py * w)),
        ])
    pygame.draw.circle(surf, ICON_COLOR, (int(c), int(c)), int(S * 0.31))
    pygame.draw.circle(surf, (0, 0, 0, 0), (int(c), int(c)), int(S * 0.13))
    return surf


def _icon_achievement(S):
    surf = pygame.Surface((S, S), pygame.SRCALPHA)
    color = ICON_COLOR
    cup = pygame.Rect(int(S * 0.30), int(S * 0.18), int(S * 0.40), int(S * 0.40))
    pygame.draw.rect(surf, color, cup, border_radius=max(2, int(S * 0.05)))
    pygame.draw.arc(
        surf, color,
        pygame.Rect(int(S * 0.12), int(S * 0.20), int(S * 0.30), int(S * 0.34)),
        math.radians(65), math.radians(290), max(2, int(S * 0.07)),
    )
    pygame.draw.arc(
        surf, color,
        pygame.Rect(int(S * 0.58), int(S * 0.20), int(S * 0.30), int(S * 0.34)),
        math.radians(-110), math.radians(115), max(2, int(S * 0.07)),
    )
    pygame.draw.rect(
        surf, color,
        pygame.Rect(int(S * 0.45), int(S * 0.55), int(S * 0.10), int(S * 0.24)),
    )
    pygame.draw.rect(
        surf, color,
        pygame.Rect(int(S * 0.29), int(S * 0.78), int(S * 0.42), int(S * 0.10)),
        border_radius=max(2, int(S * 0.04)),
    )
    return surf


# Accesos rápidos de la barra superior: (clave de icono, etiqueta).
def _mix(a, b, t):
    return tuple(int(a[i] * (1 - t) + b[i] * t) for i in range(3))


def _poly(surf, color, points, S):
    pygame.draw.polygon(surf, color, [(x * S, y * S) for x, y in points])


def _icon_android(S):
    # Robot de Android (cabeza, antenas, cuerpo, brazos y patas) con ICON_COLOR.
    surf = pygame.Surface((S, S), pygame.SRCALPHA)
    cx = S * 0.5
    r = S * 0.25
    head_cy = S * 0.39
    dome = [(cx + r * math.cos(math.pi * i / 24), head_cy - r * math.sin(math.pi * i / 24))
            for i in range(25)]
    pygame.draw.polygon(surf, ICON_COLOR, dome)
    line_w = max(2, int(S * 0.028))
    for sign in (-1, 1):
        pygame.draw.line(surf, ICON_COLOR,
                         (cx + sign * r * 0.55, head_cy - r * 0.78),
                         (cx + sign * r * 0.82, head_cy - r * 1.18), line_w)
        pygame.draw.circle(surf, (0, 0, 0, 0),
                           (int(cx + sign * r * 0.42), int(head_cy - r * 0.38)),
                           max(2, int(S * 0.03)))
    body_top = head_cy + S * 0.035
    body = pygame.Rect(int(cx - r), int(body_top), int(2 * r), int(S * 0.30))
    pygame.draw.rect(surf, ICON_COLOR, body, border_bottom_left_radius=int(S * 0.06),
                     border_bottom_right_radius=int(S * 0.06))
    arm_w = int(S * 0.075)
    for sign in (-1, 1):
        arm = pygame.Rect(0, int(body_top), arm_w, int(S * 0.25))
        arm.centerx = int(cx + sign * (r + S * 0.065))
        pygame.draw.rect(surf, ICON_COLOR, arm, border_radius=arm_w // 2)
        leg = pygame.Rect(0, int(body_top + S * 0.20), arm_w, int(S * 0.20))
        leg.centerx = int(cx + sign * r * 0.45)
        pygame.draw.rect(surf, ICON_COLOR, leg, border_radius=arm_w // 2)
    return surf


# Silueta del delfin (coordenadas normalizadas 0..1, trazada del logo oficial).
_DOLPHIN_POINTS = [
    (0.93, 0.748), (0.92, 0.67), (0.906, 0.625), (0.85, 0.506), (0.766, 0.412), (0.686,
    0.352), (0.689, 0.336), (0.707, 0.322), (0.764, 0.305), (0.75, 0.285), (0.725,
    0.273), (0.646, 0.27), (0.617, 0.275), (0.572, 0.297), (0.498, 0.279), (0.422,
    0.271), (0.314, 0.277), (0.242, 0.295), (0.186, 0.322), (0.145, 0.359), (0.119,
    0.404), (0.107, 0.459), (0.076, 0.49), (0.064, 0.512), (0.09, 0.537), (0.121,
    0.539), (0.234, 0.506), (0.326, 0.5), (0.35, 0.535), (0.4, 0.584), (0.449, 0.607),
    (0.492, 0.611), (0.502, 0.607), (0.5, 0.598), (0.475, 0.576), (0.451, 0.541),
    (0.449, 0.521), (0.473, 0.516), (0.57, 0.553), (0.633, 0.588), (0.67, 0.617), (0.68,
    0.617), (0.66, 0.568), (0.611, 0.502), (0.539, 0.451), (0.48, 0.426), (0.422,
    0.412), (0.35, 0.412), (0.295, 0.426), (0.289, 0.422), (0.309, 0.402), (0.332,
    0.391), (0.383, 0.379), (0.453, 0.377), (0.529, 0.387), (0.645, 0.432), (0.688,
    0.457), (0.77, 0.525), (0.857, 0.629)
]


def _icon_dolphin(S):
    # Delfin saltando: silueta rellena con ICON_COLOR.
    surf = pygame.Surface((S, S), pygame.SRCALPHA)
    _poly(surf, ICON_COLOR, _DOLPHIN_POINTS, S)
    return surf


def _icon_nethersx2(S):
    # Cubo isometrico: tres caras con tonos derivados del tema activo.
    surf = pygame.Surface((S, S), pygame.SRCALPHA)
    left_c = _mix(ICON_COLOR, COVER_START, 0.28)
    right_c = _mix(ICON_COLOR, COVER_START, 0.55)
    _poly(surf, ICON_COLOR, [(0.50, 0.12), (0.86, 0.30), (0.50, 0.48), (0.14, 0.30)], S)
    _poly(surf, left_c, [(0.14, 0.30), (0.50, 0.48), (0.50, 0.90), (0.14, 0.70)], S)
    _poly(surf, right_c, [(0.50, 0.48), (0.86, 0.30), (0.86, 0.70), (0.50, 0.90)], S)
    return surf


def _icon_ppsspp(S):
    # Cuatro piezas de la cruceta de PSP, giradas unos grados como en el logo.
    surf = pygame.Surface((S, S), pygame.SRCALPHA)
    piece = [(-0.15, 0.18), (-0.18, 0.40), (0.0, 0.50), (0.18, 0.40), (0.15, 0.18)]
    tilt = math.radians(-14)
    shades = (ICON_COLOR, _mix(ICON_COLOR, COVER_START, 0.2),
              _mix(ICON_COLOR, COVER_START, 0.35), _mix(ICON_COLOR, COVER_START, 0.2))
    for index in range(4):
        angle = tilt + index * math.pi / 2
        ca, sa = math.cos(angle), math.sin(angle)
        points = []
        for px, py in piece:
            # y positivo = hacia afuera de la pieza (arriba antes de girar).
            x = px * ca + py * sa
            y = px * sa - py * ca
            points.append((0.5 + x * 0.95, 0.5 + y * 0.95))
        _poly(surf, shades[index], points, S)
    return surf


TOP_BUTTONS = [
    ("home", "Inicio"),
    ("xcloud", "Xbox Cloud Gaming"),
    ("xenia", "Xenia Dashboard 360"),
    ("info", "Guía integrada"),
    ("settings", "Ajustes"),
]
if IS_ANDROID:
    # Xenia Dashboard 360 es exclusivo de Windows: se quita de la barra superior.
    TOP_BUTTONS = [button for button in TOP_BUTTONS if button[0] != "xenia"]
# El icono de Wi-Fi (esquina superior derecha) es un elemento más de la barra.
TOP_WIFI_INDEX = len(TOP_BUTTONS)


ICON_DRAWERS = {
    "xcloud": _icon_xbox,
    "xenia": _icon_xbox360,
    "browser": _icon_browser,
    "youtube": _icon_youtube,
    "browse": _icon_folder,
    "windows": _icon_windows,
    "android": _icon_android,
    "dolphin": _icon_dolphin,
    "nethersx2": _icon_nethersx2,
    "ppsspp": _icon_ppsspp,
    "gamepass": _icon_cloud,
    "achievements": _icon_achievement,
    "system": _icon_power,
    "home": _icon_home,
    "info": _icon_info,
    "settings": _icon_settings,
}


def _load_custom_icon(key, size):
    candidates = (ICONS_DIR, RESOURCE_DIR / "Icons")
    for ext in (".png", ".webp"):
        for folder in candidates:
            icon_path = folder / (key + ext)
            try:
                if not icon_path.is_file():
                    continue
                image = pygame.image.load(str(icon_path)).convert_alpha()
                width, height = image.get_size()
                if width <= 0 or height <= 0:
                    continue
                factor = min(size / width, size / height)
                return pygame.transform.smoothscale(
                    image, (max(1, int(width * factor)), max(1, int(height * factor)))
                )
            except (OSError, pygame.error):
                continue
    return None


def get_icon(key, size):
    """Icono sin fondo para la clave dada, o None si no hay uno para esa clave."""
    if not key or size < 8:
        return None
    cache_key = (key.casefold(), size)
    if cache_key in _ICON_CACHE:
        return _ICON_CACHE[cache_key] or None
    icon = _load_custom_icon(key.casefold(), size)
    if icon is None:
        drawer = ICON_DRAWERS.get(key.casefold())
        if drawer is not None:
            big = drawer(size * 3)  # se dibuja grande y se reduce para suavizar bordes
            icon = pygame.transform.smoothscale(big, (size, size))
    _ICON_CACHE[cache_key] = icon if icon is not None else False
    return icon


def find_logo_path():
    """Busca Icons/torbox_orbe.png junto al .exe/.py (se puede cambiar sin
    recompilar), luego dentro del paquete (sys._MEIPASS) y por último el
    antiguo Icons/torbox360.png."""
    candidates = [
        ICONS_DIR / LOGO_FILE,
        RESOURCE_DIR / "Icons" / LOGO_FILE,
        ICONS_DIR / "torbox360.png",
        RESOURCE_DIR / "Icons" / "torbox360.png",
    ]
    for candidate in candidates:
        try:
            if candidate.is_file():
                return candidate
        except OSError:
            continue
    return None


def make_window_icon():
    """Icono de la ventana (barra de tareas / Alt+Tab): el orbe Torbox; si falta,
    dibuja la esfera Xbox por código."""
    try:
        logo = find_logo_path()
        if logo is not None:
            image = pygame.image.load(str(logo))
            try:
                if image.get_size() != (256, 256):
                    image = pygame.transform.smoothscale(image, (256, 256))
            except Exception:
                pass
            return image
        size = 64
        big = size * 4
        surf = pygame.Surface((big, big), pygame.SRCALPHA)
        pygame.draw.circle(surf, GREEN_DARK, (big // 2, big // 2), big // 2)
        pygame.draw.circle(surf, GREEN, (big // 2, big // 2), big // 2, max(2, big // 24))
        sphere = _icon_xbox(int(big * 0.70))
        surf.blit(sphere, sphere.get_rect(center=(big // 2, big // 2)))
        return pygame.transform.smoothscale(surf, (size, size))
    except Exception:
        return None


def draw_fallback_art(surface, rect, title, seed, scale, icon_key=None):
    # Fondo alternativo cuando todavía no existe una carátula en Covers.
    palettes = [
        (COVER_START, COVER_END),
        (GREEN_DARK, TOPO),
        (SURFACE_ALT, GREEN_DARK),
        (EMERALD, GREEN),
        (TOPO, GREEN),
    ]
    color_a, color_b = palettes[seed % len(palettes)]
    for y in range(rect.height):
        t = y / max(1, rect.height - 1)
        color = tuple(int(color_a[i] * (1 - t) + color_b[i] * t) for i in range(3))
        pygame.draw.line(surface, color, (rect.left, rect.top + y), (rect.right, rect.top + y))
    if icon_key:
        icon = get_icon(icon_key, int(min(rect.width, rect.height) * 0.56))
        if icon is not None:
            surface.blit(icon, icon.get_rect(center=rect.center))
            return
    cx = rect.centerx
    cy = rect.centery
    radius = max(12, int(min(rect.width, rect.height) * 0.25))
    pygame.draw.circle(surface, WHITE, (cx, cy), radius, max(1, int(2 * scale)))
    pygame.draw.circle(surface, GREEN, (cx, cy), max(5, radius // 2), max(1, int(2 * scale)))
    for offset in range(-2, 3):
        start = (rect.left + int(rect.width * 0.12), cy + offset * int(5 * scale))
        end = (rect.right - int(rect.width * 0.12), cy - offset * int(5 * scale))
        pygame.draw.line(surface, (*WHITE, 38), start, end, 1)
    # Sin texto aquí: el título se dibuja una sola vez, debajo de la tarjeta.


_COVER_CACHE: dict[tuple[int, int, int], pygame.Surface] = {}


def crop_image(image, target_size):
    target_w, target_h = target_size
    cache_key = (id(image), target_w, target_h)
    cached = _COVER_CACHE.get(cache_key)
    if cached is not None:
        return cached
    source_w, source_h = image.get_size()
    if source_w <= 0 or source_h <= 0:
        return pygame.Surface(target_size)
    factor = max(target_w / source_w, target_h / source_h)
    scaled = pygame.transform.smoothscale(
        image, (max(1, int(source_w * factor)), max(1, int(source_h * factor)))
    )
    crop_x = max(0, (scaled.get_width() - target_w) // 2)
    crop_y = max(0, (scaled.get_height() - target_h) // 2)
    result = scaled.subsurface((crop_x, crop_y, target_w, target_h)).copy()
    if len(_COVER_CACHE) >= 512:
        _COVER_CACHE.pop(next(iter(_COVER_CACHE)))
    _COVER_CACHE[cache_key] = result
    return result


_MASK_CACHE: dict = {}


def rounded_mask(size, radius):
    """Máscara con esquinas redondeadas (en caché) para recortar la tarjeta."""
    key = (size, radius)
    mask = _MASK_CACHE.get(key)
    if mask is None:
        mask = pygame.Surface(size, pygame.SRCALPHA)
        pygame.draw.rect(mask, (255, 255, 255, 255), mask.get_rect(), border_radius=radius)
        if len(_MASK_CACHE) >= 256:
            _MASK_CACHE.pop(next(iter(_MASK_CACHE)))
        _MASK_CACHE[key] = mask
    return mask


def draw_cover_card(
    screen, rect, title, image, selected=False, scale=1.0,
    seed=0, show_title=True, tag=None, focused=False, icon_key=None,
):
    """Tarjeta con carátula, título y etiqueta.

    Todo se compone en una superficie propia del tamaño exacto de la tarjeta y se
    recorta con una máscara redondeada: nada (texto, carátula, etiqueta) puede
    asomar fuera de la tarjeta ni por debajo del borde verde. El borde de
    selección se dibuja afuera, sin pisar el contenido.
    """
    radius = max(5, int(10 * scale))
    size = (max(1, rect.width), max(1, rect.height))
    card = frame_surface(size, pygame.SRCALPHA)
    card.fill((*SURFACE, 255))
    local = card.get_rect()

    art_rect = local.copy()
    title_font = None
    title_text = title
    label_h = 0
    if show_title:
        title_font, title_text = fit_title(title, local.width - int(20 * scale), int(17 * scale))
        # Altura de la barra según la fuente real, así el texto siempre entra.
        label_h = max(int(42 * scale), title_font.get_linesize() + int(16 * scale))
        label_h = min(label_h, local.height // 2)
        art_rect.height = local.height - label_h

    if image is not None:
        try:
            art = crop_image(image, (max(1, art_rect.width), max(1, art_rect.height)))
            card.blit(art, art_rect.topleft)
        except Exception:
            draw_fallback_art(card, art_rect, title, seed, scale, icon_key)
    else:
        draw_fallback_art(card, art_rect, title, seed, scale, icon_key)

    if show_title:
        label_rect = pygame.Rect(0, local.height - label_h, local.width, label_h)
        pygame.draw.rect(card, (*SURFACE_ALT, 255), label_rect)
        text_surface = cached_text(title_font, title_text, WHITE)
        text_y = label_rect.centery - text_surface.get_height() // 2
        card.set_clip(label_rect)  # el texto nunca se dibuja fuera de su barra
        card.blit(text_surface, (int(10 * scale), text_y))
        card.set_clip(None)

    if tag:
        tag_font = get_font(max(9, int(10 * scale)), True)
        tag_surface = cached_text(tag_font, tag.upper(), TAG_TEXT)
        tag_rect = pygame.Rect(
            int(10 * scale), int(10 * scale),
            tag_surface.get_width() + int(13 * scale), tag_surface.get_height() + int(7 * scale),
        )
        rounded_rect(card, TAG_BG, tag_rect, max(3, int(4 * scale)))
        card.blit(tag_surface, (tag_rect.left + int(6 * scale), tag_rect.top + int(3 * scale)))

    card.blit(rounded_mask(size, radius), (0, 0), special_flags=pygame.BLEND_RGBA_MIN)
    screen.blit(card, rect.topleft)

    if selected:
        border = max(2, int(3 * scale))
        margin = border + max(1, int(2 * scale))
        rounded_rect(screen, GREEN, rect.inflate(margin * 2, margin * 2), radius + margin, border)
    elif focused:
        rounded_rect(screen, FOCUS, rect.inflate(int(3 * scale), int(3 * scale)), radius, max(1, int(2 * scale)))


# -----------------------------------------------------------------------------
# CACHÉS DE DIBUJO (brillos, sombras y textos): evitan crear superficies y
# renderizar fuentes en cada fotograma.
# -----------------------------------------------------------------------------
_GLOW_CACHE: dict = {}
_SHADE_CACHE: dict = {}
_TEXT_CACHE: dict = {}
_WRAP_CACHE: dict = {}
_FRAME_SURFACE_POOL: dict = {}
_FRAME_SURFACE_CURSOR: dict = {}


def begin_frame_surfaces():
    _FRAME_SURFACE_CURSOR.clear()


def frame_surface(size, flags=0):
    """Reutiliza superficies temporales de dibujo para evitar churn por fotograma."""
    size = tuple(max(1, int(value)) for value in size)
    flags = int(flags)
    pool_key = (size, flags)
    slot = _FRAME_SURFACE_CURSOR.get(pool_key, 0)
    _FRAME_SURFACE_CURSOR[pool_key] = slot + 1
    key = (size, flags, slot)
    surface = _FRAME_SURFACE_POOL.pop(key, None)
    if surface is None:
        surface = pygame.Surface(size, flags)
    _FRAME_SURFACE_POOL[key] = surface
    while len(_FRAME_SURFACE_POOL) > 160:
        _FRAME_SURFACE_POOL.pop(next(iter(_FRAME_SURFACE_POOL)))
    surface.fill((0, 0, 0, 0) if flags & pygame.SRCALPHA else (0, 0, 0))
    return surface


def get_glow(radius, color=GREEN):
    """Halo radial translúcido (se genera una vez por radio y color)."""
    radius = max(4, int(radius))
    key = (radius, color)
    glow = _GLOW_CACHE.get(key)
    if glow is None:
        glow = pygame.Surface((radius * 2, radius * 2), pygame.SRCALPHA)
        for r in range(radius, 0, -1):
            alpha = int(120 * (1.0 - r / radius) ** 1.2)
            pygame.draw.circle(glow, (color[0], color[1], color[2], alpha), (radius, radius), r)
        if len(_GLOW_CACHE) >= 16:
            _GLOW_CACHE.pop(next(iter(_GLOW_CACHE)))
        _GLOW_CACHE[key] = glow
    return glow


def get_shade(size, alpha=175):
    """Velo oscuro a pantalla completa, reutilizado entre fotogramas."""
    key = (tuple(size), alpha)
    shade = _SHADE_CACHE.get(key)
    if shade is None:
        shade = pygame.Surface(size, pygame.SRCALPHA)
        shade.fill((0, 0, 0, alpha))
        if len(_SHADE_CACHE) >= 6:
            _SHADE_CACHE.pop(next(iter(_SHADE_CACHE)))
        _SHADE_CACHE[key] = shade
    return shade


def cached_text(font, text, color):
    """Texto renderizado en caché (las fuentes de get_font viven para siempre)."""
    key = (id(font), text, color)
    surface = _TEXT_CACHE.get(key)
    if surface is None:
        surface = font.render(text, True, color)
        if len(_TEXT_CACHE) >= 400:
            _TEXT_CACHE.clear()
        _TEXT_CACHE[key] = surface
    return surface


def cached_wrap(font, text, max_width):
    key = (id(font), text, max_width)
    lines = _WRAP_CACHE.get(key)
    if lines is None:
        lines = wrap_text(font, text, max_width)
        if len(_WRAP_CACHE) >= 64:
            _WRAP_CACHE.clear()
        _WRAP_CACHE[key] = lines
    return lines


# -----------------------------------------------------------------------------
# GEOMETRÍA DE LA ESQUINA SUPERIOR DERECHA (reloj, Wi-Fi, batería). La comparten
# el dibujo y la detección de clic del ratón, así que nunca se desalinean.
# -----------------------------------------------------------------------------
def hud_clock_text() -> str:
    return datetime.now().strftime("%H:%M")


def hud_wifi_geometry(width, fonts, scale):
    """(clock_x, right_y, wifi_x, icon_y) de la esquina superior derecha."""
    y = int(28 * scale)
    right_y = y + int(8 * scale)
    clock_w = fonts["clock"].size(hud_clock_text())[0]
    clock_x = width - clock_w - int(45 * scale)
    icon_y = right_y + int(11 * scale)
    wifi_x = clock_x - int(22 * scale)
    return clock_x, right_y, wifi_x, icon_y


def hud_wifi_rect(width, fonts, scale):
    """Rectángulo clicable del icono de Wi-Fi."""
    _clock_x, _right_y, wifi_x, icon_y = hud_wifi_geometry(width, fonts, scale)
    half_w = int(15 * scale)
    half_h = int(16 * scale)
    return pygame.Rect(wifi_x - half_w, icon_y - int(4 * scale) - half_h, half_w * 2, half_h * 2)


def draw_profile_hud(screen, fonts, internet_ok, controller_connected, scale,
                     focus_area="carousel", top_index=0, user_name=DEFAULT_PROFILE,
                     avatar=None, gamerscore=0, wifi_tip=None):
    width, height = screen.get_size()
    x = int(46 * scale)
    y = int(28 * scale)
    avatar_r = int(19 * scale)
    if avatar is not None:
        screen.blit(avatar, (x, y))
        pygame.draw.circle(
            screen, PROFILE_ACCENT, (x + avatar_r, y + avatar_r),
            avatar_r, max(1, int(2 * scale)),
        )
    else:
        pygame.draw.circle(
            screen, PROFILE_ACCENT, (x + avatar_r, y + avatar_r), avatar_r,
        )
        pygame.draw.circle(screen, SURFACE, (x + avatar_r, y + avatar_r), avatar_r, max(1, int(2 * scale)))
        letter_font = get_font(int(17 * scale), True)
        letter = cached_text(letter_font, (user_name[:1] or "T").upper(), WHITE)
        screen.blit(letter, letter.get_rect(center=(x + avatar_r, y + avatar_r)))

    name_font = fonts["name"]
    name_surface = cached_text(name_font, user_name, WHITE)
    screen.blit(name_surface, (x + int(47 * scale), y + int(1 * scale)))
    tag_font = fonts["tag"]
    tag = cached_text(tag_font, "ULTIMATE", TAG_TEXT)
    tag_rect = pygame.Rect(x + int(47 * scale) + name_surface.get_width() + int(10 * scale), y + int(3 * scale), tag.get_width() + int(9 * scale), tag.get_height() + int(3 * scale))
    rounded_rect(screen, TAG_BG, tag_rect, max(2, int(3 * scale)))
    screen.blit(tag, (tag_rect.left + int(4 * scale), tag_rect.top + int(1 * scale)))
    score = cached_text(fonts["small"], f"◉ {int(gamerscore):,}G", MUTED)
    screen.blit(score, (x + int(47 * scale), y + int(22 * scale)))

    # Accesos rápidos de la barra superior (se navegan con flechas / mando).
    center_x = width // 2 - int((len(TOP_BUTTONS) - 1) * 25 * scale)
    for index, (icon_key, label) in enumerate(TOP_BUTTONS):
        cx = center_x + index * int(50 * scale)
        cy = y + avatar_r
        selected = (focus_area == "top" and top_index == index)
        pygame.draw.circle(screen, SURFACE_ALT if selected else SURFACE, (cx, cy), int(17 * scale))
        if selected:
            pygame.draw.circle(screen, GREEN, (cx, cy), int(20 * scale), max(2, int(2 * scale)))
        icon = get_icon(icon_key, max(12, int(22 * scale)))
        if icon is not None:
            screen.blit(icon, icon.get_rect(center=(cx, cy)))
        if selected:
            tip = cached_text(fonts["small"], label, WHITE)
            screen.blit(tip, tip.get_rect(center=(cx, cy + int(33 * scale))))

    clock_x, right_y, wifi_x, icon_y = hud_wifi_geometry(width, fonts, scale)
    clock_surface = cached_text(fonts["clock"], hud_clock_text(), WHITE)
    screen.blit(clock_surface, (clock_x, right_y))

    # Icono de Wi-Fi interactivo: con el foco (mando / teclado / ratón) se resalta.
    wifi_selected = (focus_area == "top" and top_index == TOP_WIFI_INDEX)
    wifi_color = GREEN if internet_ok else ERROR_RED
    if wifi_selected:
        wifi_center = (wifi_x, icon_y - int(4 * scale))
        glow = get_glow(int(30 * scale))
        screen.blit(glow, glow.get_rect(center=wifi_center))
        pygame.draw.circle(screen, EMERALD, wifi_center, int(14 * scale))
        pygame.draw.circle(screen, GREEN, wifi_center, int(14 * scale), max(2, int(2 * scale)))
        wifi_color = WHITE
    for radius in (int(5 * scale), int(9 * scale), int(13 * scale)):
        radius = max(3, radius)
        arc_rect = pygame.Rect(
            wifi_x - radius, icon_y - radius,
            radius * 2, radius * 2,
        )
        pygame.draw.arc(
            screen, wifi_color, arc_rect, math.radians(42), math.radians(138),
            max(1, int(2 * scale)),
        )
    pygame.draw.circle(screen, wifi_color, (wifi_x, icon_y + int(3 * scale)),
                       max(1, int(2 * scale)))
    if wifi_selected:
        tip = cached_text(fonts["small"], wifi_tip or "Red Wi-Fi", WHITE)
        tip_rect = tip.get_rect(center=(wifi_x, y + avatar_r + int(33 * scale)))
        tip_rect.right = min(tip_rect.right, width - int(12 * scale))
        screen.blit(tip, tip_rect)

    # Estado del mando: silenciado cuando no hay joystick conectado.
    pad_color = GREEN if controller_connected else (105, 117, 124)
    pad_x = wifi_x - int(29 * scale)
    pad_y = icon_y - int(4 * scale)
    pad_rect = pygame.Rect(
        pad_x - int(10 * scale), pad_y - int(6 * scale),
        max(12, int(20 * scale)), max(8, int(12 * scale)),
    )
    rounded_rect(screen, SURFACE_ALT, pad_rect, max(3, int(4 * scale)))
    rounded_rect(screen, pad_color, pad_rect, max(3, int(4 * scale)),
                 max(1, int(1.5 * scale)))
    pygame.draw.line(
        screen, pad_color,
        (pad_x - int(6 * scale), pad_y),
        (pad_x - int(2 * scale), pad_y),
        max(1, int(1.5 * scale)),
    )
    pygame.draw.line(
        screen, pad_color,
        (pad_x - int(4 * scale), pad_y - int(2 * scale)),
        (pad_x - int(4 * scale), pad_y + int(2 * scale)),
        max(1, int(1.5 * scale)),
    )
    pygame.draw.circle(
        screen, pad_color, (pad_x + int(4 * scale), pad_y - int(1 * scale)),
        max(1, int(1.5 * scale)),
    )

def draw_toast(screen, label, elapsed, scale):
    width, _ = screen.get_size()
    toast_w = min(int(470 * scale), width - int(40 * scale))
    toast_h = int(58 * scale)
    x = (width - toast_w) // 2
    y = int(106 * scale)
    rect = pygame.Rect(x, y, toast_w, toast_h)
    rounded_rect(screen, SURFACE, rect, int(24 * scale))
    rounded_rect(screen, GREEN, rect, int(24 * scale), max(1, int(2 * scale)))
    center = (x + int(31 * scale), y + toast_h // 2)
    pygame.draw.circle(screen, SURFACE_ALT, center, int(14 * scale), max(1, int(2 * scale)))
    angle = elapsed * 5.2
    orbit = (
        center[0] + int(math.cos(angle) * 13 * scale),
        center[1] + int(math.sin(angle) * 13 * scale),
    )
    pygame.draw.circle(screen, GREEN, orbit, max(3, int(4 * scale)))
    message = f"CARGANDO {label.upper()}..."
    font = fit_font(pygame.font, message, toast_w - int(85 * scale), int(16 * scale))
    text = cached_text(font, message, WHITE)
    screen.blit(text, (x + int(57 * scale), y + (toast_h - text.get_height()) // 2))


def wrap_text(font, text, max_width):
    result = []
    for paragraph in text.split("\n"):
        current = ""
        for word in paragraph.split(" "):
            # Las rutas largas se trocean para que nunca se salgan del panel.
            while font.size(word)[0] > max_width and len(word) > 1:
                cut = len(word)
                while cut > 1 and font.size(word[:cut])[0] > max_width:
                    cut -= 1
                if current:
                    result.append(current)
                    current = ""
                result.append(word[:cut])
                word = word[cut:]
            candidate = word if not current else current + " " + word
            if font.size(candidate)[0] <= max_width:
                current = candidate
            else:
                if current:
                    result.append(current)
                current = word
        result.append(current)
    return result


def draw_notice(screen, fonts, notice, scale):
    title, message_lines = notice
    width, height = screen.get_size()
    shade = get_shade((width, height), SHADE_ALPHA)
    screen.blit(shade, (0, 0))

    panel_w = min(int(700 * scale), width - int(60 * scale))
    pad = int(28 * scale)
    text_w = panel_w - pad * 2
    title_surface = cached_text(fonts["notice_title"], title, WHITE)
    body_font = fonts["notice_body"]
    body_lines = []
    for line in message_lines:
        body_lines.extend(wrap_text(body_font, line, text_w))
    line_h = body_font.get_linesize()
    footer = cached_text(fonts["help"], "ENTER / A: CONTINUAR", MUTED)

    panel_h = (
        pad * 2 + title_surface.get_height() + int(14 * scale)
        + line_h * len(body_lines) + int(22 * scale) + footer.get_height()
    )
    rect = pygame.Rect(0, 0, panel_w, panel_h)
    rect.center = (width // 2, height // 2)
    rounded_rect(screen, SURFACE, rect, int(16 * scale))
    rounded_rect(screen, AMBER, rect, int(16 * scale), max(2, int(2 * scale)))

    y = rect.top + pad
    screen.blit(title_surface, (rect.left + pad, y))
    y += title_surface.get_height() + int(14 * scale)
    for line in body_lines:
        if line.strip():
            screen.blit(cached_text(body_font, line, MUTED), (rect.left + pad, y))
        y += line_h
    y += int(22 * scale)
    screen.blit(footer, (rect.left + pad, y))


def draw_confirm(screen, fonts, confirm, scale):
    width, height = screen.get_size()
    shade = get_shade((width, height), SHADE_ALPHA)
    screen.blit(shade, (0, 0))

    options = confirm["options"]
    title_surface = cached_text(fonts["notice_title"], confirm["title"], WHITE)
    body_font = fonts["notice_body"]
    pad = int(26 * scale)
    panel_w = min(int(520 * scale), width - int(60 * scale))
    row_h = body_font.get_linesize() + int(18 * scale)
    gap = int(8 * scale)
    line_h = body_font.get_linesize()
    lines = []
    for line in confirm.get("lines", []):
        lines.extend(wrap_text(body_font, line, panel_w - pad * 2))
    footer = cached_text(
        fonts["help"], "ENTER / A: ACEPTAR     ESC / B: CANCELAR", MUTED
    )

    panel_h = (
        pad * 2 + title_surface.get_height() + int(10 * scale) + line_h * len(lines)
        + int(14 * scale) + len(options) * (row_h + gap) + int(10 * scale) + footer.get_height()
    )
    rect = pygame.Rect(0, 0, panel_w, panel_h)
    rect.center = (width // 2, height // 2)
    rounded_rect(screen, SURFACE, rect, int(16 * scale))
    rounded_rect(screen, GREEN, rect, int(16 * scale), max(2, int(2 * scale)))

    y = rect.top + pad
    screen.blit(title_surface, (rect.left + pad, y))
    y += title_surface.get_height() + int(10 * scale)
    for line in lines:
        if line.strip():
            screen.blit(cached_text(body_font, line, MUTED), (rect.left + pad, y))
        y += line_h
    y += int(14 * scale)
    for index, (label, _action) in enumerate(options):
        row = pygame.Rect(rect.left + pad, y, panel_w - pad * 2, row_h)
        selected = (index == confirm["index"])
        rounded_rect(screen, GREEN if selected else SURFACE_ALT, row, int(10 * scale))
        text = cached_text(body_font, label, ON_ACCENT if selected else WHITE)
        screen.blit(text, (row.left + int(16 * scale), row.centery - text.get_height() // 2))
        y += row_h + gap
    y += int(10 * scale)
    screen.blit(footer, (rect.left + pad, y))


def draw_settings(screen, fonts, title, rows, selected, scale):
    width, height = screen.get_size()
    shade = get_shade((width, height), SHADE_ALPHA)
    screen.blit(shade, (0, 0))

    body_font = fonts["notice_body"]
    title_surface = cached_text(fonts["notice_title"], title, WHITE)
    pad = int(26 * scale)
    panel_w = min(int(620 * scale), width - int(60 * scale))
    row_h = body_font.get_linesize() + int(16 * scale)
    gap = int(6 * scale)
    footer = cached_text(
        fonts["help"], "IZQ / DER: CAMBIAR     ENTER / A: ELEGIR     ESC / B: VOLVER",
        MUTED,
    )
    panel_h = (
        pad * 2 + title_surface.get_height() + int(14 * scale)
        + len(rows) * (row_h + gap) + int(10 * scale) + footer.get_height()
    )
    rect = pygame.Rect(0, 0, panel_w, panel_h)
    rect.center = (width // 2, height // 2)
    rounded_rect(screen, SURFACE, rect, int(16 * scale))
    rounded_rect(screen, GREEN, rect, int(16 * scale), max(2, int(2 * scale)))

    y = rect.top + pad
    screen.blit(title_surface, (rect.left + pad, y))
    y += title_surface.get_height() + int(14 * scale)
    for index, (label, value, action, adjustable) in enumerate(rows):
        row = pygame.Rect(rect.left + pad, y, panel_w - pad * 2, row_h)
        is_sel = (index == selected)
        rounded_rect(screen, GREEN if is_sel else SURFACE_ALT, row, int(10 * scale))
        label_color = ON_ACCENT if is_sel else (WHITE if action is not None else MUTED)
        text = cached_text(body_font, label, label_color)
        screen.blit(text, (row.left + int(16 * scale), row.centery - text.get_height() // 2))
        if value:
            shown = f"<  {value}  >" if (adjustable and is_sel) else str(value)
            value_color = ON_ACCENT if is_sel else (WHITE if LIGHT_THEME else FOCUS)
            value_surface = cached_text(body_font, shown, value_color)
            screen.blit(value_surface, (
                row.right - int(16 * scale) - value_surface.get_width(),
                row.centery - value_surface.get_height() // 2,
            ))
        y += row_h + gap
    y += int(10 * scale)
    screen.blit(footer, (rect.left + pad, y))


GUIDE_PRESENTATION_PAGES = ("welcome", "controls", "portable")
GUIDE_PAGES = GUIDE_PRESENTATION_PAGES


def draw_guide_presentation(panel, fonts, page, scale, first_run=False):
    """Renderiza páginas informativas con texto y superficies cacheados."""
    width, height = panel.get_size()
    pad = int(28 * scale)
    title = cached_text(fonts["notice_title"], "TORBOX360  •  TORMER360", WHITE)
    panel.blit(title, (pad, int(22 * scale)))

    tabs = (
        ("welcome", "Bienvenida"),
        ("controls", "Controles"),
        ("portable", "Portabilidad"),
    )
    tab_y = int(68 * scale)
    tab_gap = int(8 * scale)
    tab_x = pad
    for tab_page, label in tabs:
        tab_surface = cached_text(fonts["small"], label, ON_ACCENT if page == tab_page else WHITE)
        tab_rect = pygame.Rect(
            tab_x, tab_y, tab_surface.get_width() + int(22 * scale),
            tab_surface.get_height() + int(12 * scale),
        )
        rounded_rect(
            panel, GREEN if page == tab_page else SURFACE_ALT,
            tab_rect, int(8 * scale),
        )
        panel.blit(
            tab_surface,
            (tab_rect.left + int(11 * scale),
             tab_rect.centery - tab_surface.get_height() // 2),
        )
        tab_x = tab_rect.right + tab_gap

    content_top = tab_y + int(52 * scale)
    content_bottom = height - int(54 * scale)
    content_width = width - pad * 2
    if page == "welcome":
        heading = "Bienvenido a tu consola"
        intro = (
            "Torbox360 convierte una PC instalada dentro de la carcasa original "
            "de una Xbox 360 en una consola portable: conectala a cualquier TV "
            "o monitor y disfrutá de una experiencia pensada para navegar con "
            "mando, sin depender de mouse ni teclado. Conserva la esencia visual "
            "de Xbox con la potencia y libertad de Windows."
        )
        cards = [
            ("1  •  Encendé", "Torbox360 se abre sobre Windows y presenta una interfaz de consola lista para usar."),
            ("2  •  Navegá", "Usá el joystick para recorrer el dashboard y abrir todas las secciones."),
            ("3  •  Elegí", "Accedé a Xbox Cloud Gaming, Xenia, juegos locales y YouTube TV."),
            ("4  •  Disfrutá", "La música ambiental y los accesos rápidos completan la experiencia NXE."),
        ]
    elif page == "controls":
        heading = "Controles y atajos"
        intro = "Todo lo esencial está al alcance del mando o del teclado; la Guía integrada también se puede recorrer con flechas."
        cards = [
            ("Navegación", "Cruceta o flechas: moverse por el dashboard, las listas y las páginas de esta guía."),
            ("Abrir y volver", "A / Enter: abrir o confirmar. B / Esc: volver; en una aplicación activa, regresar al launcher."),
            ("Música", "LB / RB, N o Tab: cambiar a la pista anterior o siguiente mientras estás en el dashboard."),
            ("Guía y ajustes", "Botón Guía o G: abrir/cerrar esta guía. Elegí Ajustes en la barra superior para configurar el launcher."),
            ("Cerrar aplicación", "Mantené Back + Start durante 1,5 segundos para cerrar el juego o la aplicación activa."),
            ("Volumen", "En la Guía rápida podés pausar la música y ajustar por separado el volumen maestro y el de música."),
        ]
    else:
        heading = "Llevá tu consola a cualquier lugar"
        intro = "Unos pasos simples ayudan a que el equipo sea cómodo y confiable dentro de una carcasa Xbox 360 modificada."
        cards = [
            ("Conectá el mando", "Emparejá el control Xbox por USB o Bluetooth antes de iniciar Torbox360. También podés navegar con un teclado."),
            ("Potencia y temperaturas", "Dejá libres las rejillas. Elegí Mejor rendimiento si priorizás potencia; Equilibrado o Mejor eficiencia energética ayuda a reducir consumo y calor."),
            (("Archivos y APK", "Abrí la tarjeta Archivos / Android del dashboard para explorar carpetas, instalar un .apk o buscar tus ROMs.")
             if IS_ANDROID else
             ("Volvé al escritorio", "Abrí la tarjeta Modo Windows Dev del dashboard para salir de la experiencia de consola y usar el escritorio tradicional de Windows 11.")),
            ("Prepará el viaje", "Conectá la PC a la TV o monitor por HDMI, revisá el audio y llevá el mando y su cable o cargador."),
        ]

    heading_surface = cached_text(fonts["bottom"], heading, WHITE)
    panel.blit(heading_surface, (pad, content_top))
    intro_font = fonts["notice_body"]
    intro_y = content_top + heading_surface.get_height() + int(9 * scale)
    intro_lines = cached_wrap(intro_font, intro, content_width)
    line_height = intro_font.get_linesize()
    for line in intro_lines[:3]:
        panel.blit(cached_text(intro_font, line, MUTED), (pad, intro_y))
        intro_y += line_height

    cards_top = intro_y + int(14 * scale)
    gap_x = int(12 * scale)
    gap_y = int(10 * scale)
    card_width = (content_width - gap_x) // 2
    card_rows = (len(cards) + 1) // 2
    card_area_height = max(1, content_bottom - cards_top)
    card_height = max(
        int(74 * scale),
        (card_area_height - gap_y * max(0, card_rows - 1)) // max(1, card_rows),
    )
    for index, (card_title, description) in enumerate(cards):
        col, row = index % 2, index // 2
        rect = pygame.Rect(
            pad + col * (card_width + gap_x),
            cards_top + row * (card_height + gap_y),
            card_width, card_height,
        )
        rounded_rect(panel, (*SURFACE_ALT, 246), rect, int(10 * scale))
        rounded_rect(panel, (*FOCUS, 180), rect, int(10 * scale), max(1, int(scale)))
        card_title_surface = cached_text(fonts["small"], card_title, GREEN)
        panel.blit(card_title_surface, (
            rect.left + int(14 * scale), rect.top + int(11 * scale),
        ))
        body_font = fonts["hint"]
        body_lines = cached_wrap(
            body_font, description, rect.width - int(28 * scale),
        )
        body_y = rect.top + int(14 * scale) + card_title_surface.get_height()
        for line in body_lines[:3]:
            line_surface = cached_text(body_font, line, WHITE)
            if body_y + line_surface.get_height() > rect.bottom - int(6 * scale):
                break
            panel.blit(line_surface, (rect.left + int(14 * scale), body_y))
            body_y += body_font.get_linesize()

    if page == "portable":
        footer_text = (
            "← / → o LB / RB: CAMBIAR PÁGINA     A / ENTER: COMENZAR"
            if first_run else
            "← / → o LB / RB: CAMBIAR PÁGINA     B / ESC: VOLVER"
        )
    else:
        footer_text = (
            "← / → o LB / RB: CAMBIAR PÁGINA     A / ENTER: SIGUIENTE     B / ESC: VOLVER"
        )
    footer = cached_text(fonts["hint"], footer_text, MUTED)
    panel.blit(footer, (
        pad, height - int(24 * scale) - footer.get_height(),
    ))


def draw_quick_guide(screen, fonts, guide, scale, user_name, gamerscore,
                     profile_data, volume_state, music_player):
    """Guía de bienvenida y accesos rápidos del sistema."""
    width, height = screen.get_size()
    shade = get_shade((width, height), SHADE_ALPHA // 2)
    screen.blit(shade, (0, 0))

    presentation = guide.get("page") in GUIDE_PRESENTATION_PAGES
    panel_w = min(
        int((960 if presentation else 470) * scale),
        width - int((48 if presentation else 28) * scale),
    )
    panel_h = height - int(32 * scale)
    panel = frame_surface((panel_w, panel_h), pygame.SRCALPHA)
    pygame.draw.rect(panel, (*SURFACE, 238), panel.get_rect(),
                     border_radius=int(16 * scale))
    pygame.draw.rect(panel, (*GREEN, 230), panel.get_rect(),
                     width=max(2, int(2 * scale)),
                     border_radius=int(16 * scale))
    if presentation:
        draw_guide_presentation(
            panel, fonts, guide["page"], scale,
            first_run=guide.get("first_run", False),
        )
        screen.blit(
            panel,
            ((width - panel_w) // 2, (height - panel_h) // 2),
        )
        return
    pad = int(24 * scale)
    title = cached_text(fonts["notice_title"], "GUÍA RÁPIDA", WHITE)
    panel.blit(title, (pad, pad))
    name = cached_text(fonts["bottom"], user_name, WHITE)
    panel.blit(name, (pad, pad + title.get_height() + int(9 * scale)))
    badge = cached_text(fonts["tag"], "ULTIMATE", TAG_TEXT)
    badge_rect = pygame.Rect(
        pad + name.get_width() + int(9 * scale),
        pad + title.get_height() + int(10 * scale),
        badge.get_width() + int(10 * scale),
        badge.get_height() + int(4 * scale),
    )
    rounded_rect(panel, TAG_BG, badge_rect, max(2, int(3 * scale)))
    panel.blit(badge, (badge_rect.left + int(5 * scale), badge_rect.top + int(2 * scale)))
    score = cached_text(fonts["small"], f"{int(gamerscore):,} G  •  Gamerscore", MUTED)
    panel.blit(score, (pad, badge_rect.bottom + int(8 * scale)))
    music_label = ellipsize(
        fonts["small"], "♫ " + music_player.title, panel_w - pad * 2,
    )
    music_surface = cached_text(fonts["small"], music_label, MUTED)
    panel.blit(music_surface, (pad, badge_rect.bottom + int(25 * scale)))

    divider_y = badge_rect.bottom + int(47 * scale)
    pygame.draw.line(panel, (*FOCUS, 220), (pad, divider_y),
                     (panel_w - pad, divider_y), max(1, int(scale)))
    row_y = divider_y + int(14 * scale)
    row_h = max(int(36 * scale), fonts["small"].get_linesize() + int(11 * scale))
    gap = int(4 * scale)

    if guide.get("page") == "achievements":
        rows = []
        unlocked = set(
            profile_data.get("profiles", {}).get(user_name, {}).get("unlocked", [])
        )
        for key, (achievement_title, points) in ACHIEVEMENTS.items():
            rows.append((key, achievement_title, points, key in unlocked))
        for index, (key, label, points, is_unlocked) in enumerate(rows):
            rect = pygame.Rect(pad, row_y, panel_w - pad * 2, row_h)
            pygame.draw.rect(panel, (*SURFACE_ALT, 245), rect,
                             border_radius=max(4, int(8 * scale)))
            marker = "✓" if is_unlocked else "·"
            color = GREEN if is_unlocked else MUTED
            status = cached_text(fonts["notice_body"], marker, color)
            panel.blit(status, (rect.left + int(11 * scale),
                                rect.centery - status.get_height() // 2))
            label_font = fonts["small"]
            shown = ellipsize(label_font, label, rect.width - int(100 * scale))
            text = cached_text(label_font, shown, WHITE if is_unlocked else MUTED)
            panel.blit(text, (rect.left + int(35 * scale),
                              rect.centery - text.get_height() // 2))
            points_text = cached_text(fonts["small"], f"{points} G", color)
            panel.blit(points_text, (rect.right - points_text.get_width() - int(10 * scale),
                                     rect.centery - points_text.get_height() // 2))
            row_y += row_h + gap
        footer_text = "ESC / B / GUÍA: VOLVER"
    else:
        rows = [
            ("achievements", "Logros"),
            ("volume", "Volumen maestro"),
            ("music_previous", "Música: anterior"),
            (
                "music_toggle",
                "Música: reproducir" if music_player.paused_by_user or not music_player.ready
                else "Música: pausar",
            ),
            ("music_next", "Música: siguiente"),
            ("music_volume", "Volumen de música"),
            ("home", "Volver a Inicio"),
            ("close", "Cerrar aplicación activa"),
            ("exit", "Salir de Torbox360"),
        ]
        volume = volume_state or {"level": 50, "muted": False}
        music_volume = int(round(music_player.volume * 100))
        for index, (action, label) in enumerate(rows):
            has_slider = action in ("volume", "music_volume")
            rect = pygame.Rect(pad, row_y, panel_w - pad * 2,
                               row_h + (int(25 * scale) if has_slider else 0))
            selected = index == guide.get("index", 0)
            fill = (*GREEN, 255) if selected else (*SURFACE_ALT, 238)
            pygame.draw.rect(panel, fill, rect, border_radius=max(4, int(8 * scale)))
            text_color = ON_ACCENT if selected else WHITE
            text = cached_text(fonts["small"], label, text_color)
            panel.blit(text, (rect.left + int(11 * scale),
                              rect.top + int(6 * scale)))
            if has_slider:
                value = (
                    int(volume.get("level", 50)) if action == "volume"
                    else music_volume
                )
                value_label = (
                    "MUDO" if volume.get("muted") else f"{value}%"
                ) if action == "volume" else f"{value}%"
                value_surface = cached_text(fonts["small"], value_label, text_color)
                panel.blit(value_surface, (
                    rect.right - value_surface.get_width() - int(12 * scale),
                    rect.top + int(7 * scale),
                ))
                bar = pygame.Rect(
                    rect.left + int(14 * scale),
                    rect.bottom - int(12 * scale),
                    rect.width - int(28 * scale),
                    max(4, int(6 * scale)),
                )
                pygame.draw.rect(panel, SURFACE if selected else FOCUS,
                                 bar, border_radius=max(2, int(3 * scale)))
                fill_w = int(bar.width * max(0, min(100, value)) / 100)
                if fill_w:
                    pygame.draw.rect(
                        panel, GREEN_DARK if selected else GREEN,
                        pygame.Rect(bar.left, bar.top, fill_w, bar.height),
                        border_radius=max(2, int(3 * scale)),
                    )
            row_y += rect.height + gap
        footer_text = "FLECHAS: MOVER  •  IZQ / DER: AJUSTAR VOLUMEN  •  A: ELEGIR"

    footer_lines = wrap_text(
        fonts["hint"], footer_text, panel_w - pad * 2
    )
    footer_y = panel_h - pad - len(footer_lines) * fonts["hint"].get_linesize()
    for line in footer_lines:
        surface = cached_text(fonts["hint"], line, MUTED)
        panel.blit(surface, (pad, footer_y))
        footer_y += fonts["hint"].get_linesize()
    screen.blit(panel, (int(14 * scale), int(16 * scale)))


def draw_textinput(screen, fonts, ti, scale):
    width, height = screen.get_size()
    shade = get_shade((width, height), SHADE_ALPHA)
    screen.blit(shade, (0, 0))

    body_font = fonts["notice_body"]
    title_surface = cached_text(fonts["notice_title"], ti["title"], WHITE)
    pad = int(26 * scale)
    panel_w = min(int(620 * scale), width - int(60 * scale))
    inner_w = panel_w - pad * 2
    gap = int(6 * scale)
    key_h = body_font.get_linesize() + int(12 * scale)
    box_h = body_font.get_linesize() + int(18 * scale)
    hint_font = fonts["small"]
    hint_lines = wrap_text(
        hint_font,
        "TECLADO: escribí y ENTER acepta, ESC cancela.  MANDO: A elige, X borra, START acepta, B cancela.",
        inner_w,
    )
    rows_total = len(KB_ROWS) + 1
    panel_h = (
        pad * 2 + title_surface.get_height() + int(12 * scale) + box_h + int(14 * scale)
        + rows_total * (key_h + gap) + int(6 * scale) + len(hint_lines) * hint_font.get_linesize()
    )
    rect = pygame.Rect(0, 0, panel_w, panel_h)
    rect.center = (width // 2, height // 2)
    rounded_rect(screen, SURFACE, rect, int(16 * scale))
    rounded_rect(screen, GREEN, rect, int(16 * scale), max(2, int(2 * scale)))

    y = rect.top + pad
    screen.blit(title_surface, (rect.left + pad, y))
    y += title_surface.get_height() + int(12 * scale)

    box = pygame.Rect(rect.left + pad, y, inner_w, box_h)
    rounded_rect(screen, SURFACE_ALT, box, int(10 * scale))
    rounded_rect(screen, FOCUS, box, int(10 * scale), max(1, int(2 * scale)))
    caret = "_" if int(time.monotonic() * 2) % 2 == 0 else " "
    typed = cached_text(body_font, ti["text"] + caret, WHITE)
    screen.blit(typed, (box.left + int(14 * scale), box.centery - typed.get_height() // 2))
    y += box_h + int(14 * scale)

    for row_index in range(rows_total):
        is_special = row_index == len(KB_ROWS)
        keys = KB_SPECIAL if is_special else list(KB_ROWS[row_index])
        key_w = (inner_w - gap * (len(keys) - 1)) / len(keys)
        for col_index, key in enumerate(keys):
            key_rect = pygame.Rect(
                int(rect.left + pad + col_index * (key_w + gap)), y, int(key_w), key_h
            )
            is_sel = (ti["row"] == row_index and ti["col"] == col_index)
            label = key if is_special else (key.upper() if ti["shift"] else key)
            active_shift = is_special and col_index == 0 and ti["shift"]
            rounded_rect(screen, GREEN if is_sel else SURFACE_ALT, key_rect, int(8 * scale))
            if active_shift and not is_sel:
                rounded_rect(screen, GREEN, key_rect, int(8 * scale), max(1, int(2 * scale)))
            surface = cached_text(body_font, label, ON_ACCENT if is_sel else WHITE)
            screen.blit(surface, surface.get_rect(center=key_rect.center))
        y += key_h + gap
    y += int(6 * scale) - gap
    for line in hint_lines:
        screen.blit(cached_text(hint_font, line, FOCUS), (rect.left + pad, y))
        y += hint_font.get_linesize()


def draw_onboarding(screen, fonts, state, scale):
    width, height = screen.get_size()
    screen.blit(get_shade((width, height), 205), (0, 0))
    panel_w = min(int(850 * scale), width - int(48 * scale))
    panel_h = min(int(700 * scale), height - int(36 * scale))
    rect = pygame.Rect(0, 0, panel_w, panel_h)
    rect.center = (width // 2, height // 2)
    rounded_rect(screen, SURFACE, rect, int(18 * scale))
    rounded_rect(screen, GREEN, rect, int(18 * scale), max(2, int(2 * scale)))
    pad = int(28 * scale)
    title = cached_text(fonts["notice_title"], "Bienvenido a Torbox360", WHITE)
    screen.blit(title, (rect.left + pad, rect.top + pad))
    subtitle = cached_text(
        fonts["small"], "Configurá tu perfil para empezar. Podés escribir con el teclado o usar el teclado virtual.",
        MUTED,
    )
    screen.blit(subtitle, (rect.left + pad, rect.top + pad + title.get_height() + int(7 * scale)))

    content_y = rect.top + pad + title.get_height() + int(38 * scale)
    controls = [
        ("name", "Gamertag", state["name"] or "Jugador360"),
        ("avatar", "Avatar", state["avatar_label"]),
        ("accent", "Color de acento", ONBOARDING_ACCENTS[state["accent_index"]][0]),
    ]
    row_h = int(42 * scale)
    for index, (key, label, value) in enumerate(controls):
        row = pygame.Rect(rect.left + pad, content_y + index * (row_h + int(7 * scale)),
                          panel_w - pad * 2, row_h)
        selected = state["focus"] == key
        rounded_rect(screen, GREEN if selected else SURFACE_ALT, row, int(8 * scale))
        fg = ON_ACCENT if selected else WHITE
        left = cached_text(fonts["small"], label, fg)
        value = ellipsize(fonts["small"], value, int(row.width * 0.58))
        right = cached_text(fonts["small"], value, fg)
        screen.blit(left, (row.left + int(12 * scale), row.centery - left.get_height() // 2))
        screen.blit(right, (row.right - right.get_width() - int(12 * scale),
                            row.centery - right.get_height() // 2))
        if key == "avatar" and state["avatar_path"] is not None:
            preview = circle_image(state["avatar_path"], int(34 * scale), check_mtime=False)
            if preview is not None:
                screen.blit(preview, (row.right - right.get_width() - int(57 * scale),
                                      row.centery - preview.get_height() // 2))
        elif key == "accent":
            color = ONBOARDING_ACCENTS[state["accent_index"]][1]
            pygame.draw.circle(screen, color, (row.right - int(18 * scale), row.centery),
                               max(5, int(9 * scale)))

    keyboard_y = content_y + 3 * (row_h + int(7 * scale)) + int(8 * scale)
    key_h = max(int(34 * scale), fonts["small"].get_linesize() + int(8 * scale))
    gap = int(5 * scale)
    for row_index in range(len(KB_ROWS) + 1):
        keys = KB_SPECIAL if row_index == len(KB_ROWS) else list(KB_ROWS[row_index])
        key_w = (panel_w - pad * 2 - gap * (len(keys) - 1)) / len(keys)
        for col_index, key in enumerate(keys):
            key_rect = pygame.Rect(
                int(rect.left + pad + col_index * (key_w + gap)),
                keyboard_y + row_index * (key_h + gap),
                int(key_w), key_h,
            )
            selected = (
                state["focus"] == "keyboard"
                and state["key_row"] == row_index and state["key_col"] == col_index
            )
            rounded_rect(screen, GREEN if selected else SURFACE_ALT, key_rect,
                         max(3, int(6 * scale)))
            label = key if row_index == len(KB_ROWS) else (
                key.upper() if state["shift"] else key
            )
            surface = cached_text(fonts["small"], label, ON_ACCENT if selected else WHITE)
            screen.blit(surface, surface.get_rect(center=key_rect.center))

    confirm_y = keyboard_y + (len(KB_ROWS) + 1) * (key_h + gap) + int(7 * scale)
    confirm = pygame.Rect(rect.left + pad, confirm_y, panel_w - pad * 2, row_h)
    selected = state["focus"] == "confirm"
    rounded_rect(screen, GREEN if selected else SURFACE_ALT, confirm, int(9 * scale))
    confirm_text = cached_text(
        fonts["notice_body"], "CONFIRMAR Y ENTRAR AL DASHBOARD",
        ON_ACCENT if selected else WHITE,
    )
    screen.blit(confirm_text, confirm_text.get_rect(center=confirm.center))
    if state.get("error"):
        error = cached_text(fonts["small"], state["error"], ERROR_RED)
        screen.blit(error, error.get_rect(center=(
            rect.centerx, confirm.bottom + int(12 * scale) + error.get_height() // 2,
        )))
    footer = cached_text(
        fonts["hint"], "FLECHAS: NAVEGAR  •  ENTER / A: ELEGIR  •  TECLADO: ESCRIBIR  •  ESC / B: SALIR",
        MUTED,
    )
    screen.blit(footer, footer.get_rect(center=(rect.centerx, rect.bottom - pad // 2)))


def draw_picker(screen, fonts, pk, scale, preview):
    width, height = screen.get_size()
    shade = get_shade((width, height), SHADE_ALPHA)
    screen.blit(shade, (0, 0))

    body_font = fonts["notice_body"]
    small_font = fonts["small"]
    title_surface = cached_text(fonts["notice_title"], "Foto de perfil", WHITE)
    pad = int(26 * scale)
    panel_w = min(int(820 * scale), width - int(60 * scale))
    preview_size = int(150 * scale)
    list_w = panel_w - pad * 3 - preview_size
    row_h = body_font.get_linesize() + int(14 * scale)
    gap = int(6 * scale)
    footer = cached_text(
        fonts["help"], "ARRIBA / ABAJO: ELEGIR     ENTER / A: USAR     ESC / B: CANCELAR",
        MUTED,
    )
    list_h = PICKER_ROWS * (row_h + gap)
    panel_h = pad * 2 + title_surface.get_height() + int(14 * scale) + max(list_h, preview_size + int(40 * scale)) + int(10 * scale) + footer.get_height()
    rect = pygame.Rect(0, 0, panel_w, panel_h)
    rect.center = (width // 2, height // 2)
    rounded_rect(screen, SURFACE, rect, int(16 * scale))
    rounded_rect(screen, GREEN, rect, int(16 * scale), max(2, int(2 * scale)))

    y0 = rect.top + pad
    screen.blit(title_surface, (rect.left + pad, y0))
    y0 += title_surface.get_height() + int(14 * scale)

    entries = pk["entries"]
    y = y0
    for pos in range(pk["scroll"], min(len(entries), pk["scroll"] + PICKER_ROWS)):
        label, path = entries[pos]
        row = pygame.Rect(rect.left + pad, y, list_w, row_h)
        is_sel = (pos == pk["index"])
        rounded_rect(screen, GREEN if is_sel else SURFACE_ALT, row, int(10 * scale))
        text_color = ON_ACCENT if is_sel else WHITE
        if path is None:
            name_text, tag_text = "Sin foto (usar la inicial)", ""
        else:
            name_text, tag_text = path.name, label
        tag_surface = cached_text(
            small_font, tag_text,
            ON_ACCENT if is_sel else (WHITE if LIGHT_THEME else FOCUS),
        ) if tag_text else None
        tag_w = tag_surface.get_width() + int(10 * scale) if tag_surface else 0
        shown = ellipsize(body_font, name_text, list_w - int(28 * scale) - tag_w)
        text = cached_text(body_font, shown, text_color)
        screen.blit(text, (row.left + int(14 * scale), row.centery - text.get_height() // 2))
        if tag_surface:
            screen.blit(tag_surface, (row.right - int(12 * scale) - tag_surface.get_width(), row.centery - tag_surface.get_height() // 2))
        y += row_h + gap
    if len(entries) == 1:
        hint = wrap_text(small_font, "No se encontraron imágenes. Copiá una (PNG, JPG o WEBP) a la carpeta Avatares o descargala a Descargas.", list_w)
        for line in hint:
            screen.blit(cached_text(small_font, line, MUTED), (rect.left + pad, y + int(4 * scale)))
            y += small_font.get_linesize()

    px = rect.right - pad - preview_size
    box = pygame.Rect(px, y0, preview_size, preview_size)
    pygame.draw.circle(screen, SURFACE_ALT, box.center, preview_size // 2)
    if preview is not None:
        screen.blit(preview, box.topleft)
    pygame.draw.circle(screen, GREEN, box.center, preview_size // 2, max(2, int(3 * scale)))
    caption = cached_text(small_font, "Vista previa", MUTED)
    screen.blit(caption, caption.get_rect(center=(box.centerx, box.bottom + int(18 * scale))))
    screen.blit(footer, (rect.left + pad, rect.bottom - pad - footer.get_height()))


# -----------------------------------------------------------------------------
# GESTOR DE REDES WI-FI: dibujo del modal, del teclado de contraseñas y del aviso.
# -----------------------------------------------------------------------------
def draw_spinner(screen, center, radius, now, scale, color=GREEN):
    """Anillo con un punto orbitando (mismo estilo que el aviso de carga)."""
    pygame.draw.circle(screen, SURFACE_ALT, center, radius, max(1, int(2 * scale)))
    angle = now * 5.2
    orbit = (center[0] + int(math.cos(angle) * radius), center[1] + int(math.sin(angle) * radius))
    pygame.draw.circle(screen, color, orbit, max(2, int(radius * 0.32)))


def draw_signal_bars(screen, x, cy, percent, scale, color_on, color_off):
    """Cuatro barras de señal; devuelve el ancho ocupado."""
    lit = 0 if percent <= 0 else (1 if percent < 25 else (2 if percent < 50 else (3 if percent < 75 else 4)))
    bar_w = max(3, int(4 * scale))
    gap = max(1, int(2 * scale))
    max_h = max(8, int(18 * scale))
    for i in range(4):
        h = max(3, int(max_h * (i + 1) / 4))
        bar = pygame.Rect(x + i * (bar_w + gap), cy + max_h // 2 - h, bar_w, h)
        pygame.draw.rect(screen, color_on if i < lit else color_off, bar, border_radius=max(1, int(scale)))
    return 4 * bar_w + 3 * gap


def draw_lock_icon(screen, cx, cy, size, color):
    body = pygame.Rect(0, 0, size, int(size * 0.72))
    body.center = (cx, cy + int(size * 0.14))
    pygame.draw.rect(screen, color, body, border_radius=max(1, size // 6))
    shackle = pygame.Rect(0, 0, int(size * 0.62), int(size * 0.82))
    shackle.midbottom = (cx, body.top + max(1, size // 10))
    pygame.draw.arc(screen, color, shackle, 0.0, math.pi, max(1, size // 7))


def draw_refresh_icon(screen, cx, cy, radius, color, spin, scale):
    """Flecha circular; gira mientras se buscan redes."""
    rect = pygame.Rect(0, 0, radius * 2, radius * 2)
    rect.center = (cx, cy)
    start = spin
    end = spin + 4.6
    width = max(2, int(2 * scale))
    pygame.draw.arc(screen, color, rect, start, end, width)
    px = cx + math.cos(end) * radius
    py = cy - math.sin(end) * radius
    tx, ty = -math.sin(end), -math.cos(end)          # tangente (sentido del giro)
    nx, ny = math.cos(end), -math.sin(end)           # normal (hacia fuera)
    size = max(4, radius * 0.75)
    pygame.draw.polygon(screen, color, [
        (px + tx * size, py + ty * size),
        (px + nx * size * 0.7, py + ny * size * 0.7),
        (px - nx * size * 0.7, py - ny * size * 0.7),
    ])


def draw_status_icon(screen, kind, cx, cy, radius, now, scale):
    """Icono de estado: busy (spinner), ok (check), err (cruz) o info (punto)."""
    width = max(2, int(2.5 * scale))
    if kind == "busy":
        draw_spinner(screen, (cx, cy), radius, now, scale)
    elif kind == "ok":
        pygame.draw.circle(screen, GREEN, (cx, cy), radius, max(1, int(2 * scale)))
        pygame.draw.lines(screen, GREEN, False, [
            (cx - radius * 0.45, cy + radius * 0.02),
            (cx - radius * 0.1, cy + radius * 0.4),
            (cx + radius * 0.5, cy - radius * 0.38),
        ], width)
    elif kind == "err":
        pygame.draw.circle(screen, ERROR_RED, (cx, cy), radius, max(1, int(2 * scale)))
        d = radius * 0.42
        pygame.draw.line(screen, ERROR_RED, (cx - d, cy - d), (cx + d, cy + d), width)
        pygame.draw.line(screen, ERROR_RED, (cx - d, cy + d), (cx + d, cy - d), width)
    else:
        pygame.draw.circle(screen, MUTED, (cx, cy), max(2, radius // 3))


def _wifi_status_color(kind):
    return {"ok": GREEN, "err": ERROR_RED, "busy": WHITE}.get(kind, MUTED)


def _draw_chip(screen, font, text, right, cy, fg, bg, scale):
    """Etiqueta redondeada alineada a la derecha; devuelve su borde izquierdo."""
    label = cached_text(font, text, fg)
    pad_x = max(5, int(7 * scale))
    rect = pygame.Rect(0, 0, label.get_width() + pad_x * 2, label.get_height() + max(2, int(3 * scale)))
    rect.midright = (right, cy)
    rounded_rect(screen, bg, rect, rect.height // 2)
    screen.blit(label, label.get_rect(center=rect.center))
    return rect.left


def draw_wifi(screen, fonts, ui, snap, scale):
    """Modal de redes Wi-Fi (lista) o teclado de contraseña, según ui["mode"]."""
    width, height = screen.get_size()
    now = time.monotonic()
    screen.blit(get_shade((width, height)), (0, 0))
    hits = []
    ui["hits"] = hits
    if ui["mode"] == "keyboard":
        _draw_wifi_keyboard(screen, fonts, ui, scale, hits, now)
        return

    body = fonts["notice_body"]
    title_font = fonts["notice_title"]
    small = fonts["small"]
    pad = int(26 * scale)
    panel_w = min(int(760 * scale), width - int(60 * scale))
    inner_w = panel_w - pad * 2
    row_h = body.get_linesize() + int(16 * scale)
    gap = int(6 * scale)
    nets = snap["networks"]
    hint_text = (
        "A / ENTER: ABRIR CONFIGURACIÓN DE RED     F5: ACTUALIZAR     B / ESC: CERRAR"
        if snap["ethernet"] and not nets else
        "ARRIBA / ABAJO: ELEGIR     A / ENTER: CONECTAR     Y / F5: ACTUALIZAR     "
        "X / SUPR: OLVIDAR     B / ESC: CERRAR"
    )
    hint_lines = cached_wrap(small, hint_text, inner_w)
    title_h = title_font.get_linesize()
    sub_h = small.get_linesize()
    status_h = body.get_linesize() + int(6 * scale)
    fixed = (pad * 2 + title_h + sub_h + int(16 * scale) + row_h + gap + int(8 * scale)
             + status_h + int(8 * scale) + len(hint_lines) * small.get_linesize())
    visible = clamp((int(height * 0.92) - fixed) // (row_h + gap), 3, WIFI_VISIBLE_ROWS)
    ui["visible"] = visible
    panel_h = fixed + visible * (row_h + gap)
    rect = pygame.Rect(0, 0, panel_w, panel_h)
    rect.center = (width // 2, height // 2)
    rounded_rect(screen, SURFACE, rect, int(16 * scale))
    rounded_rect(screen, GREEN, rect, int(16 * scale), max(2, int(2 * scale)))

    x0 = rect.left + pad
    y = rect.top + pad

    # Cabecera: título + indicador animado de búsqueda.
    screen.blit(cached_text(title_font, "Redes Wi-Fi", WHITE), (x0, y))
    dots = "." * (1 + int(now * 3) % 3)
    if snap["scanning"]:
        slot_w = small.size("Buscando redes...")[0]
        lx = rect.right - pad - slot_w
        label = cached_text(small, "Buscando redes" + dots, WHITE)
        screen.blit(label, (lx, y + (title_h - label.get_height()) // 2))
        draw_spinner(screen, (lx - int(16 * scale), y + title_h // 2), max(5, int(8 * scale)), now, scale)
    elif snap["scanned"] and nets:
        label = cached_text(small, f"{len(nets)} redes encontradas", MUTED)
        screen.blit(label, (rect.right - pad - label.get_width(), y + (title_h - label.get_height()) // 2))
    y += title_h
    if snap["current"]:
        signal = f"  ({snap['signal']}%)" if snap["signal"] else ""
        sub = cached_text(small, f"Conectado a: {snap['current']}{signal}", GREEN)
    elif snap["ethernet"]:
        sub = cached_text(small, "Conexión Ethernet activa", GREEN)
    else:
        sub = cached_text(small, "Sin conexión Wi-Fi", MUTED)
    screen.blit(sub, (x0, y))
    y += sub_h + int(16 * scale)

    # Botón «Actualizar lista» (índice 0).
    refresh = pygame.Rect(x0, y, inner_w, row_h)
    is_sel = ui["index"] == 0
    rounded_rect(screen, GREEN if is_sel else SURFACE_ALT, refresh, int(10 * scale))
    fg = ON_ACCENT if is_sel else WHITE
    icon_r = max(6, int(8 * scale))
    draw_refresh_icon(screen, refresh.left + int(16 * scale) + icon_r, refresh.centery, icon_r, fg,
                      -now * 4.0 if snap["scanning"] else 0.6, scale)
    label = cached_text(body, "Buscando redes..." if snap["scanning"] else "Actualizar lista", fg)
    screen.blit(label, (refresh.left + int(16 * scale) + icon_r * 2 + int(12 * scale),
                        refresh.centery - label.get_height() // 2))
    hits.append((refresh, "refresh", None))
    y += row_h + gap + int(8 * scale)

    # Lista de redes con desplazamiento.
    list_top = y
    more = len(nets) > visible
    row_w = inner_w - (int(14 * scale) if more else 0)
    current_cf = snap["current"].casefold()
    for i in range(visible):
        net_index = ui["scroll"] + i
        if net_index >= len(nets):
            break
        net = nets[net_index]
        row = pygame.Rect(x0, list_top + i * (row_h + gap), row_w, row_h)
        selected = ui["index"] == net_index + 1
        connected = bool(current_cf) and net["ssid"].casefold() == current_cf
        saved = net["ssid"].casefold() in snap["profiles"]
        rounded_rect(screen, GREEN if selected else (GREEN_DARK if connected else SURFACE_ALT),
                     row, int(10 * scale))
        dark = ON_ACCENT
        fg = dark if selected else WHITE
        bars_w = draw_signal_bars(
            screen, row.left + int(16 * scale), row.centery, net["signal"], scale,
            dark if selected else WHITE, GREEN_DARK if selected else FOCUS,
        )
        right = row.right - int(16 * scale)
        sec = cached_text(small, net["label"], dark if selected else FOCUS)
        right -= sec.get_width()
        screen.blit(sec, (right, row.centery - sec.get_height() // 2))
        if net["kind"] != "open":
            lock_size = max(8, int(11 * scale))
            right -= lock_size + int(8 * scale)
            draw_lock_icon(screen, right + lock_size // 2, row.centery - int(1 * scale), lock_size,
                           dark if selected else FOCUS)
        right -= int(10 * scale)
        if saved:
            right = _draw_chip(screen, small, "GUARDADA", right, row.centery,
                               GREEN if selected else FOCUS,
                               dark if selected else SURFACE, scale) - int(6 * scale)
        if connected:
            right = _draw_chip(screen, small, "CONECTADA", right, row.centery,
                               GREEN if selected else WHITE,
                               dark if selected else GREEN_DARK, scale) - int(6 * scale)
        text_x = row.left + int(16 * scale) + bars_w + int(14 * scale)
        name = ellipsize(body, net["ssid"], max(int(40 * scale), right - text_x))
        label = cached_text(body, name, fg)
        screen.blit(label, (text_x, row.centery - label.get_height() // 2))
        hits.append((row, "net", net_index))

    list_h = visible * (row_h + gap) - gap
    if not nets:
        area = pygame.Rect(x0, list_top, inner_w, list_h)
        if snap["ethernet"]:
            ethernet_label = cached_text(body, snap["ethernet"][0], GREEN)
            screen.blit(
                ethernet_label,
                ethernet_label.get_rect(center=(area.centerx, area.centery - row_h // 2)),
            )
            button = pygame.Rect(
                area.left, area.centery + int(8 * scale), area.width, row_h,
            )
            selected = ui["index"] == 1
            rounded_rect(
                screen, GREEN if selected else SURFACE_ALT, button, int(10 * scale),
            )
            button_label = cached_text(
                body, "Abrir Configuración de Red de Windows",
                ON_ACCENT if selected else WHITE,
            )
            screen.blit(button_label, button_label.get_rect(center=button.center))
            hits.append((button, "network_settings", None))
        elif snap["scanning"] or not snap["scanned"]:
            draw_spinner(screen, (area.centerx, area.centery - int(20 * scale)), max(10, int(18 * scale)),
                         now, scale)
            msg = cached_text(body, "Buscando redes" + dots, WHITE)
            screen.blit(msg, msg.get_rect(center=(area.centerx, area.centery + int(26 * scale))))
        elif snap["error"]:
            lines = cached_wrap(body, snap["error"], inner_w - int(40 * scale))
            top = area.centery - len(lines) * body.get_linesize() // 2
            for k, line in enumerate(lines):
                surf = cached_text(body, line, AMBER)
                screen.blit(surf, surf.get_rect(midtop=(area.centerx, top + k * body.get_linesize())))
        else:
            msg = cached_text(body, "No se encontraron redes cercanas.", WHITE)
            screen.blit(msg, msg.get_rect(center=(area.centerx, area.centery - int(8 * scale))))
            tip = cached_text(small, "Elegí «Actualizar lista» para volver a buscar.", MUTED)
            screen.blit(tip, tip.get_rect(center=(area.centerx, area.centery + int(18 * scale))))
    elif more:
        track = pygame.Rect(rect.right - pad // 2 - int(3 * scale), list_top,
                            max(3, int(4 * scale)), list_h)
        rounded_rect(screen, SURFACE_ALT, track, track.width // 2)
        thumb_h = max(int(24 * scale), list_h * visible // len(nets))
        span = max(1, len(nets) - visible)
        thumb_y = track.top + (list_h - thumb_h) * ui["scroll"] // span
        rounded_rect(screen, GREEN, pygame.Rect(track.left, thumb_y, track.width, thumb_h), track.width // 2)
    y = list_top + visible * (row_h + gap)

    # Franja de estado (conectando / éxito / error) y ayuda de controles.
    status = None
    if snap["connecting"]:
        status = (f"Conectando a {snap['connecting']}...", "busy")
    else:
        stat = ui.get("status")
        if stat and (stat["until"] is None or now < stat["until"]):
            status = (stat["text"], stat["kind"])
    if status is None:
        if snap["ethernet"]:
            status = (
                first_line(snap["error"]) or "Conexión por cable disponible.",
                "info",
            )
        else:
            status = ("Las redes con candado piden contraseña.", "info")
    text, kind = status
    radius = max(6, int(8 * scale))
    draw_status_icon(screen, kind, x0 + radius, y + status_h // 2, radius, now, scale)
    surf = cached_text(body, ellipsize(body, text, inner_w - radius * 2 - int(14 * scale)),
                       _wifi_status_color(kind) if kind != "info" else MUTED)
    screen.blit(surf, (x0 + radius * 2 + int(10 * scale), y + (status_h - surf.get_height()) // 2))
    y += status_h + int(8 * scale)
    for line in hint_lines:
        screen.blit(cached_text(small, line, FOCUS), (x0, y))
        y += small.get_linesize()


def _draw_wifi_keyboard(screen, fonts, ui, scale, hits, now):
    """Teclado virtual para la contraseña (mando / teclado / ratón)."""
    width, height = screen.get_size()
    kb = ui["kb"]
    net = kb["net"]
    body = fonts["notice_body"]
    title_font = fonts["notice_title"]
    small = fonts["small"]
    pad = int(26 * scale)
    panel_w = min(int(700 * scale), width - int(60 * scale))
    inner_w = panel_w - pad * 2
    gap = int(6 * scale)
    key_h = body.get_linesize() + int(12 * scale)
    box_h = body.get_linesize() + int(18 * scale)
    char_rows = len(WIFI_KB_LAYERS[0])
    rows_total = char_rows + 1
    hint_lines = cached_wrap(
        small,
        "MANDO: A ESCRIBE   X BORRA   Y VER CLAVE   START CONECTA   B VUELVE.     "
        "TECLADO: ESCRIBÍ, ENTER CONECTA, ESC VUELVE.",
        inner_w,
    )
    title_h = title_font.get_linesize()
    sub_h = small.get_linesize()
    err_h = small.get_linesize() + int(4 * scale)
    panel_h = (pad * 2 + title_h + sub_h + int(12 * scale) + box_h + int(6 * scale) + err_h
               + rows_total * (key_h + gap) + int(6 * scale) + len(hint_lines) * small.get_linesize())
    rect = pygame.Rect(0, 0, panel_w, panel_h)
    rect.center = (width // 2, height // 2)
    rounded_rect(screen, SURFACE, rect, int(16 * scale))
    rounded_rect(screen, GREEN, rect, int(16 * scale), max(2, int(2 * scale)))

    x0 = rect.left + pad
    y = rect.top + pad
    title = ellipsize(title_font, f"Contraseña de {net['ssid']}", inner_w)
    screen.blit(cached_text(title_font, title, WHITE), (x0, y))
    y += title_h
    need = WIFI_MIN_PSK if net.get("kind") == "psk" else 1
    count = len(kb["text"])
    sub = cached_text(small, f"Seguridad {net['label']}   •   {count} caracteres   •   "
                             f"mínimo {need}, máximo {WIFI_MAX_PSK}", MUTED)
    screen.blit(sub, (x0, y))
    y += sub_h + int(12 * scale)

    box = pygame.Rect(x0, y, inner_w, box_h)
    rounded_rect(screen, SURFACE_ALT, box, int(10 * scale))
    rounded_rect(screen, GREEN, box, int(10 * scale), max(1, int(2 * scale)))
    text = kb["text"]
    if kb["show"]:
        shown = text
    else:
        shown = "•" * len(text)
        if text and now - kb["typed_at"] < 1.0:      # revela solo la última letra
            shown = "•" * (len(text) - 1) + text[-1]
    caret = "_" if int(now * 2) % 2 == 0 else " "
    shown += caret
    while len(shown) > 1 and body.size(shown)[0] > box.width - int(28 * scale):
        shown = shown[1:]
    typed = cached_text(body, shown, WHITE)
    screen.blit(typed, (box.left + int(14 * scale), box.centery - typed.get_height() // 2))
    y += box_h + int(6 * scale)
    if kb["error"]:
        screen.blit(cached_text(small, ellipsize(small, kb["error"], inner_w), ERROR_RED), (x0, y))
    y += err_h

    layer = kb["layer"]
    for row_index in range(rows_total):
        is_special = row_index == char_rows
        keys = WIFI_KB_SPECIAL if is_special else list(WIFI_KB_LAYERS[layer][row_index])
        key_w = (inner_w - gap * (len(keys) - 1)) / len(keys)
        for col_index, key in enumerate(keys):
            key_rect = pygame.Rect(int(x0 + col_index * (key_w + gap)), y, int(key_w), key_h)
            is_sel = kb["row"] == row_index and kb["col"] == col_index
            active = False
            accent = False
            if is_special:
                label = {
                    "shift": "Mayús", "sym": "abc" if layer == 2 else "?123",
                    "space": "Espacio", "back": "Borrar",
                    "show": "Ocultar" if kb["show"] else "Ver", "ok": "Conectar",
                }[key]
                active = (key == "shift" and layer == 1) or (key == "sym" and layer == 2)
                accent = key == "ok"
            else:
                label = key
            if is_sel:
                fill = GREEN
            elif accent:
                fill = EMERALD
            else:
                fill = SURFACE_ALT
            rounded_rect(screen, fill, key_rect, int(8 * scale))
            if active and not is_sel:
                rounded_rect(screen, GREEN, key_rect, int(8 * scale), max(1, int(2 * scale)))
            surf = cached_text(body, label, ON_ACCENT if is_sel else WHITE)
            screen.blit(surf, surf.get_rect(center=key_rect.center))
            hits.append((key_rect, "key", (row_index, col_index)))
        y += key_h + gap
    y += int(6 * scale) - gap
    for line in hint_lines:
        screen.blit(cached_text(small, line, FOCUS), (x0, y))
        y += small.get_linesize()


def draw_wifi_toast(screen, fonts, toast, scale, y_offset=0):
    """Aviso flotante de estado Wi-Fi (se ve con el modal cerrado)."""
    width, _ = screen.get_size()
    now = time.monotonic()
    toast_w = min(int(540 * scale), width - int(40 * scale))
    toast_h = int(58 * scale)
    x = (width - toast_w) // 2
    y = int(106 * scale) + y_offset
    rect = pygame.Rect(x, y, toast_w, toast_h)
    kind = toast["kind"]
    rounded_rect(screen, SURFACE, rect, int(24 * scale))
    rounded_rect(screen, ERROR_RED if kind == "err" else GREEN, rect, int(24 * scale), max(1, int(2 * scale)))
    radius = max(8, int(14 * scale))
    draw_status_icon(screen, kind, x + int(31 * scale), y + toast_h // 2, radius, now, scale)
    font = fonts["bottom"]
    text = ellipsize(font, toast["text"], toast_w - int(85 * scale))
    surf = cached_text(font, text, WHITE)
    screen.blit(surf, (x + int(57 * scale), y + (toast_h - surf.get_height()) // 2))


def draw_music_toast(screen, fonts, toast, scale):
    """Toast breve de la pista que acaba de comenzar."""
    if time.monotonic() >= toast["until"]:
        return
    width, _height = screen.get_size()
    text = "♫  Reproduciendo: " + str(toast["title"])
    font = fonts["small"]
    text = ellipsize(font, text, int(390 * scale))
    label = cached_text(font, text, WHITE)
    pad_x = int(16 * scale)
    panel_w = min(width - int(32 * scale), label.get_width() + pad_x * 2)
    panel_h = int(44 * scale)
    rect = pygame.Rect(
        width - panel_w - int(28 * scale), int(78 * scale), panel_w, panel_h,
    )
    rounded_rect(screen, SURFACE, rect, int(14 * scale))
    rounded_rect(
        screen, GREEN, rect, int(14 * scale), max(1, int(1.5 * scale)),
    )
    screen.blit(
        label,
        (rect.left + pad_x, rect.top + (panel_h - label.get_height()) // 2),
    )


def make_fonts(scale):
    cache_key = round(float(scale), 4)
    cached = _FONT_SETS.get(cache_key)
    if cached is not None:
        return cached
    fonts = {
        "name": get_font(max(12, int(15 * scale)), True),
        "tag": get_font(max(8, int(9 * scale)), True),
        "small": get_font(max(10, int(12 * scale)), True),
        "clock": get_font(max(12, int(15 * scale)), True),
        "bottom": get_font(max(13, int(16 * scale)), True),
        "startup_title": get_font(max(24, int(36 * scale)), True),
        "startup_subtitle": get_font(max(10, int(13 * scale)), True),
        "hint": get_font(max(9, int(11 * scale))),
        "help": get_font(max(11, int(13 * scale)), True),
        "notice_title": get_font(max(16, int(24 * scale)), True),
        "notice_body": get_font(max(12, int(16 * scale))),
    }
    for size in range(10, max(10, int(17 * scale)) + 1):
        get_font(size, True)
    get_font(10, True, "Arial")
    if len(_FONT_SETS) >= 16:
        _FONT_SETS.pop(next(iter(_FONT_SETS)))
    _FONT_SETS[cache_key] = fonts
    return fonts


def draw_achievement_banner(screen, fonts, toast, scale):
    """Banner flotante animado de logro, situado sobre el borde inferior."""
    if not toast:
        return
    elapsed = max(0.0, time.monotonic() - toast.get("started", 0.0))
    duration = 4.2
    if elapsed >= duration:
        return
    width, height = screen.get_size()
    progress_in = clamp(elapsed / 0.28, 0.0, 1.0)
    progress_out = clamp((duration - elapsed) / 0.35, 0.0, 1.0)
    alpha = int(255 * min(progress_in, progress_out))
    panel_w = min(int(500 * scale), width - int(36 * scale))
    panel_h = int(78 * scale)
    slide = int((1.0 - _ease_out(progress_in)) * panel_h)
    rect = pygame.Rect((width - panel_w) // 2, height - panel_h - int(28 * scale) + slide,
                       panel_w, panel_h)
    panel = frame_surface((panel_w, panel_h), pygame.SRCALPHA)
    pygame.draw.rect(panel, (8, 15, 12, alpha), panel.get_rect(), border_radius=int(14 * scale))
    pygame.draw.rect(panel, (68, 214, 44, alpha), panel.get_rect(),
                     width=max(2, int(2 * scale)), border_radius=int(14 * scale))
    # Trofeo verde dibujado con primitives (sin dependencia de assets).
    cx, cy = int(38 * scale), panel_h // 2
    trophy_color = (100, 235, 80, alpha)
    cup = pygame.Rect(cx - int(11 * scale), cy - int(15 * scale),
                      int(22 * scale), int(19 * scale))
    pygame.draw.rect(panel, trophy_color, cup, border_radius=max(2, int(3 * scale)))
    pygame.draw.arc(panel, trophy_color,
                    pygame.Rect(cx - int(20 * scale), cy - int(13 * scale),
                                int(14 * scale), int(18 * scale)),
                    math.radians(80), math.radians(280), max(2, int(3 * scale)))
    pygame.draw.arc(panel, trophy_color,
                    pygame.Rect(cx + int(6 * scale), cy - int(13 * scale),
                                int(14 * scale), int(18 * scale)),
                    math.radians(-100), math.radians(100), max(2, int(3 * scale)))
    pygame.draw.rect(panel, trophy_color,
                     pygame.Rect(cx - int(2 * scale), cy + int(4 * scale),
                                 int(4 * scale), int(11 * scale)))
    pygame.draw.rect(panel, trophy_color,
                     pygame.Rect(cx - int(10 * scale), cy + int(14 * scale),
                                 int(20 * scale), max(2, int(4 * scale))),
                     border_radius=max(1, int(2 * scale)))
    title = cached_text(fonts["small"], "LOGRO DESBLOQUEADO", GREEN)
    name_font = fonts["bottom"]
    name = ellipsize(name_font, str(toast.get("title", "Logro")),
                     panel_w - int(150 * scale))
    name_surface = cached_text(name_font, name, WHITE)
    panel.blit(title, (int(72 * scale), int(12 * scale)))
    panel.blit(name_surface, (int(72 * scale), int(34 * scale)))
    points = cached_text(fonts["bottom"], f"+{int(toast.get('points', 0))}G",
                         GREEN)
    panel.blit(points, (panel_w - points.get_width() - int(18 * scale),
                        (panel_h - points.get_height()) // 2))
    panel.set_alpha(alpha)
    screen.blit(panel, rect.topleft)


def draw_game_gallery(screen, fonts, scale, games, selected_index, cover_images,
                      user_name, gamerscore, internet_ok=False, controller_connected=False):
    """Galería de ocho títulos por página, navegable desde teclado o gamepad."""
    width, height = screen.get_size()
    draw_topographic_background(screen, time.monotonic() * 0.22, scale)
    draw_profile_hud(screen, fonts, internet_ok, controller_connected, scale,
                     "carousel", 0, user_name, None, gamerscore)
    title_font = fonts["notice_title"]
    heading = cached_text(title_font, "EXPLORAR TUS JUEGOS", WHITE)
    screen.blit(heading, (int(48 * scale), int(105 * scale)))
    subtitle = cached_text(
        fonts["small"], f"{len(games)} juego(s) detectado(s)  •  Juegos / Emuladores / Xenia",
        MUTED,
    )
    screen.blit(subtitle, (int(50 * scale), int(145 * scale)))
    margin = int(48 * scale)
    gap = int(18 * scale)
    columns, page_size = 4, 8
    card_w = max(90, (width - 2 * margin - gap * (columns - 1)) // columns)
    card_h = min(int(height * 0.255), int(card_w * 0.94))
    first_y = int(height * 0.215)
    page_start = (selected_index // page_size) * page_size if games else 0
    for local_index in range(page_size):
        game_index = page_start + local_index
        if game_index >= len(games):
            break
        row, col = divmod(local_index, columns)
        rect = pygame.Rect(margin + col * (card_w + gap),
                           first_y + row * (card_h + int(25 * scale)),
                           card_w, card_h)
        item = games[game_index]
        key = (item.cover_key or item.title).casefold()
        draw_cover_card(
            screen, rect, item.title, cover_images.get(key),
            selected=(game_index == selected_index),
            focused=(game_index == selected_index), scale=scale,
            seed=game_index, show_title=True, icon_key="xenia" if item.kind == "xenia_game" else "browse",
        )
    if not games:
        empty = cached_text(fonts["bottom"], "No se encontraron juegos compatibles.", WHITE)
        screen.blit(empty, empty.get_rect(center=(width // 2, height // 2)))
        hint = cached_text(
            fonts["hint"],
            f"Copiá juegos en {GAMES_DIR} o agregá archivos .xex / .iso a Xenia/content.",
            MUTED,
        )
        screen.blit(hint, hint.get_rect(center=(width // 2, height // 2 + int(38 * scale))))
    else:
        page_count = (len(games) + page_size - 1) // page_size
        page_now = selected_index // page_size + 1
        page_text = cached_text(fonts["small"], f"PÁGINA {page_now}/{page_count}", MUTED)
        screen.blit(page_text, (width - page_text.get_width() - margin, int(145 * scale)))
    hint = cached_text(
        fonts["help"], "FLECHAS / MANDO: MOVER     A / ENTER: ABRIR     B / ESC: VOLVER",
        WHITE,
    )
    hint_rect = hint.get_rect(center=(width // 2, height - int(27 * scale)))
    screen.blit(hint, hint_rect)


def draw_dashboard(
    screen, fonts, scale, items, selected_index, focus_area,
    cover_images, internet_ok, controller_connected, now,
    launch_state, bottom_index, top_index=0,
    user_name=DEFAULT_PROFILE, animate=True, avatar=None, gamerscore=0,
    wifi_tip=None,
):
    width, height = screen.get_size()
    draw_topographic_background(screen, now if animate else 0.0, scale)
    draw_profile_hud(screen, fonts, internet_ok, controller_connected, scale,
                     focus_area, top_index, user_name, avatar, gamerscore, wifi_tip)

    margin = int(45 * scale)
    large_w = int(215 * scale)
    large_h = int(220 * scale)
    small_w = int(148 * scale)
    small_h = int(148 * scale)
    bottom_y = int(height * 0.65)
    large_gap = int(18 * scale)
    large_y = bottom_y - large_h - large_gap
    small_y = bottom_y - small_h - large_gap

    # Carrusel: el elemento seleccionado queda fijado a la izquierda.
    visible_x = margin
    for offset, item_index in enumerate(range(selected_index, len(items))):
        item = items[item_index]
        if offset == 0:
            rect = pygame.Rect(visible_x, large_y, large_w, large_h)
            key = (item.cover_key or item.title).casefold()
            image = cover_images.get(key)
            draw_cover_card(
                screen, rect, item.title, image, selected=True,
                focused=(focus_area == "carousel"), scale=scale,
                seed=item_index, show_title=True, icon_key=item.cover_key,
            )
            visible_x += large_w + int(15 * scale)
        else:
            if visible_x + small_w > width - margin:
                break
            rect = pygame.Rect(visible_x, small_y, small_w, small_h)
            key = (item.cover_key or item.title).casefold()
            image = cover_images.get(key)
            draw_cover_card(
                screen, rect, item.title, image, selected=False,
                scale=scale, seed=item_index, show_title=False, icon_key=item.cover_key,
            )
            visible_x += small_w + int(13 * scale)

    if len(items) <= BUILTIN_CARDS:
        empty_font = fonts["hint"]
        empty = cached_text(empty_font, f"Agregá juegos en {GAMES_DIR}", MUTED)
        screen.blit(empty, (margin, bottom_y - int(7 * scale)))

    # Cuatro tarjetas inferiores fijas.
    gap = int(15 * scale)
    card_w = int((width - 2 * margin - 4 * gap) / 5)
    card_h = int(height * 0.215)
    bottom_cards = [
        ("Explorar tus juegos", "browse", None),
        (("Archivos / Android", "android", None) if IS_ANDROID
         else ("Modo Windows Dev", "windows", None)),
        ("Logros", "achievements", "TROFEOS"),
        ("YouTube TV", "youtube", "TV"),
        ("Apagar Consola", "system", "SISTEMA"),
    ]
    for index, (title, key, tag) in enumerate(bottom_cards):
        x = margin + index * (card_w + gap)
        rect = pygame.Rect(x, bottom_y, card_w, card_h)
        image = cover_images.get(key)
        draw_cover_card(
            screen, rect, title, image,
            selected=(focus_area == "bottom" and bottom_index == index),
            focused=(focus_area == "bottom" and bottom_index == index),
            scale=scale, seed=10 + index, show_title=True, tag=tag, icon_key=key,
        )

    if launch_state["active"]:
        elapsed = max(0.0, time.monotonic() - launch_state["started"])
        draw_toast(screen, launch_state["label"], elapsed, scale)

    hint = cached_text(
        fonts["help"], "FLECHAS / MANDO: NAVEGAR     ENTER / A: SELECCIONAR",
        WHITE,
    )
    hint_pos = (margin, height - hint.get_height() - int(18 * scale))
    pad = max(6, int(8 * scale))
    plate = frame_surface((hint.get_width() + pad * 2, hint.get_height() + pad), pygame.SRCALPHA)
    pygame.draw.rect(plate, (*SURFACE, 200), plate.get_rect(), border_radius=max(4, int(8 * scale)))
    screen.blit(plate, (hint_pos[0] - pad, hint_pos[1] - pad // 2))
    screen.blit(hint, hint_pos)


def warm_render_resources(screen, scale, items):
    """Prepara los recursos de tamaño fijo antes de iniciar el bucle principal."""
    width, height = screen.get_size()
    large = (max(1, int(215 * scale)), max(1, int(220 * scale)))
    small = (max(1, int(148 * scale)), max(1, int(148 * scale)))
    margin = int(45 * scale)
    gap = int(15 * scale)
    bottom = (
        max(1, int((width - 2 * margin - 4 * gap) / 5)),
        max(1, int(height * 0.215)),
    )
    gallery_margin = int(48 * scale)
    gallery_gap = int(18 * scale)
    gallery_card_w = max(90, (width - 2 * gallery_margin - gallery_gap * 3) // 4)
    gallery = (
        gallery_card_w,
        min(int(height * 0.255), int(gallery_card_w * 0.94)),
    )
    small_gap = int(13 * scale)
    remaining = width - margin - (margin + large[0] + int(15 * scale))
    small_count = max(
        0, 1 + (remaining - small[0]) // max(1, small[0] + small_gap),
    )
    dashboard_layout = {large: 1, small: small_count, bottom: 5}
    gallery_layout = {gallery: 8}
    surface_sizes = {}
    for size, count in dashboard_layout.items():
        surface_sizes[size] = count
    for size, count in gallery_layout.items():
        surface_sizes[size] = max(surface_sizes.get(size, 0), count)
    icon_sizes = {max(12, int(22 * scale))}
    for size, count in surface_sizes.items():
        icon_sizes.add(max(8, int(min(size) * 0.56)))
        rounded_mask(size, max(5, int(10 * scale)))
        for _ in range(count):
            frame_surface(size, pygame.SRCALPHA)
    title_sizes = range(11, max(11, int(17 * scale)) + 1)
    title_bars = {
        max(int(42 * scale), get_font(size, True).get_linesize() + int(16 * scale))
        for size in title_sizes
    }
    for size in (large, bottom, gallery):
        for title_bar in title_bars:
            art_height = size[1] - min(title_bar, size[1] // 2)
            icon_sizes.add(max(8, int(min(size[0], art_height) * 0.56)))
    guide_size = (min(int(470 * scale), width - int(28 * scale)),
                  height - int(32 * scale))
    frame_surface(guide_size, pygame.SRCALPHA)
    banner_size = (min(int(500 * scale), width - int(36 * scale)),
                   int(78 * scale))
    frame_surface(banner_size, pygame.SRCALPHA)
    help_surface = cached_text(
        get_font(max(11, int(13 * scale)), True),
        "FLECHAS / MANDO: NAVEGAR     ENTER / A: SELECCIONAR",
        WHITE,
    )
    pad = max(6, int(8 * scale))
    frame_surface((help_surface.get_width() + pad * 2, help_surface.get_height() + pad),
                  pygame.SRCALPHA)
    get_shade((width, height), SHADE_ALPHA)
    get_shade((width, height), SHADE_ALPHA // 2)
    icon_keys = set(ICON_DRAWERS)
    icon_keys.update(item.cover_key for item in items if item.cover_key)
    for key in icon_keys:
        for icon_size in icon_sizes:
            get_icon(key, icon_size)
    begin_frame_surfaces()


# -----------------------------------------------------------------------------
# INTRO CLÁSICA ESTILO XBOX 360.
# Animación procedural limitada a cuatro segundos, sin reproductores externos.
# El bucle bombea eventos a 60 FPS y permite omitir con A / ENTER / ESC / clic.
# -----------------------------------------------------------------------------
class SkipWatcher:
    """Detecta teclas y botones Pygame nuevos para omitir la intro."""

    def __init__(self):
        self._previous = self._pressed()

    def _pressed(self) -> set:
        pressed = set()
        try:
            keys = pygame.key.get_pressed()
            for key in (pygame.K_a, pygame.K_RETURN, pygame.K_ESCAPE, pygame.K_SPACE):
                if keys[key]:
                    pressed.add(("k", key))
        except Exception:
            pass
        return pressed

    def poll(self) -> bool:
        current = self._pressed()
        fresh = current - self._previous
        self._previous = current
        return bool(fresh)


def find_intro_video() -> Optional[Path]:
    for name in INTRO_NAMES:
        for folder in (ASSETS_DIR, RESOURCE_DIR / "Assets"):
            candidate = folder / name
            try:
                if candidate.is_file():
                    return candidate
            except OSError:
                continue
    return None


def find_ffplay() -> Optional[Path]:
    candidates = [
        TOOLS_DIR / "ffmpeg" / "bin" / "ffplay.exe",
        TOOLS_DIR / "ffmpeg" / "ffplay.exe",
        TOOLS_DIR / "ffplay.exe",
        ASSETS_DIR / "ffplay.exe",
        BASE_DIR / "ffplay.exe",
    ]
    found = shutil.which("ffplay")
    if found:
        candidates.append(Path(found))
    for candidate in candidates:
        try:
            if candidate.is_file():
                return candidate
        except OSError:
            continue
    return None


def _ease_out(x: float) -> float:
    x = clamp(x, 0.0, 1.0)
    return 1.0 - (1.0 - x) ** 3


def _intro_pump_events(watcher) -> str:
    """Bombea la cola gráfica en cada frame y permite saltar con A/Enter/Esc/clic."""
    try:
        pygame.event.pump()
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                return "quit"
            if event.type == pygame.MOUSEBUTTONDOWN:
                return "skip"
            if event.type == pygame.KEYDOWN and event.key in (
                pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_ESCAPE, pygame.K_SPACE
            ):
                return "skip"
            if event.type == pygame.JOYBUTTONDOWN and event.button in (0, 1, 7):
                return "skip"
    except Exception:
        # Una desconexión de mando/ventana no debe bloquear el arranque.
        pass
    try:
        if watcher.poll():
            return "skip"
    except Exception:
        pass
    return ""


def _intro_procedural(screen, fonts, settings, watcher) -> bool:
    """Animación del orbe: brillo, ondas, estelas orbitales y logo final."""
    width, height = screen.get_size()
    u = min(width, height) / 1000.0
    center = (width // 2, int(height * 0.45))
    total = 4.0  # límite duro solicitado: la intro jamás supera cuatro segundos

    # Sonido de encendido: acorde grave que sube y un brillo agudo.
    sound = None
    try:
        sound = make_sound(
            [(98.0, 0.8), (146.83, 0.62), (196.0, 0.55), (293.66, 0.40),
             (587.33, 0.16), (880.0, 0.08)],
            total - 0.3, volume=0.40, attack=1.1, release=1.5,
        )
    except Exception:
        sound = None
    if sound is not None and settings["sound_on"]:
        try:
            sound.set_volume(settings["sfx_volume"] / 100.0)
            sound.play()
        except pygame.error:
            pass

    sphere = _icon_xbox(int(330 * u))
    logo_sizes = sorted({
        max(8, int(sphere.get_width() * (0.82 + 0.18 * frame / 31)))
        for frame in range(32)
    })
    logo_frames = {
        size: pygame.transform.smoothscale(sphere, (size, size))
        for size in logo_sizes
    }
    overlay_r = int(min(width, height) * 0.62)
    overlay = pygame.Surface((overlay_r * 2, overlay_r * 2), pygame.SRCALPHA)
    veil = pygame.Surface((width, height))
    orb_max = 0.13 * min(width, height)
    title_font = fonts["startup_title"]
    subtitle_font = fonts["startup_subtitle"]
    hint_font = fonts["hint"]
    title_surface = title_font.render("TORBOX 360", True, (236, 246, 238))
    subtitle_surface = subtitle_font.render("TORMER EDITION", True, (150, 200, 150))
    skip_surface = hint_font.render("A / ENTER / ESC: OMITIR", True, (120, 135, 125))
    clock = pygame.time.Clock()
    start = time.monotonic()
    result = True

    while True:
        t = time.monotonic() - start
        if t >= total:
            break
        outcome = _intro_pump_events(watcher)
        if outcome == "quit":
            result = False
            break
        if outcome == "skip":
            break

        screen.fill((0, 0, 0))
        overlay.fill((0, 0, 0, 0))
        oc = (overlay_r, overlay_r)

        # Orbe: crece y late suavemente.
        grow = _ease_out((t - 0.2) / 1.9)
        pulse = 1.0 + 0.035 * math.sin(t * 5.0)
        orb_r = orb_max * grow * pulse

        # Ondas que se expanden desde el orbe.
        if t > 0.8:
            for k in range(8):
                born = 0.8 + 0.55 * k
                age = t - born
                life = 2.2
                if 0.0 <= age <= life and born < 4.4:
                    p = age / life
                    radius = int(orb_max * 0.8 + _ease_out(p) * overlay_r * 0.95)
                    alpha = int(190 * (1.0 - p) ** 1.5)
                    if alpha > 0 and radius > 2:
                        pygame.draw.circle(overlay, (110, 255, 90, alpha), oc, radius, max(2, int(3 * u)))

        # Estelas luminosas que orbitan alrededor del orbe.
        orbit_fade = _ease_out((t - 0.5) / 1.0) * (1.0 - clamp((t - 3.6) / 0.9, 0.0, 1.0))
        if orbit_fade > 0.01 and orb_r > 4:
            for i, tilt_deg in enumerate((-28.0, 28.0, 90.0)):
                tilt = math.radians(tilt_deg)
                cos_t, sin_t = math.cos(tilt), math.sin(tilt)
                rx = orb_r * 2.1
                ry = rx * 0.32
                head = t * (2.4 + 0.45 * i) + i * 2.1
                for j in range(46):
                    a = head - j * 0.035
                    ex, ey = rx * math.cos(a), ry * math.sin(a)
                    px = oc[0] + ex * cos_t - ey * sin_t
                    py = oc[1] + ex * sin_t + ey * cos_t
                    alpha = int(235 * (1.0 - j / 46.0) * orbit_fade)
                    size = max(1, int((3.4 - j * 0.06) * u * 1.6))
                    pygame.draw.circle(overlay, (170, 255, 140, alpha), (int(px), int(py)), size)
        # Compone el halo en la superficie reutilizada, sin escalar superficies
        # grandes ni crear temporales en cada fotograma.
        if orb_r > 2:
            local_center = (overlay_r, overlay_r)
            for layer in range(18, 0, -1):
                radius = max(1, int(orb_r * 3.0 * layer / 18))
                alpha = int(38 * (1.0 - layer / 18) * min(1.0, grow + 0.1))
                pygame.draw.circle(
                    overlay, (96, 255, 70, alpha), local_center, radius,
                )
            for layer in range(8, 0, -1):
                radius = max(1, int(orb_r * 1.3 * layer / 8))
                alpha = int(50 * (1.0 - layer / 8) * min(1.0, grow + 0.1))
                pygame.draw.circle(
                    overlay, (170, 255, 140, alpha), local_center, radius,
                )

        # Logo de la esfera Xbox con un destello al aparecer.
        logo_p = clamp((t - 2.6) / 0.9, 0.0, 1.0)
        if logo_p > 0.0:
            flash = max(0.0, 1.0 - (t - 2.6) / 0.6)
            if flash > 0.0:
                for layer in range(24, 0, -1):
                    radius = max(1, int(min(width, height) * 0.55 * layer / 24))
                    alpha = int(18 * (1.0 - layer / 24) * flash)
                    pygame.draw.circle(
                        overlay, (96, 255, 70, alpha), (overlay_r, overlay_r), radius,
                    )
        screen.blit(overlay, (center[0] - overlay_r, center[1] - overlay_r))

        if logo_p > 0.0:
            frame_index = int(_ease_out(logo_p) * 31)
            size_now = max(
                8, int(sphere.get_width() * (0.82 + 0.18 * frame_index / 31))
            )
            logo = logo_frames.get(size_now)
            if logo is None:
                nearest_size = min(logo_sizes, key=lambda value: abs(value - size_now))
                logo = logo_frames[nearest_size]
            logo.set_alpha(int(255 * _ease_out(logo_p)))
            screen.blit(logo, logo.get_rect(center=center))

        # Título.
        text_p = clamp((t - 3.3) / 0.9, 0.0, 1.0)
        if text_p > 0.0:
            title_surface.set_alpha(int(255 * text_p))
            screen.blit(title_surface, title_surface.get_rect(center=(width // 2, int(height * 0.74))))
            subtitle_surface.set_alpha(int(255 * clamp((t - 3.7) / 0.9, 0.0, 1.0)))
            screen.blit(subtitle_surface, subtitle_surface.get_rect(center=(width // 2, int(height * 0.74) + int(46 * u))))

        # Indicación para saltar.
        if t > 0.8:
            skip_surface.set_alpha(int(150 * clamp((t - 0.8) / 0.6, 0.0, 1.0)))
            screen.blit(skip_surface, (width - skip_surface.get_width() - int(40 * u), height - skip_surface.get_height() - int(30 * u)))

        # Fundido final a negro.
        fade = clamp((t - (total - 0.6)) / 0.6, 0.0, 1.0)
        if fade > 0.0:
            veil.set_alpha(int(255 * fade))
            screen.blit(veil, (0, 0))

        pygame.display.flip()
        clock.tick(60)

    if sound is not None:
        try:
            sound.fadeout(250)
        except pygame.error:
            pass
    return result


def _intro_ffplay(video, screen, watcher, settings, restore_window):
    """Reproduce el video con ffplay (con audio). None = ffplay no disponible."""
    ffplay = find_ffplay()
    if ffplay is None:
        return None
    volume = int(settings["sfx_volume"]) if settings["sound_on"] else 0
    command = [
        str(ffplay), "-autoexit", "-fs", "-loglevel", "quiet", "-nostats",
        "-volume", str(volume), "-window_title", "Torbox360 Intro", str(video),
    ]
    try:
        process = subprocess.Popen(
            command, cwd=str(ffplay.parent), stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=_NO_WINDOW,
        )
    except OSError:
        return None
    clock = pygame.time.Clock()
    started = time.monotonic()
    result = True
    skipped = False
    try:
        while process.poll() is None:
            outcome = _intro_pump_events(watcher)
            if outcome == "quit":
                result = False
                skipped = True
                break
            if outcome == "skip":
                skipped = True
                break
            screen.fill((0, 0, 0))
            pygame.display.flip()
            clock.tick(30)
    finally:
        if process.poll() is None:
            try:
                process.terminate()
                process.wait(timeout=2)
            except Exception:
                try:
                    process.kill()
                except Exception:
                    pass
        if restore_window is not None:
            try:
                restore_window()
            except Exception:
                pass
    # Si ffplay falló enseguida (códec no soportado, etc.) se prueba otro método.
    if not skipped and process.returncode not in (0, None) and time.monotonic() - started < 1.5:
        return None
    return result


def _intro_cv2(video, screen, watcher, settings):
    """Reproduce el video con OpenCV (opcional, sin audio propio).
    Si junto al video hay intro.ogg / intro.wav / intro.mp3 se usa como sonido.
    None = OpenCV no disponible o el video no se pudo abrir."""
    try:
        import cv2  # type: ignore
    except Exception:
        return None
    capture = cv2.VideoCapture(str(video))
    if not capture.isOpened():
        return None
    fps = capture.get(cv2.CAP_PROP_FPS) or 30.0
    if fps < 1.0 or fps > 240.0:
        fps = 30.0

    music_started = False
    if settings["sound_on"] and pygame.mixer.get_init():
        for ext in (".ogg", ".wav", ".mp3"):
            audio = video.with_suffix(ext)
            if audio.is_file():
                try:
                    pygame.mixer.music.load(str(audio))
                    pygame.mixer.music.set_volume(settings["sfx_volume"] / 100.0)
                    pygame.mixer.music.play()
                    music_started = True
                except pygame.error:
                    pass
                break

    screen_w, screen_h = screen.get_size()
    clock = pygame.time.Clock()
    started = time.monotonic()
    frame_index = -1
    surface = None
    result = True
    try:
        while True:
            outcome = _intro_pump_events(watcher)
            if outcome == "quit":
                result = False
                break
            if outcome == "skip":
                break
            target = int((time.monotonic() - started) * fps)
            frame = None
            ended = False
            while frame_index < target:  # salta fotogramas si el equipo va lento
                ok, data = capture.read()
                if not ok:
                    ended = True
                    break
                frame = data
                frame_index += 1
            if ended:
                break
            if frame is not None:
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
                frame_h, frame_w = rgb.shape[:2]
                raw = pygame.image.frombuffer(rgb.tobytes(), (frame_w, frame_h), "RGB")
                factor = min(screen_w / frame_w, screen_h / frame_h)
                surface = pygame.transform.scale(
                    raw, (max(1, int(frame_w * factor)), max(1, int(frame_h * factor)))
                )
            if surface is not None:
                screen.fill((0, 0, 0))
                screen.blit(surface, surface.get_rect(center=(screen_w // 2, screen_h // 2)))
                pygame.display.flip()
            clock.tick(60)
    finally:
        capture.release()
        if music_started:
            try:
                pygame.mixer.music.stop()
            except pygame.error:
                pass
    return result


def play_intro(screen, fonts, settings, restore_window=None) -> bool:
    """Intro procedural no bloqueante; cap de 4 s y omisión inmediata por A/Enter/Esc/clic.

    No delega el arranque a reproductores externos: así el foco y la ventana
    permanecen dentro del proceso Pygame, también en equipos multimonitor.
    """
    try:
        pygame.event.clear()
    except Exception:
        pass
    try:
        watcher = SkipWatcher()
        result = _intro_procedural(screen, fonts, settings, watcher)
    except Exception:
        # Si falla la intro, se omite y se entra al dashboard: no deja un fondo verde.
        try:
            screen.fill(BG)
            pygame.display.flip()
        except Exception:
            pass
        result = True
    try:
        screen.fill((0, 0, 0))
        pygame.display.flip()
        pygame.event.clear()
    except Exception:
        pass
    return result


# -----------------------------------------------------------------------------
# ACCIONES DEL DASHBOARD.
# -----------------------------------------------------------------------------
def windows_popen(command, cwd=None, hide_console=False):
    kwargs = {"cwd": str(cwd) if cwd else None, "close_fds": True}
    if os.name == "nt" and hide_console:
        kwargs["creationflags"] = _NO_WINDOW
    return subprocess.Popen(command, **kwargs)


def preflight(item: MenuItem):
    """Devuelve (título, líneas) si falta algo para lanzar el elemento; si no, None."""
    if item.kind in {"xenia_dashboard", "xenia_game"}:
        if not EMULATORS_DIR.is_dir():
            return ("Falta la carpeta Emuladores", [
                "No se encontró la carpeta de emuladores en:",
                str(EMULATORS_DIR),
                "Copiá la carpeta Emuladores junto a Torbox360 e intentá de nuevo.",
            ])
        exe = XENIA_DASHBOARD_EXE if item.kind == "xenia_dashboard" else find_xenia_exe()
        if not exe.is_file():
            return ("No se encontró Xenia", [
                "Falta el ejecutable:",
                str(exe),
                "Revisá que Xenia esté dentro de la carpeta Emuladores\\Xenia.",
            ])
        if item.kind == "xenia_game" and (item.target is None or not item.target.exists()):
            return ("No se encontró el juego", [str(item.target)])
    elif item.kind == "native_game":
        if item.target is None or not item.target.exists():
            return ("No se encontró el archivo", [str(item.target)])
    elif item.kind == "android_app":
        info = ANDROID_EMULATORS.get(item.cover_key or "", {})
        if not android_app_installed(info.get("packages", ())):
            return (f"Falta {item.title}", [
                f"{item.title} no está instalado en este teléfono.",
                f"Descargalo desde {EMULATOR_DOWNLOAD_SITE}, instalalo y volvé a abrirlo desde Torbox360.",
            ])
    return None


def startup_notice():
    """Aviso al iniciar si falta Emuladores o Xenia (el menú sigue funcionando)."""
    if not EMULATORS_DIR.is_dir():
        return ("Falta la carpeta Emuladores", [
            "No se encontró la carpeta de emuladores en:",
            str(EMULATORS_DIR),
            "Copiala junto a Torbox360 para usar Xenia. El resto del menú sigue funcionando.",
        ])
    missing = []
    if not XENIA_DASHBOARD_EXE.is_file():
        missing.append(str(XENIA_DASHBOARD_EXE))
    if not any(p.is_file() for p in XENIA_GAME_EXES):
        missing.append(str(XENIA_GAME_EXES[0]))
    if missing:
        return ("No se encontró Xenia", ["Faltan estos archivos:"] + missing
                + ["Revisá que Xenia esté dentro de la carpeta Emuladores\\Xenia."])
    return None


def _open_url_default(url: str):
    """Abre una URL con el navegador predeterminado de Windows como respaldo."""
    import webbrowser

    startfile = getattr(os, "startfile", None)
    if os.name == "nt" and startfile is not None:
        try:
            startfile(url)
            return None
        except OSError as start_error:
            try:
                if webbrowser.open(url, new=1):
                    return None
            except Exception as browser_error:
                raise RuntimeError(f"No se pudo abrir la URL: {url}") from browser_error
            raise RuntimeError(f"No se pudo abrir la URL: {url}") from start_error
    if webbrowser.open(url, new=1):
        return None
    raise RuntimeError(f"No se pudo abrir la URL: {url}")


def _launch_browser_app(url: str, profile_dir: Path):
    """Lanza Chromium en modo app; usa el navegador predeterminado si falla."""
    browser = find_browser()
    if browser is None:
        return _open_url_default(url)

    profile_dir.mkdir(parents=True, exist_ok=True)
    for lock in profile_dir.glob("Singleton*"):
        try:
            lock.unlink()
        except OSError:
            pass
    try:
        process = subprocess.Popen(
            browser_app_command(browser, url, profile_dir.resolve()),
            cwd=str(browser.parent),
            close_fds=True,
        )
    except OSError:
        return _open_url_default(url)

    # Un ejecutable ausente/dañado puede crear un proceso que termina enseguida.
    # La espera ocurre en el hilo del launcher, nunca en el bucle Pygame.
    startup_deadline = time.monotonic() + 1.5
    while process.poll() is None and time.monotonic() < startup_deadline:
        time.sleep(0.05)
    if process.poll() is not None:
        return _open_url_default(url)
    return process

def make_launch_factory(item: MenuItem):
    if item.kind == "android_app":
        packages = ANDROID_EMULATORS.get(item.cover_key or "", {}).get("packages", ())

        def launch_android():
            return launch_android_app(packages)
        return launch_android, "android"

    if item.kind == "cloud":
        def launch_cloud():
            return _launch_browser_app(CLOUD_URL, CLOUD_PROFILE)
        return launch_cloud, "cloud"

    if item.kind == "browser":
        def launch_browser():
            return _launch_browser_app(BROWSER_URL, BROWSER_PROFILE)
        return launch_browser, "browser"

    if item.kind == "youtube_tv":
        def launch_youtube_tv():
            return _launch_browser_app(YOUTUBE_TV_URL, YOUTUBE_PROFILE)
        return launch_youtube_tv, "youtube_tv"

    if item.kind == "xenia_dashboard":
        def launch_xenia_dashboard():
            if not XENIA_DASHBOARD_EXE.exists():
                raise FileNotFoundError(f"No existe Xenia Dashboard: {XENIA_DASHBOARD_EXE}")
            kill_xenia_stale()
            return windows_popen([str(XENIA_DASHBOARD_EXE)], cwd=XENIA_DASHBOARD_EXE.parent)
        return launch_xenia_dashboard, "xenia_dashboard"

    if item.kind == "xenia_game":
        def launch_xenia_game():
            exe = find_xenia_exe()
            if not exe.exists():
                raise FileNotFoundError(f"No existe Xenia: {exe}")
            if not item.target or not item.target.exists():
                raise FileNotFoundError(f"No existe el juego: {item.target}")
            kill_xenia_stale()
            return windows_popen([
                str(exe), "--fullscreen", str(item.target)
            ], cwd=exe.parent)
        return launch_xenia_game, "xenia"

    if item.kind == "native_game":
        def launch_native_game():
            path = item.target
            if path is None or not path.exists():
                raise FileNotFoundError(f"No existe el archivo: {path}")
            suffix = path.suffix.lower()
            if suffix == ".exe":
                return windows_popen([str(path)], cwd=path.parent)
            if suffix == ".bat":
                return windows_popen(["cmd.exe", "/c", str(path)], cwd=path.parent, hide_console=True)
            if suffix == ".lnk":
                # START /WAIT permite conservar el seguimiento del proceso desde el dashboard.
                return windows_popen(
                    ["cmd.exe", "/c", "start", "", "/wait", str(path)],
                    cwd=path.parent,
                    hide_console=True,
                )
            raise RuntimeError(f"Formato no compatible: {suffix}")
        return launch_native_game, "native"

    raise RuntimeError(f"Tipo de tarjeta desconocido: {item.kind}")


# -----------------------------------------------------------------------------
# ANDROID: Intents nativos con pyjnius (ajustes, archivos y emuladores).
# -----------------------------------------------------------------------------
ANDROID_SETTINGS = {
    "settings": ("ACTION_SETTINGS", "android.settings.SETTINGS"),
    "wifi": ("ACTION_WIFI_SETTINGS", "android.settings.WIFI_SETTINGS"),
    "wireless": ("ACTION_WIRELESS_SETTINGS", "android.settings.WIRELESS_SETTINGS"),
    "display": ("ACTION_DISPLAY_SETTINGS", "android.settings.DISPLAY_SETTINGS"),
    "sound": ("ACTION_SOUND_SETTINGS", "android.settings.SOUND_SETTINGS"),
    "bluetooth": ("ACTION_BLUETOOTH_SETTINGS", "android.settings.BLUETOOTH_SETTINGS"),
}
# Acciones del panel de Ajustes (filas "Windows") y su equivalente en Android.
ANDROID_SETTINGS_FOR_ACTION = {
    "win_settings": "settings", "win_display": "display", "win_sound": "sound",
    "win_joy": "bluetooth", "win_network": "wireless",
}


def _android_activity():
    try:
        from jnius import autoclass
    except ImportError as exc:
        raise RuntimeError("Falta pyjnius: agregalo a requirements en buildozer.spec") from exc
    for class_name in ("org.kivy.android.PythonActivity", "org.renpy.android.PythonActivity"):
        try:
            return autoclass(class_name).mActivity
        except Exception:
            continue
    raise RuntimeError("No se pudo acceder a la actividad de Android.")


def _android_start(intent):
    from jnius import autoclass
    intent.addFlags(autoclass("android.content.Intent").FLAG_ACTIVITY_NEW_TASK)
    _android_activity().startActivity(intent)


def open_android_settings(kind="settings"):
    """Abre una pantalla de Ajustes nativa (Wi-Fi, sistema, pantalla, sonido...)."""
    from jnius import autoclass
    Intent = autoclass("android.content.Intent")
    constant, fallback = ANDROID_SETTINGS.get(kind, ANDROID_SETTINGS["settings"])
    try:
        action = getattr(autoclass("android.provider.Settings"), constant)
    except Exception:
        action = fallback
    _android_start(Intent(action))


def open_android_files():
    """Gestor de archivos nativo: explorar carpetas, instalar .apk, buscar ROMs."""
    from jnius import autoclass
    Intent = autoclass("android.content.Intent")
    Uri = autoclass("android.net.Uri")
    attempts = []

    def view_root():
        intent = Intent(Intent.ACTION_VIEW)
        intent.setDataAndType(
            Uri.parse("content://com.android.externalstorage.documents/root/primary"),
            "vnd.android.document/root",
        )
        return intent

    def get_content():
        intent = Intent(Intent.ACTION_GET_CONTENT)
        intent.setType("*/*")
        intent.addCategory(Intent.CATEGORY_OPENABLE)
        return Intent.createChooser(intent, "Archivos")

    def downloads():
        return Intent("android.intent.action.VIEW_DOWNLOADS")

    for build in (view_root, get_content, downloads):
        try:
            _android_start(build())
            return
        except Exception as exc:
            attempts.append(str(exc))
    raise RuntimeError("No se encontró un gestor de archivos. " + " | ".join(attempts)[:160])


def _android_launch_intent(packages):
    """(paquete, Intent) del primer paquete instalado, o (None, None)."""
    manager = _android_activity().getPackageManager()
    for package in packages:
        try:
            intent = manager.getLaunchIntentForPackage(package)
        except Exception:
            intent = None
        if intent is not None:
            return package, intent
    return None, None


def android_app_installed(packages) -> bool:
    try:
        return _android_launch_intent(packages)[1] is not None
    except Exception:
        return False


def launch_android_app(packages):
    package, intent = _android_launch_intent(packages)
    if intent is None:
        raise RuntimeError("La aplicación no está instalada.")
    _android_start(intent)
    return package


def open_games_folder():
    GAMES_DIR.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        os.startfile(str(GAMES_DIR))
    else:
        subprocess.Popen(["xdg-open", str(GAMES_DIR)])


def open_windows_explorer():
    if os.name == "nt":
        windows_popen(["explorer.exe"])
    else:
        subprocess.Popen(["xdg-open", str(Path.home())])


# -----------------------------------------------------------------------------
# PANTALLA SEGURA: DPI aware + borderless windowed en el monitor principal.
# -----------------------------------------------------------------------------
def set_app_user_model_id():
    """Identidad propia en la barra de tareas de Windows (icono y agrupación)."""
    if os.name != "nt":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
    except Exception:
        pass


def configure_dpi_awareness():
    if os.name != "nt":
        return
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
        return
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def primary_display_size():
    """Obtiene resolución del monitor primario, nunca el escritorio virtual."""
    if os.name == "nt":
        try:
            user32 = ctypes.windll.user32
            width = int(user32.GetSystemMetrics(0))
            height = int(user32.GetSystemMetrics(1))
            if width > 0 and height > 0:
                return width, height
        except Exception:
            pass
    try:
        info = pygame.display.Info()
        if info.current_w > 0 and info.current_h > 0:
            return int(info.current_w), int(info.current_h)
    except Exception:
        pass
    return 1280, 720


def safe_set_display_mode(fullscreen_setting=True):
    """Borderless windowed (sin fullscreen exclusivo) o ventana normal opcional."""
    try:
        if fullscreen_setting:
            width, height = primary_display_size()
            os.environ["SDL_VIDEO_WINDOW_POS"] = "0,0"
            surface = pygame.display.set_mode((width, height), pygame.NOFRAME)
        else:
            os.environ.pop("SDL_VIDEO_WINDOW_POS", None)
            surface = pygame.display.set_mode((1280, 720), pygame.RESIZABLE)
        return surface
    except Exception:
        width, height = primary_display_size()
        try:
            return pygame.display.set_mode((width, height), pygame.NOFRAME)
        except Exception:
            return pygame.display.set_mode((1280, 720), pygame.RESIZABLE)


# -----------------------------------------------------------------------------
# INICIO PRINCIPAL.
# -----------------------------------------------------------------------------

def _resolve_xenia_target(target_path):
    tp = Path(target_path)
    if tp.is_dir():
        candidatos = [
            f for f in tp.rglob("*")
            if f.is_file() and f.suffix.lower() not in {".png", ".jpg", ".jpeg", ".toml", ".txt", ".log", ".json", ".ico"}
        ]
        if candidatos:
            return str(max(candidatos, key=lambda f: f.stat().st_size))
    return str(tp)

def main():
    global PROFILE_ACCENT
    # Emuladores no se crea a propósito: si falta, se muestra un aviso.
    for folder in (
        COVERS_DIR, GAMES_DIR, ICONS_DIR, AVATARS_DIR, ASSETS_DIR,
        SOUNDS_DIR, MUSIC_DIR,
    ):
        try:
            folder.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass

    settings = load_settings()
    globals().get("_tbx_emu_bind", lambda *_a: None)(settings, save_settings)  # TORBOX v1.7
    apply_theme(settings["theme"])

    set_app_user_model_id()   # antes de crear la ventana
    configure_dpi_awareness()
    try:
        pygame.mixer.pre_init(22050, -16, 1, 512)
    except Exception:
        pass
    try:
        pygame.init()
    except Exception:
        # Se intenta mantener disponibles display/event/font aunque un módulo falle.
        for initializer in (pygame.display.init, pygame.font.init, pygame.joystick.init):
            try:
                initializer()
            except Exception:
                pass
    try:
        pygame.mixer.init(frequency=22050, size=-16, channels=1, buffer=512)
    except Exception:
        # Sin audio la interfaz y los mandos siguen funcionando.
        pass

    try:
        pygame.display.set_caption(f"Torbox360 Mobile v{APP_VERSION}" if IS_ANDROID else "Torbox360 5.6.1 - Tormer Edition")
    except Exception:
        pass
    window_icon = make_window_icon()
    if window_icon is not None:
        try:
            pygame.display.set_icon(window_icon)
        except Exception:
            pass
    screen = safe_set_display_mode(settings.get("fullscreen", True))
    try:
        pygame.mouse.set_visible(False)
    except Exception:
        pass

    scale = compute_scale(screen, settings["ui_scale"])
    for ui_scale in UI_SCALES:
        make_fonts(compute_scale(screen, ui_scale))
    fonts = make_fonts(scale)

    try:
        window_info = pygame.display.get_wm_info()
        hwnd = window_info.get("window")
    except Exception:
        hwnd = None

    launcher = LaunchController()
    launcher.set_window_handle(hwnd)
    # Pase lo que pase (error, cierre normal), no quedan procesos huérfanos.
    atexit.register(launcher.shutdown)
    internet = InternetMonitor()
    wifi = WifiManager()
    wifi.refresh_current()

    # SFX: archivos WAV/OGG opcionales; si faltan se sintetizan en memoria.
    move_sound = load_console_sound(
        "move", [(660.0, 0.7), (880.0, 0.25)], 0.085,
        volume=0.16, attack=0.004, release=0.065, sweep=-160,
    )
    confirm_sound = load_console_sound(
        "select", [(392.0, 0.65), (523.25, 0.7), (659.25, 0.55)], 0.30,
        volume=0.24, attack=0.015, release=0.20,
    )
    back_sound = load_console_sound(
        "back", [(493.88, 0.6), (392.0, 0.6)], 0.16,
        volume=0.18, attack=0.008, release=0.12, sweep=-70,
    )
    master_volume = WindowsMasterVolume()
    achievement_sound = load_console_sound(
        "achievement", [(523.25, 0.45), (659.25, 0.58), (783.99, 0.65), (1046.5, 0.55)], 0.62,
        volume=0.26, attack=0.02, release=0.42,
    )
    profile_data = load_profile_data()
    accent = profile_data.get("accent")
    if (
        isinstance(accent, list) and len(accent) == 3
        and all(isinstance(value, int) and 0 <= value <= 255 for value in accent)
    ):
        PROFILE_ACCENT = tuple(accent)
    else:
        PROFILE_ACCENT = THEME_PALETTES[settings["theme"]]["accent"]
    onboarding_requested = (
        not PROFILE_FILE.is_file() or profile_data.get("primer_inicio", False)
    )
    achievement_toast = None
    gallery_open = False
    gallery_index = 0

    # Mando: se inicializa antes de la intro para poder saltarla con A.
    joystick = None
    try:
        pygame.joystick.init()
        if pygame.joystick.get_count() > 0:
            joystick = pygame.joystick.Joystick(0)
            joystick.init()
    except Exception:
        joystick = None
    controller_connected = joystick is not None
    pressed_joystick_buttons = set()
    joystick_axes = {0: 0.0, 1: 0.0}

    # Intro clásica (se puede desactivar en Ajustes > Video > Intro de inicio).
    if settings["show_intro"]:
        try:
            intro_ok = play_intro(screen, fonts, settings, launcher._restore_window)
        except Exception:
            intro_ok = True
        if not intro_ok:
            launcher.shutdown()
            try:
                pygame.quit()
            except Exception:
                pass
            return

    music_player = BackgroundMusic(
        settings["music_volume"], enabled=settings["music_enabled"],
    )
    onboarding = None
    if onboarding_requested:
        settings["profiles"] = ["Jugador360"]
        settings["active"] = 0
        settings["avatars"] = {}
        onboarding_avatars = [("Sin avatar", None)]
        try:
            onboarding_avatars.extend(
                (path.name, path)
                for path in sorted(AVATARS_DIR.iterdir(), key=lambda p: p.name.casefold())
                if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS
            )
        except OSError:
            pass
        onboarding = {
            "name": "Jugador360", "avatars": onboarding_avatars,
            "avatar_index": 0, "avatar_label": onboarding_avatars[0][0],
            "avatar_path": None, "accent_index": 0, "focus": "name",
            "key_row": 0, "key_col": 0, "shift": True,
        }

    items = [
        MenuItem("Xbox Cloud Gaming", "cloud", cover_key="xcloud"),
        MenuItem("Xenia Dashboard 360", "xenia_dashboard", cover_key="xenia"),
        MenuItem("Navegador", "browser", cover_key="browser"),
        MenuItem("TutorStore", "tutor_store", cover_key="tienda"),
        MenuItem("Agregar", "tbx_add", cover_key="tbx_add"),  # TORBOX v1.7
    ]
    items = globals().get("_tbx_emu_extend", lambda _items: _items)(items)  # TORBOX v1.7
    cover_paths = {}
    cover_paths_normalized = {}
    cover_images: dict[str, pygame.Surface] = {}
    cover_manager = CoverArtManager(settings.get("cover_cache", {}))
    pending_cover_keys = set()
    pending_cover_images = []
    aliases = {
        "xcloud": ["xcloud", "xbox cloud gaming", "cloud"],
        "xenia": ["xenia", "xenia dashboard 360"],
        "browser": ["browser", "navegador", "web"],
        "youtube": ["youtube", "youtube tv", "yt"],
        "browse": ["browse", "explorar tus juegos", "explorar"],
        "achievements": ["achievements", "logros", "trophy", "trofeos"],
        "windows": ["windows", "dev", "windows dev"],
        "android": ["android", "archivos", "archivos / android"],
        "dolphin": ["dolphin", "dolphin emulator"],
        "nethersx2": ["nethersx2", "nether sx2", "aethersx2"],
        "ppsspp": ["ppsspp", "ppsspp gold"],
        "gamepass": ["gamepass", "game pass", "game pass cloud"],
        "system": ["system", "shutdown", "apagar consola"],
    }
    # Para juegos: permite que nombre.ext coincida con nombre.png/jpg/jpeg/webp.
    def apply_item_cover(item):
        key = (item.cover_key or item.title).casefold()
        if key in cover_images or key in pending_cover_keys:
            return
        candidate_keys = [key]
        if item.target is not None:
            candidate_keys.extend([
                item.target.stem.casefold(), item.target.parent.name.casefold(),
            ])
            try:
                relative_parts = item.target.relative_to(
                    XENIA_CONTENT_DIR if str(item.target).casefold().startswith(
                        str(XENIA_CONTENT_DIR).casefold()) else GAMES_DIR
                    ).parts
                candidate_keys.extend(part.casefold() for part in relative_parts)
            except Exception:
                pass
        candidate = None
        for candidate_key in candidate_keys:
            candidate = cover_paths.get(candidate_key)
            if candidate is not None:
                break
            normalized = "".join(ch for ch in candidate_key if ch.isalnum())
            if normalized:
                candidate = cover_paths_normalized.get(normalized)
            if candidate is not None:
                break
        if candidate is not None:
            pending_cover_keys.add(key)
            cover_manager.request_image(key, candidate)

    clock = pygame.time.Clock()
    selected_index = 0
    focus_area = "carousel"
    bottom_index = 0
    top_index = 0
    gallery_items = []
    cover_manager.request_scan(items, refresh=True)

    def apply_cover_image(event):
        _, cache_key, image_data = event
        pending_cover_keys.discard(cache_key)
        try:
            cover_images[cache_key] = pygame.image.load(
                io.BytesIO(image_data)
            ).convert_alpha()
        except (pygame.error, OSError, ValueError):
            pass
    for ui_scale in UI_SCALES:
        render_scale = compute_scale(screen, ui_scale)
        for avatar_file in settings["avatars"].values():
            try:
                circle_image(
                    AVATARS_DIR / avatar_file, int(19 * render_scale) * 2,
                    check_mtime=False,
                )
            except Exception:
                continue
        warm_render_resources(screen, render_scale, items)
    running = True
    axis_cooldown_until = 0.0
    combo_started_ticks = None
    combo_fired = False
    last_hat = (0, 0)
    music_suspended = False
    music_toast = None
    pending_launch = None

    notice = startup_notice()  # (título, líneas) o None
    if onboarding is not None:
        notice = None
    first_run_guide_pending = not settings["first_run_completed"]
    pending_startup_notice = None
    confirm = None  # diálogo de apagado (dict) o None
    settings_ui = None  # panel de ajustes: {"page", "index", "stack"} o None
    textinput = None  # teclado en pantalla para nombres de usuario o None
    picker = None  # selector de foto de perfil: {"entries", "index", "scroll"} o None
    quick_guide = None  # página activa y, durante OOBE, first_run=True
    if first_run_guide_pending and onboarding is None:
        pending_startup_notice = notice
        notice = None
        quick_guide = {"page": "welcome", "index": 0, "first_run": True}
        first_run_guide_pending = False
    wifi_ui = None  # modal Wi-Fi: lista de redes o teclado de contraseña, o None
    wifi_toast = None  # aviso flotante de estado Wi-Fi
    mouse_visible = False
    mouse_hide_at = 0.0

    def play(sound):
        if sound is not None and settings.get("sound_on", True):
            try:
                sound.set_volume(settings.get("sfx_volume", settings.get("volume", 100)) / 100.0)
                sound.play()
            except Exception:
                pass

    def skip_music(direction=1):
        nonlocal music_toast
        if (
            not settings.get("music_enabled", True) or not music_player.tracks
            or music_player.app_active or music_player.transitioning_out
        ):
            return
        if direction < 0:
            music_player.previous()
        else:
            music_player.next()
        if music_player.ready:
            music_toast = {
                "title": music_player.title,
                "until": time.monotonic() + 3.0,
            }
        play(confirm_sound)

    def dashboard_shortcuts_allowed():
        return (
            onboarding is None and quick_guide is None and notice is None
            and confirm is None and settings_ui is None and wifi_ui is None
            and textinput is None and picker is None and not gallery_open
            and pending_launch is None and not launcher.is_active()
        )

    def grant_achievement(key):
        nonlocal achievement_toast
        try:
            unlocked = unlock_profile_achievement(profile_data, current_user(), key)
        except Exception:
            unlocked = None
        if unlocked:
            title, points = unlocked
            achievement_toast = {
                "title": title, "points": points, "started": time.monotonic()
            }
            play(achievement_sound)

    def move_carousel(direction):
        nonlocal selected_index
        new_index = clamp(selected_index + direction, 0, len(items) - 1)
        if new_index != selected_index:
            selected_index = new_index
            play(move_sound)

    def move_bottom(direction):
        nonlocal bottom_index
        new_index = clamp(bottom_index + direction, 0, 4)
        if new_index != bottom_index:
            bottom_index = new_index
            play(move_sound)

    def move_gallery(dx=0, dy=0):
        nonlocal gallery_index
        if not gallery_items:
            return
        old = gallery_index
        if dx:
            gallery_index = clamp(gallery_index + dx, 0, len(gallery_items) - 1)
        elif dy:
            gallery_index = clamp(gallery_index + dy * 4, 0, len(gallery_items) - 1)
        if gallery_index != old:
            play(move_sound)

    def open_game_gallery():
        nonlocal gallery_open, gallery_index
        gallery_open = True
        gallery_index = 0
        grant_achievement("game_library")

    def run_power_action(choice):
        nonlocal running, notice
        if choice == "factory_reset":
            reset_profile_to_factory()
        elif choice == "exit":
            running = False
        elif choice in ("shutdown", "restart"):
            try:
                if os.name != "nt":
                    raise RuntimeError("El apagado desde el launcher solo funciona en Windows")
                flag = "/s" if choice == "shutdown" else "/r"
                subprocess.Popen(
                    ["shutdown", flag, "/t", "5"],
                    creationflags=_NO_WINDOW,
                )
                running = False
            except Exception as exc:
                notice = ("No se pudo ejecutar la acción", [str(exc)])

    def move_top(direction):
        nonlocal top_index
        new_index = clamp(top_index + direction, 0, TOP_WIFI_INDEX)
        if new_index != top_index:
            top_index = new_index
            play(move_sound)

    def move_horizontal(direction):
        if focus_area == "carousel":
            move_carousel(direction)
        elif focus_area == "top":
            move_top(direction)
        else:
            move_bottom(direction)

    def move_vertical(direction):
        # direction: -1 = arriba, 1 = abajo. Orden: barra superior, carrusel, tarjetas.
        nonlocal focus_area, top_index
        if focus_area == "top" and direction < 0:
            # Arriba desde la barra de iconos: salta al acceso rápido de Wi-Fi.
            if top_index != TOP_WIFI_INDEX:
                top_index = TOP_WIFI_INDEX
                play(move_sound)
            return
        order = ["top", "carousel", "bottom"]
        new_area = order[clamp(order.index(focus_area) + direction, 0, 2)]
        if new_area != focus_area:
            focus_area = new_area
            play(move_sound)

    def launch_now(target_item, label=None):
        nonlocal notice
        factory, group = make_launch_factory(target_item)
        started = launcher.launch(label or target_item.title, group, factory)
        if started:
            if target_item.kind == "cloud":
                grant_achievement("cloud_gaming")
            elif target_item.kind == "youtube_tv":
                grant_achievement("youtube_tv")
            elif target_item.kind == "xenia_game":
                grant_achievement("xbox360_game")
        elif music_player.transitioning_out:
            music_player.cancel_transition()

    def start_launch(target_item, label=None):
        """Lanza tras el fade-out, sin bloquear el bucle de Pygame."""
        nonlocal notice, pending_launch
        if getattr(target_item, "kind", None) == "tbx_add":  # TORBOX v1.7 modal
            try:
                import torbox_emulators_mobile as _tbx
                if not _tbx._S.get("installed"):
                    _tbx.install(globals())
                _tbx.bind_settings(settings, save_settings)
                _tbx.run_modal(globals(), items)
            except Exception as _tbx_exc:
                import traceback as _tbx_tb
                _tbx_tb.print_exc()
                notice = ("Agregar no disponible", [str(_tbx_exc)[:140]])
            return
        if pending_launch is not None:
            return
        problem = preflight(target_item)
        if problem:
            notice = problem
            return
        if music_player.fade_out_for_app():
            pending_launch = {
                "item": target_item, "label": label,
                "deadline": time.monotonic() + 1.05,
            }
        else:
            launch_now(target_item, label)

    def activate_current():
        nonlocal running, notice, selected_index, focus_area, confirm, settings_ui
        play(confirm_sound)
        if focus_area == "top":
            if top_index == TOP_WIFI_INDEX:
                open_wifi()
                return
            action = TOP_BUTTONS[top_index][0]
            if action == "home":
                selected_index = 0
                focus_area = "carousel"
            elif action in ("xcloud", "xenia"):
                if action == "xcloud":
                    target_item = items[0]
                else:
                    target_item = MenuItem("Xenia Dashboard 360", "xenia_dashboard", cover_key="xenia")
                start_launch(target_item)
            elif action == "info":
                open_quick_guide("welcome")
            elif action == "settings":
                settings_ui = {"page": "main", "index": 0, "stack": []}
            return
        if focus_area == "carousel":
            start_launch(items[selected_index])
            return

        if bottom_index == 0:
            open_game_gallery()
        elif bottom_index == 1:
            try:
                if IS_ANDROID:
                    open_android_files()
                else:
                    open_windows_explorer()
            except Exception as exc:
                notice = (
                    "No se pudo abrir el gestor de archivos" if IS_ANDROID
                    else "No se pudo abrir el Explorador",
                    [str(exc)],
                )
        elif bottom_index == 2:
            open_quick_guide("achievements")
        elif bottom_index == 3:
            start_launch(MenuItem("YouTube TV", "youtube_tv", cover_key="youtube"))
        elif bottom_index == 4:
            confirm = {
                "title": "Apagar Consola",
                "lines": ["¿Qué querés hacer?"],
                "options": [
                    ("Apagar el equipo", "shutdown"),
                    ("Reiniciar el equipo", "restart"),
                    ("Salir del launcher", "exit"),
                    ("Cancelar", "cancel"),
                ],
                "index": 2,
            }

    # ------------------------------------------------------------------
    # PANEL DE AJUSTES, USUARIOS Y TECLADO EN PANTALLA.
    # ------------------------------------------------------------------
    def yes_no(value):
        return "Sí" if value else "No"

    def current_user():
        return settings["profiles"][settings["active"]]

    def reset_profile_to_factory():
        global PROFILE_ACCENT
        nonlocal onboarding, profile_data, settings_ui, notice
        clean_profile = {
            "profiles": {"Jugador360": {"gamerscore": 0, "unlocked": []}},
            "primer_inicio": True,
            "accent": list(ONBOARDING_ACCENTS[0][1]),
        }
        if not save_profile_data(clean_profile):
            notice = ("No se pudo restablecer el perfil", [
                "No fue posible escribir perfil.json en la carpeta del launcher.",
            ])
            return
        profile_data = clean_profile
        settings["profiles"] = ["Jugador360"]
        settings["active"] = 0
        settings["avatars"] = {}
        save_settings(settings)
        settings_ui = None
        reset_avatars = [("Sin avatar", None)]
        try:
            reset_avatars.extend(
                (path.name, path)
                for path in sorted(AVATARS_DIR.iterdir(), key=lambda p: p.name.casefold())
                if path.is_file() and path.suffix.lower() in IMAGE_EXTENSIONS
            )
        except OSError:
            pass
        onboarding = {
            "name": "Jugador360",
            "avatars": reset_avatars,
            "avatar_index": 0, "avatar_label": "Sin avatar",
            "avatar_path": None, "accent_index": 0, "focus": "name",
            "key_row": 0, "key_col": 0, "shift": True,
        }
        PROFILE_ACCENT = ONBOARDING_ACCENTS[0][1]

    def finish_onboarding():
        global PROFILE_ACCENT
        nonlocal onboarding, profile_data, notice, quick_guide
        nonlocal first_run_guide_pending
        name = clean_name(onboarding["name"])
        if not name:
            onboarding["error"] = "Ingresá un Gamertag antes de continuar."
            return
        selected_avatar = onboarding["avatars"][onboarding["avatar_index"]][1]
        avatar_name = None
        try:
            if selected_avatar is not None:
                avatar_name = import_avatar(name, selected_avatar)
        except OSError as exc:
            onboarding["error"] = f"No se pudo guardar el avatar: {exc}"
            return
        accent = ONBOARDING_ACCENTS[onboarding["accent_index"]][1]
        new_profile_data = {
            "profiles": {name: {"gamerscore": 0, "unlocked": []}},
            "primer_inicio": False,
            "accent": list(accent),
        }
        settings["profiles"] = [name]
        settings["active"] = 0
        settings["avatars"] = {name: avatar_name} if avatar_name else {}
        if not save_settings(settings):
            onboarding["error"] = "No se pudo guardar torbox_settings.json."
            return
        if not save_profile_data(new_profile_data):
            onboarding["error"] = "No se pudo escribir perfil.json."
            return
        profile_data = new_profile_data
        PROFILE_ACCENT = accent
        onboarding = None
        if first_run_guide_pending:
            quick_guide = {"page": "welcome", "index": 0, "first_run": True}
            first_run_guide_pending = False
        notice = None
        play(confirm_sound)

    def onboarding_move(dx=0, dy=0):
        state = onboarding
        state.pop("error", None)
        if state["focus"] == "keyboard":
            row, col = state["key_row"], state["key_col"]
            last_row = len(KB_ROWS)
            if dy and ((row == last_row and dy > 0) or (row == 0 and dy < 0)):
                state["focus"] = "confirm" if dy > 0 else "name"
                play(move_sound)
                return
            if dy:
                new_row = clamp(row + dy, 0, last_row)
                if new_row != row:
                    if new_row == last_row:
                        col = min(len(KB_SPECIAL) - 1, col * len(KB_ROWS[0]) // 10)
                    elif row == last_row:
                        col = min(9, col * 10 // len(KB_SPECIAL))
                    row = new_row
            if dx:
                cols = len(KB_SPECIAL) if row == last_row else len(KB_ROWS[row])
                col = (col + dx) % cols
            state["key_row"], state["key_col"] = row, col
            return
        if dx and state["focus"] == "avatar":
            count = len(state["avatars"])
            state["avatar_index"] = (state["avatar_index"] + dx) % count
            state["avatar_label"], state["avatar_path"] = state["avatars"][state["avatar_index"]]
            play(move_sound)
            return
        if dx and state["focus"] == "accent":
            state["accent_index"] = (
                state["accent_index"] + dx
            ) % len(ONBOARDING_ACCENTS)
            play(move_sound)
            return
        areas = ("name", "avatar", "accent", "keyboard", "confirm")
        index = areas.index(state["focus"])
        new_index = clamp(index + dy, 0, len(areas) - 1)
        if new_index != index:
            state["focus"] = areas[new_index]
            play(move_sound)

    def onboarding_press_key():
        state = onboarding
        state.pop("error", None)
        row, col = state["key_row"], state["key_col"]
        if row < len(KB_ROWS):
            char = KB_ROWS[row][col]
            if state["shift"]:
                char = char.upper()
            if len(state["name"]) < MAX_NAME_LEN:
                state["name"] += char
            state["shift"] = False
        elif col == 0:
            state["shift"] = not state["shift"]
        elif col == 1:
            if state["name"] and len(state["name"]) < MAX_NAME_LEN:
                state["name"] += " "
        elif col == 2:
            state["name"] = state["name"][:-1]
        else:
            state["focus"] = "avatar"

    def handle_onboarding_event(event):
        nonlocal last_hat
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_UP:
                onboarding_move(dy=-1)
            elif event.key == pygame.K_DOWN:
                onboarding_move(dy=1)
            elif event.key == pygame.K_LEFT:
                onboarding_move(dx=-1)
            elif event.key == pygame.K_RIGHT:
                onboarding_move(dx=1)
            elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                if onboarding["focus"] == "confirm":
                    finish_onboarding()
                elif onboarding["focus"] == "keyboard":
                    onboarding_press_key()
                else:
                    onboarding_move(dy=1)
            elif event.key == pygame.K_BACKSPACE:
                onboarding["name"] = onboarding["name"][:-1]
                onboarding.pop("error", None)
            elif event.key == pygame.K_ESCAPE:
                play(back_sound)
            elif event.unicode and event.unicode.isprintable():
                if len(onboarding["name"]) < MAX_NAME_LEN:
                    onboarding["name"] += event.unicode
                    onboarding["shift"] = False
                    onboarding.pop("error", None)
        elif event.type == pygame.JOYHATMOTION:
            hx, hy = event.value
            if hx and last_hat[0] == 0:
                onboarding_move(dx=1 if hx > 0 else -1)
            if hy > 0 and last_hat[1] <= 0:
                onboarding_move(dy=-1)
            elif hy < 0 and last_hat[1] >= 0:
                onboarding_move(dy=1)
            last_hat = (hx, hy)
        elif event.type == pygame.JOYBUTTONDOWN:
            if event.button == 0:
                if onboarding["focus"] == "confirm":
                    finish_onboarding()
                elif onboarding["focus"] == "keyboard":
                    onboarding_press_key()
                else:
                    onboarding_move(dy=1)
            elif event.button == 1:
                play(back_sound)
            elif event.button == 2:
                onboarding["name"] = onboarding["name"][:-1]
                onboarding.pop("error", None)
            elif event.button == 7:
                finish_onboarding()

    def open_quick_guide(page="main"):
        nonlocal quick_guide
        quick_guide = {"page": page, "index": 0}

    def close_quick_guide():
        nonlocal quick_guide, notice, pending_startup_notice
        quick_guide = None
        if pending_startup_notice is not None:
            notice = pending_startup_notice
            pending_startup_notice = None

    def toggle_quick_guide():
        if quick_guide is None:
            open_quick_guide()
            if launcher.is_active():
                launcher._restore_window()
            play(confirm_sound)
        else:
            close_quick_guide()
            play(back_sound)

    def guide_move(direction):
        if quick_guide is None or quick_guide["page"] != "main":
            return
        index = clamp(quick_guide["index"] + direction, 0, 8)
        if index != quick_guide["index"]:
            quick_guide["index"] = index
            play(move_sound)

    def guide_change_page(direction):
        if quick_guide is None or quick_guide["page"] not in GUIDE_PAGES:
            return
        page_index = GUIDE_PAGES.index(quick_guide["page"])
        next_index = clamp(page_index + direction, 0, len(GUIDE_PAGES) - 1)
        if next_index != page_index:
            quick_guide["page"] = GUIDE_PAGES[next_index]
            quick_guide["index"] = 0
            play(move_sound)

    def guide_adjust_volume(direction):
        if quick_guide is None or quick_guide["page"] != "main":
            return
        if quick_guide["index"] == 1:
            master_volume.adjust(direction)
            play(move_sound)
        elif quick_guide["index"] == 5:
            settings["music_volume"] = clamp(
                settings["music_volume"] + 5 * direction, 0, 100,
            )
            music_player.set_volume(settings["music_volume"])
            save_settings(settings)
            play(move_sound)

    def guide_back():
        if quick_guide is None:
            return
        if quick_guide["page"] in GUIDE_PAGES or quick_guide["page"] == "achievements":
            quick_guide["page"] = "main"
            quick_guide["index"] = 0
            play(back_sound)
        else:
            close_quick_guide()
            play(back_sound)

    def guide_activate():
        nonlocal running, selected_index, focus_area, notice
        if quick_guide is None:
            return
        if quick_guide["page"] in GUIDE_PAGES:
            if (
                quick_guide["page"] == GUIDE_PAGES[-1]
                and quick_guide.get("first_run", False)
            ):
                settings["first_run_completed"] = True
                if not save_settings(settings):
                    settings["first_run_completed"] = False
                    close_quick_guide()
                    notice = (
                        "No se pudo completar la bienvenida",
                        ["No se pudo guardar first_run_completed en torbox_settings.json."],
                    )
                    return
                play(confirm_sound)
                close_quick_guide()
                return
            guide_change_page(1)
            return
        if quick_guide["page"] != "main":
            return
        action = (
            "achievements", "volume", "music_previous", "music_toggle",
            "music_next", "music_volume", "home", "close", "exit",
        )[
            quick_guide["index"]
        ]
        if action == "achievements":
            quick_guide["page"] = "achievements"
            quick_guide["index"] = 0
            play(confirm_sound)
        elif action == "volume":
            master_volume.toggle_mute()
            play(confirm_sound)
        elif action == "music_previous":
            skip_music(-1)
        elif action == "music_toggle":
            music_player.toggle()
            play(confirm_sound)
        elif action == "music_next":
            skip_music(1)
        elif action == "music_volume":
            guide_adjust_volume(1)
        elif action == "home":
            selected_index = 0
            focus_area = "carousel"
            close_quick_guide()
            play(confirm_sound)
        elif action == "close":
            if launcher.close_active():
                play(back_sound)
                close_quick_guide()
            else:
                play(back_sound)
        elif action == "exit":
            close_quick_guide()
            running = False

    def handle_quick_guide_event(event):
        if event.type == pygame.KEYDOWN:
            if event.key in (pygame.K_ESCAPE, pygame.K_BACKSPACE):
                guide_back()
            elif event.key == pygame.K_UP:
                guide_move(-1)
            elif event.key == pygame.K_DOWN:
                guide_move(1)
            elif event.key == pygame.K_LEFT:
                if quick_guide.get("page") in GUIDE_PAGES:
                    guide_change_page(-1)
                else:
                    guide_adjust_volume(-1)
            elif event.key == pygame.K_RIGHT:
                if quick_guide.get("page") in GUIDE_PAGES:
                    guide_change_page(1)
                else:
                    guide_adjust_volume(1)
            elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                guide_activate()
        elif event.type == pygame.JOYHATMOTION:
            hx, hy = event.value
            if hy > 0:
                guide_move(-1)
            elif hy < 0:
                guide_move(1)
            if hx < 0:
                if quick_guide.get("page") in GUIDE_PAGES:
                    guide_change_page(-1)
                else:
                    guide_adjust_volume(-1)
            elif hx > 0:
                if quick_guide.get("page") in GUIDE_PAGES:
                    guide_change_page(1)
                else:
                    guide_adjust_volume(1)
        elif event.type == pygame.JOYBUTTONDOWN:
            if event.button == 0:
                guide_activate()
            elif event.button == 1:
                guide_back()
            elif event.button == 4:
                guide_change_page(-1)
            elif event.button == 5:
                guide_change_page(1)

    def settings_rows(page):
        """Filas (texto, valor, acción, ajustable). Acción None = solo informativa."""
        s = settings
        if page == "user":
            many = len(s["profiles"]) > 1
            return [
                ("Usuario activo", current_user(), "user_cycle" if many else None, many),
                ("Cambiar nombre", "", "user_rename", False),
                ("Crear usuario nuevo", "", "user_new", False),
                ("Cambiar foto de perfil", "", "user_photo", False),
                ("Abrir carpeta de fotos", "", "user_folder", False),
                ("Restablecer perfil de fábrica", "", "factory_reset", False),
                ("Volver", "", "back", False),
            ]
        if page == "control":
            try:
                pad_name = joystick.get_name() if joystick is not None else "No detectado"
            except Exception:
                pad_name = "No detectado"
            return [
                ("Mando", pad_name[:26], None, False),
                ("Sensibilidad del stick", f"{s['stick_level']} / 5", "stick", True),
                ("Mandos / Bluetooth de Android" if IS_ANDROID else "Configurar mandos de Windows", "", "win_joy", False),
                ("Volver", "", "back", False),
            ]
        if page == "screen":
            width_now, height_now = screen.get_size()
            return [
                ("Modo", "Pantalla completa" if s["fullscreen"] else "Ventana", "fullscreen", True),
                ("Resolución", f"{width_now} x {height_now}", None, False),
                ("Tamaño de la interfaz", f"{int(round(s['ui_scale'] * 100))}%", "ui_scale", True),
                ("Pantalla de Android" if IS_ANDROID else "Pantalla de Windows", "", "win_display", False),
                ("Volver", "", "back", False),
            ]
        if page == "video":
            return [
                ("Intro de inicio", yes_no(s["show_intro"]), "show_intro", True),
                ("Fondo animado", yes_no(s["animated_bg"]), "animated_bg", True),
                ("Límite de FPS", str(s["fps_limit"]), "fps_limit", True),
                ("FPS de depuración", yes_no(s.get("debug_fps", False)), "debug_fps", True),
                ("Volver", "", "back", False),
            ]
        if page == "audio":
            return [
                ("Efectos SFX", "Activado" if s["sound_on"] else "Desactivado", "sound_on", True),
                ("Volumen de SFX", f"{s['sfx_volume']}%", "sfx_volume", True),
                ("Música de fondo", yes_no(s["music_enabled"]), "music_enabled", True),
                ("Volumen de música", f"{s['music_volume']}%", "music_volume", True),
                ("Sonido de Android" if IS_ANDROID else "Sonido de Windows", "", "win_sound", False),
                ("Volver", "", "back", False),
            ]
        if page == "network":
            net_snap = wifi.snapshot()
            return [
                ("Wi-Fi", "Gestionado por Android" if IS_ANDROID else (net_snap["current"][:24] or "Sin conexión"), None, False),
                ("Internet", "Conectado" if internet.connected else "Sin conexión", None, False),
                ("Administrar redes Wi-Fi", "", "wifi", False),
                ("Ajustes de red de Android" if IS_ANDROID else "Configuración de red de Windows", "", "win_network", False),
                ("Volver", "", "back", False),
            ]
        return [
            ("Usuario", current_user(), "page:user", False),
            ("Control", "", "page:control", False),
            ("Pantalla", "", "page:screen", False),
            ("Video", "", "page:video", False),
            ("Audio", "", "page:audio", False),
            ("Tema visual", THEME_LABELS[s["theme"]], "theme", True),
            ("Red", "", "page:network", False),
            ("Escanear biblioteca", "", "scan_library", False),
            ("Ajustes de Android" if IS_ANDROID else "Ajustes de Windows", "", "win_settings", False),
            ("Volver", "", "back", False),
        ]

    def first_selectable(rows):
        for index, row in enumerate(rows):
            if row[2] is not None:
                return index
        return 0

    def refresh_geometry():
        nonlocal scale, fonts
        next_scale = compute_scale(screen, settings["ui_scale"])
        if abs(next_scale - scale) < 0.0001:
            return
        scale = next_scale
        fonts = make_fonts(scale)

    def apply_display():
        nonlocal screen
        screen = safe_set_display_mode(settings.get("fullscreen", True))
        refresh_geometry()
        try:
            launcher.set_window_handle(pygame.display.get_wm_info().get("window"))
        except Exception:
            pass

    def settings_change(action, direction, wrap=False):
        global PROFILE_ACCENT
        if wrap and action in ("volume", "sfx_volume", "music_volume", "stick"):
            return  # ENTER no hace nada en los deslizadores; se usan IZQ / DER
        if action == "user_cycle":
            settings["active"] = (settings["active"] + direction) % len(settings["profiles"])
        elif action in ("animated_bg", "show_fps", "debug_fps", "sound_on", "show_intro"):
            settings[action] = not settings[action]
        elif action == "fullscreen":
            settings["fullscreen"] = not settings["fullscreen"]
            apply_display()
        elif action == "fps_limit":
            pos = FPS_LIMITS.index(settings["fps_limit"]) + direction
            settings["fps_limit"] = FPS_LIMITS[pos % len(FPS_LIMITS)] if wrap else FPS_LIMITS[clamp(pos, 0, len(FPS_LIMITS) - 1)]
        elif action == "ui_scale":
            pos = UI_SCALES.index(settings["ui_scale"]) + direction
            settings["ui_scale"] = UI_SCALES[pos % len(UI_SCALES)] if wrap else UI_SCALES[clamp(pos, 0, len(UI_SCALES) - 1)]
            refresh_geometry()
        elif action == "stick":
            settings["stick_level"] = clamp(settings["stick_level"] + direction, 1, 5)
        elif action == "volume":
            settings["sfx_volume"] = clamp(
                settings["sfx_volume"] + 5 * direction, 0, 100,
            )
            settings["volume"] = settings["sfx_volume"]
        elif action == "sfx_volume":
            settings["sfx_volume"] = clamp(
                settings["sfx_volume"] + 5 * direction, 0, 100,
            )
            settings["volume"] = settings["sfx_volume"]
        elif action == "music_volume":
            settings["music_volume"] = clamp(
                settings["music_volume"] + 5 * direction, 0, 100,
            )
            music_player.set_volume(settings["music_volume"])
        elif action == "music_enabled":
            settings["music_enabled"] = not settings["music_enabled"]
            music_player.set_enabled(settings["music_enabled"])
        elif action == "theme":
            theme_index = THEME_NAMES.index(settings["theme"])
            settings["theme"] = THEME_NAMES[
                (theme_index + direction) % len(THEME_NAMES)
            ]
            apply_theme(settings["theme"])
            accent = profile_data.get("accent")
            if (
                isinstance(accent, list) and len(accent) == 3
                and all(isinstance(value, int) and 0 <= value <= 255 for value in accent)
            ):
                PROFILE_ACCENT = tuple(accent)
            else:
                PROFILE_ACCENT = THEME_PALETTES[settings["theme"]]["accent"]
            save_settings(settings)
            play(confirm_sound)
            return
        else:
            return
        save_settings(settings)
        play(move_sound)

    def settings_move(direction):
        rows = settings_rows(settings_ui["page"])
        pos = settings_ui["index"] + direction
        while 0 <= pos < len(rows) and rows[pos][2] is None:
            pos += direction
        if 0 <= pos < len(rows):
            settings_ui["index"] = pos
            play(move_sound)

    def settings_adjust(direction):
        rows = settings_rows(settings_ui["page"])
        label, value, action, adjustable = rows[settings_ui["index"]]
        if adjustable and action:
            settings_change(action, direction)

    def settings_back():
        nonlocal settings_ui
        if settings_ui["stack"]:
            settings_ui["page"], settings_ui["index"] = settings_ui["stack"].pop()
            play(back_sound)
        else:
            settings_ui = None
            play(back_sound)

    def open_text_input(title, text, mode):
        nonlocal textinput
        textinput = {"title": title, "text": text, "mode": mode,
                     "row": 0, "col": 0, "shift": not text}

    def settings_activate():
        nonlocal notice, confirm
        rows = settings_rows(settings_ui["page"])
        label, value, action, adjustable = rows[settings_ui["index"]]
        if action is None:
            return
        if action.startswith("page:"):
            settings_ui["stack"].append((settings_ui["page"], settings_ui["index"]))
            settings_ui["page"] = action[5:]
            settings_ui["index"] = first_selectable(settings_rows(settings_ui["page"]))
            play(confirm_sound)
        elif action == "back":
            settings_back()
        elif action == "user_rename":
            open_text_input("Cambiar nombre", current_user(), "rename")
        elif action == "user_new":
            if len(settings["profiles"]) >= MAX_PROFILES:
                notice = ("Límite de usuarios", [f"Se pueden crear hasta {MAX_PROFILES} usuarios."])
            else:
                open_text_input("Crear usuario nuevo", "", "new")
        elif action == "user_photo":
            open_picker()
        elif action == "user_folder":
            try:
                AVATARS_DIR.mkdir(parents=True, exist_ok=True)
                if os.name == "nt":
                    os.startfile(str(AVATARS_DIR))
                else:
                    subprocess.Popen(["xdg-open", str(AVATARS_DIR)])
            except Exception as exc:
                notice = ("No se pudo abrir la carpeta", [str(exc)])
        elif action == "factory_reset":
            confirm = {
                "title": "Restablecer perfil de fábrica",
                "lines": [
                    "Se borrarán Gamertag, avatar y logros guardados.",
                    "Torbox360 volverá a la pantalla de primer inicio.",
                ],
                "options": [
                    ("Restablecer perfil", "factory_reset"),
                    ("Cancelar", "cancel"),
                ],
                "index": 1,
            }
        elif action == "scan_library":
            cover_manager.request_scan(items, cover_paths.keys(), refresh=True)
            notice = ("Escaneo de biblioteca", [
                "Se buscarán juegos y carátulas en segundo plano.",
            ])
        elif action == "wifi":
            play(confirm_sound)
            open_wifi()
        elif action in ("win_settings", "win_display", "win_sound", "win_joy", "win_network"):
            try:
                if IS_ANDROID:
                    open_android_settings(ANDROID_SETTINGS_FOR_ACTION[action])
                elif os.name != "nt":
                    raise RuntimeError("Esta opción solo está disponible en Windows")
                elif action == "win_joy":
                    windows_popen(["control.exe", "joy.cpl"], hide_console=True)
                else:
                    os.startfile({
                        "win_settings": "ms-settings:",
                        "win_display": "ms-settings:display",
                        "win_sound": "ms-settings:sound",
                        "win_network": "ms-settings:network",
                    }[action])
            except Exception as exc:
                notice = (
                    "No se pudieron abrir los ajustes de Android" if IS_ANDROID
                    else "No se pudo abrir el panel de Windows",
                    [str(exc)],
                )
        elif adjustable:
            settings_change(action, 1, wrap=True)

    def finish_text_input():
        nonlocal textinput, notice
        ti = textinput
        name = clean_name(ti["text"])
        if not name:
            notice = ("Nombre vacío", ["Escribí un nombre para el usuario."])
            return
        others = [
            n for i, n in enumerate(settings["profiles"])
            if not (ti["mode"] == "rename" and i == settings["active"])
        ]
        if any(n.casefold() == name.casefold() for n in others):
            notice = ("Nombre repetido", ["Ya existe un usuario llamado " + name + "."])
            return
        if ti["mode"] == "rename":
            old_name = settings["profiles"][settings["active"]]
            if old_name in settings["avatars"]:
                settings["avatars"][name] = settings["avatars"].pop(old_name)
            settings["profiles"][settings["active"]] = name
        else:
            settings["profiles"].append(name)
            settings["active"] = len(settings["profiles"]) - 1
        save_settings(settings)
        textinput = None
        play(confirm_sound)

    def text_backspace():
        textinput["text"] = textinput["text"][:-1]
        if not textinput["text"]:
            textinput["shift"] = True

    def kb_move(dx, dy):
        ti = textinput
        last_row = len(KB_ROWS)
        row, col = ti["row"], ti["col"]
        if dy:
            new_row = clamp(row + dy, 0, last_row)
            if new_row != row:
                if new_row == last_row:
                    col = min(len(KB_SPECIAL) - 1, col * len(KB_SPECIAL) // 10)
                elif row == last_row:
                    col = min(9, col * 10 // len(KB_SPECIAL) + 1)
                row = new_row
        if dx:
            cols = 10 if row < last_row else len(KB_SPECIAL)
            col = clamp(col + dx, 0, cols - 1)
        if (row, col) != (ti["row"], ti["col"]):
            ti["row"], ti["col"] = row, col
            play(move_sound)

    def kb_press():
        ti = textinput
        if ti["row"] < len(KB_ROWS):
            char = KB_ROWS[ti["row"]][ti["col"]]
            if ti["shift"]:
                char = char.upper()
            if len(ti["text"]) < MAX_NAME_LEN:
                ti["text"] += char
                ti["shift"] = False
        elif ti["col"] == 0:
            ti["shift"] = not ti["shift"]
        elif ti["col"] == 1:
            if ti["text"] and len(ti["text"]) < MAX_NAME_LEN:
                ti["text"] += " "
        elif ti["col"] == 2:
            text_backspace()
        else:
            finish_text_input()

    def open_picker():
        nonlocal picker
        picker = {"entries": [("", None)] + list_image_candidates(), "index": 0, "scroll": 0}

    def picker_move(direction):
        pk = picker
        new_index = clamp(pk["index"] + direction, 0, len(pk["entries"]) - 1)
        if new_index != pk["index"]:
            pk["index"] = new_index
            if new_index < pk["scroll"]:
                pk["scroll"] = new_index
            elif new_index >= pk["scroll"] + PICKER_ROWS:
                pk["scroll"] = new_index - PICKER_ROWS + 1
            play(move_sound)

    def picker_choose():
        nonlocal picker, notice
        label, path = picker["entries"][picker["index"]]
        user = current_user()
        try:
            if path is None:
                settings["avatars"].pop(user, None)
            else:
                settings["avatars"][user] = import_avatar(user, path)
            save_settings(settings)
            picker = None
            play(confirm_sound)
        except Exception as exc:
            notice = ("No se pudo usar la imagen", [str(exc)])

    def handle_picker_event(event):
        nonlocal picker, last_hat
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_UP:
                picker_move(-1)
            elif event.key == pygame.K_DOWN:
                picker_move(1)
            elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                picker_choose()
            elif event.key in (pygame.K_ESCAPE, pygame.K_BACKSPACE):
                picker = None
                play(back_sound)
        elif event.type == pygame.JOYHATMOTION:
            hx, hy = event.value
            if hy > 0 and last_hat[1] <= 0:
                picker_move(-1)
            elif hy < 0 and last_hat[1] >= 0:
                picker_move(1)
            last_hat = (hx, hy)
        elif event.type == pygame.JOYBUTTONDOWN:
            if event.button == 0:
                picker_choose()
            elif event.button == 1:
                picker = None
                play(back_sound)

    def nav_horizontal(direction):
        if wifi_ui is not None:
            wifi_horizontal(direction)
        elif gallery_open:
            move_gallery(dx=direction)
        elif picker is not None:
            return
        elif textinput is not None:
            kb_move(direction, 0)
        elif settings_ui is not None:
            settings_adjust(direction)
        else:
            move_horizontal(direction)

    def nav_vertical(direction):
        if wifi_ui is not None:
            wifi_vertical(direction)
        elif gallery_open:
            move_gallery(dy=direction)
        elif picker is not None:
            picker_move(direction)
        elif textinput is not None:
            kb_move(0, direction)
        elif settings_ui is not None:
            settings_move(direction)
        else:
            move_vertical(direction)

    def handle_text_event(event):
        nonlocal textinput, last_hat
        ti = textinput
        if event.type == pygame.KEYDOWN:
            if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                finish_text_input()
            elif event.key == pygame.K_ESCAPE:
                textinput = None
                play(back_sound)
            elif event.key == pygame.K_BACKSPACE:
                text_backspace()
            elif event.key == pygame.K_LEFT:
                kb_move(-1, 0)
            elif event.key == pygame.K_RIGHT:
                kb_move(1, 0)
            elif event.key == pygame.K_UP:
                kb_move(0, -1)
            elif event.key == pygame.K_DOWN:
                kb_move(0, 1)
            elif event.unicode and event.unicode.isprintable() and len(ti["text"]) < MAX_NAME_LEN:
                ti["text"] += event.unicode
                ti["shift"] = False
        elif event.type == pygame.JOYHATMOTION:
            hx, hy = event.value
            if hx != 0 and last_hat[0] == 0:
                kb_move(1 if hx > 0 else -1, 0)
            if hy > 0 and last_hat[1] <= 0:
                kb_move(0, -1)
            elif hy < 0 and last_hat[1] >= 0:
                kb_move(0, 1)
            last_hat = (hx, hy)
        elif event.type == pygame.JOYBUTTONDOWN:
            if event.button == 0:
                kb_press()
            elif event.button == 1:
                textinput = None
                play(back_sound)
            elif event.button == 2:
                text_backspace()
            elif event.button == 7:
                finish_text_input()

    def handle_settings_event(event):
        nonlocal last_hat
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_UP:
                settings_move(-1)
            elif event.key == pygame.K_DOWN:
                settings_move(1)
            elif event.key == pygame.K_LEFT:
                settings_adjust(-1)
            elif event.key == pygame.K_RIGHT:
                settings_adjust(1)
            elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                settings_activate()
            elif event.key in (pygame.K_ESCAPE, pygame.K_BACKSPACE):
                settings_back()
        elif event.type == pygame.JOYHATMOTION:
            hx, hy = event.value
            if hx != 0 and last_hat[0] == 0:
                settings_adjust(1 if hx > 0 else -1)
            if hy > 0 and last_hat[1] <= 0:
                settings_move(-1)
            elif hy < 0 and last_hat[1] >= 0:
                settings_move(1)
            last_hat = (hx, hy)
        elif event.type == pygame.JOYBUTTONDOWN:
            if event.button == 0:
                settings_activate()
            elif event.button == 1:
                settings_back()

    # ------------------------------------------------------------------
    # GESTOR DE REDES WI-FI: modal con la lista de redes (netsh en hilos
    # daemon), teclado de contraseña y avisos. Ratón, teclado y mando comparten
    # estos manejadores; nada de aquí espera a un proceso externo.
    # ------------------------------------------------------------------
    def set_cursor(visible):
        nonlocal mouse_visible
        if visible != mouse_visible:
            mouse_visible = visible
            try:
                pygame.mouse.set_visible(visible)
            except Exception:
                pass

    def mouse_wake():
        nonlocal mouse_hide_at
        set_cursor(True)
        mouse_hide_at = time.monotonic() + 4.0

    def wifi_typing():
        return wifi_ui is not None and wifi_ui["mode"] == "keyboard"

    def wifi_status(text, kind="info", seconds=6.0):
        """Mensaje de estado dentro del modal (kind: info, busy, ok, err)."""
        if wifi_ui is not None:
            wifi_ui["status"] = {
                "text": text, "kind": kind,
                "until": None if seconds is None else time.monotonic() + seconds,
            }

    def open_wifi():
        nonlocal wifi_ui, notice
        if IS_ANDROID:
            # En Android se usan los Ajustes de Wi-Fi nativos del sistema.
            try:
                open_android_settings("wifi")
            except Exception as exc:
                notice = ("No se pudieron abrir los ajustes de Wi-Fi", [str(exc)])
            return
        wifi_ui = {
            "mode": "list", "index": 0, "scroll": 0, "visible": WIFI_VISIBLE_ROWS,
            "status": None, "kb": None, "hits": [], "touched": False,
            "sel_ssid": None, "scan_id": -1,
        }
        wifi.scan()  # hilo daemon: Pygame sigue dibujando mientras tanto

    def wifi_scroll_fix(count=None):
        ui = wifi_ui
        if count is None:
            count = len(wifi.snapshot()["networks"])
        visible = max(1, ui.get("visible", WIFI_VISIBLE_ROWS))
        ui["scroll"] = clamp(ui["scroll"], 0, max(0, count - visible))
        net_index = ui["index"] - 1
        if net_index < 0:
            return
        if net_index < ui["scroll"]:
            ui["scroll"] = net_index
        elif net_index >= ui["scroll"] + visible:
            ui["scroll"] = net_index - visible + 1

    def wifi_set_index(index, sound=True):
        ui = wifi_ui
        snap = wifi.snapshot()
        nets = snap["networks"]
        last_index = len(nets) + int(bool(snap["ethernet"]))
        index = clamp(index, 0, last_index)
        ui["touched"] = True
        if index == ui["index"]:
            return
        ui["index"] = index
        ui["sel_ssid"] = nets[index - 1]["ssid"] if 0 < index <= len(nets) else None
        wifi_scroll_fix(len(nets))
        if sound:
            play(move_sound)

    def wifi_sync_selection(snap):
        """Tras cada búsqueda mantiene el foco en la misma red (la lista se reordena)."""
        ui = wifi_ui
        if snap["scan_id"] == ui["scan_id"]:
            return
        ui["scan_id"] = snap["scan_id"]
        nets = snap["networks"]
        if not nets:
            ui["index"] = int(bool(snap["ethernet"]))
            ui["scroll"], ui["sel_ssid"] = 0, None
            return
        target = None
        if ui["sel_ssid"]:
            target = next((i for i, n in enumerate(nets) if n["ssid"] == ui["sel_ssid"]), None)
        if target is not None:
            ui["index"] = target + 1
        elif not ui["touched"]:
            ui["index"] = 1
        else:
            ui["index"] = clamp(ui["index"], 0, len(nets))
        ui["sel_ssid"] = nets[ui["index"] - 1]["ssid"] if ui["index"] > 0 else None
        wifi_scroll_fix(len(nets))

    def wifi_refresh():
        if wifi.scan():
            play(confirm_sound)
        elif wifi.snapshot()["connecting"]:
            wifi_status("Esperá a que termine la conexión para actualizar.", "info")

    def wifi_open_network_settings():
        try:
            if IS_ANDROID:
                open_android_settings("wifi")
            elif os.name != "nt":
                raise RuntimeError("Esta opción solo está disponible en Windows.")
            os.startfile("ms-settings:network")
        except Exception as exc:
            wifi_status(f"No se pudo abrir Configuración de Red: {exc}", "err", 8.0)

    def start_wifi_connect(net, password):
        if wifi.connect(net, password):
            play(confirm_sound)
        else:
            wifi_status("Ya hay una conexión en curso, esperá un momento.", "info")
            play(back_sound)

    def wifi_open_keyboard(net):
        ui = wifi_ui
        ui["mode"] = "keyboard"
        ui["kb"] = {
            "net": net, "text": "", "row": 0, "col": 0, "layer": 0,
            "show": False, "typed_at": 0.0, "error": "",
        }
        play(confirm_sound)

    def wifi_activate():
        ui = wifi_ui
        snap = wifi.snapshot()
        if ui["index"] == 0:
            wifi_refresh()
            return
        nets = snap["networks"]
        if ui["index"] == len(nets) + 1 and snap["ethernet"]:
            wifi_open_network_settings()
            return
        if not 0 < ui["index"] <= len(nets):
            return
        net = nets[ui["index"] - 1]
        ssid = net["ssid"]
        if snap["connecting"]:
            wifi_status("Ya hay una conexión en curso, esperá un momento.", "info")
            play(back_sound)
            return
        if snap["current"] and snap["current"].casefold() == ssid.casefold():
            wifi_status(f"Ya estás conectado a {ssid}.", "ok")
            play(confirm_sound)
            return
        if ssid.casefold() in snap["profiles"] or net["kind"] == "open":
            # Perfil guardado en Windows (o red abierta): conexión directa.
            start_wifi_connect(net, None)
        elif net["kind"] in ("psk", "sae"):
            wifi_open_keyboard(net)
        else:
            wifi_status(
                f"Las redes {net['label']} no se configuran desde aquí: conectala desde Windows.",
                "err", 8.0,
            )
            play(back_sound)

    def wifi_forget():
        ui = wifi_ui
        if ui["mode"] != "list" or ui["index"] == 0:
            return
        snap = wifi.snapshot()
        nets = snap["networks"]
        if not 0 < ui["index"] <= len(nets):
            return
        ssid = nets[ui["index"] - 1]["ssid"]
        if ssid.casefold() not in snap["profiles"]:
            wifi_status("Esa red no está guardada en Windows.", "info")
            return
        if wifi.forget(ssid):
            play(confirm_sound)
        else:
            wifi_status("Esperá a que termine la operación en curso.", "info")

    def wifi_back():
        nonlocal wifi_ui
        if wifi_ui["mode"] == "keyboard":
            wifi_ui["mode"] = "list"
            wifi_ui["kb"] = None
        else:
            wifi_ui = None
        play(back_sound)

    # ---- teclado virtual de contraseña ---------------------------------
    def wifi_kb_move(dx, dy):
        kb = wifi_ui["kb"]
        last_row = len(WIFI_KB_LAYERS[0])

        def cols_of(r):
            return WIFI_KB_COLS if r < last_row else len(WIFI_KB_SPECIAL)

        row, col = kb["row"], kb["col"]
        if dy:
            new_row = clamp(row + dy, 0, last_row)
            if new_row != row:
                col = min(cols_of(new_row) - 1, int((col + 0.5) * cols_of(new_row) / cols_of(row)))
                row = new_row
        if dx:
            col = clamp(col + dx, 0, cols_of(row) - 1)
        if (row, col) != (kb["row"], kb["col"]):
            kb["row"], kb["col"] = row, col
            play(move_sound)

    def wifi_kb_type(char):
        kb = wifi_ui["kb"]
        if len(kb["text"]) < WIFI_MAX_PSK:
            kb["text"] += char
            kb["typed_at"] = time.monotonic()
            kb["error"] = ""
            if kb["layer"] == 1:
                kb["layer"] = 0  # Mayús actúa sobre una sola letra

    def wifi_kb_backspace():
        kb = wifi_ui["kb"]
        kb["text"] = kb["text"][:-1]
        kb["error"] = ""

    def wifi_kb_toggle_show():
        kb = wifi_ui["kb"]
        kb["show"] = not kb["show"]
        play(move_sound)

    def wifi_kb_confirm():
        ui = wifi_ui
        kb = ui["kb"]
        net = kb["net"]
        need = WIFI_MIN_PSK if net.get("kind") == "psk" else 1
        count = len(kb["text"])
        if count < need or count > WIFI_MAX_PSK:
            kb["error"] = f"La clave debe tener entre {need} y {WIFI_MAX_PSK} caracteres."
            play(back_sound)
            return
        password = kb["text"]
        ui["mode"] = "list"
        ui["kb"] = None
        start_wifi_connect(net, password)

    def wifi_kb_press():
        kb = wifi_ui["kb"]
        row, col = kb["row"], kb["col"]
        if row < len(WIFI_KB_LAYERS[0]):
            wifi_kb_type(WIFI_KB_LAYERS[kb["layer"]][row][col])
            play(move_sound)
            return
        action = WIFI_KB_SPECIAL[col]
        if action == "shift":
            kb["layer"] = 0 if kb["layer"] == 1 else 1
        elif action == "sym":
            kb["layer"] = 0 if kb["layer"] == 2 else 2
        elif action == "space":
            wifi_kb_type(" ")
        elif action == "back":
            wifi_kb_backspace()
        elif action == "show":
            wifi_kb_toggle_show()
        else:
            wifi_kb_confirm()
            return
        play(move_sound)

    def wifi_horizontal(direction):
        if wifi_typing():
            wifi_kb_move(direction, 0)

    def wifi_vertical(direction):
        if wifi_typing():
            wifi_kb_move(0, direction)
        else:
            wifi_set_index(wifi_ui["index"] + direction)

    # ---- eventos de teclado / mando ----------------------------------------
    def handle_wifi_event(event):
        nonlocal last_hat
        typing = wifi_typing()
        if event.type == pygame.KEYDOWN:
            key = event.key
            if typing:
                if key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                    wifi_kb_confirm()
                elif key == pygame.K_ESCAPE:
                    wifi_back()
                elif key == pygame.K_BACKSPACE:
                    wifi_kb_backspace()
                elif key == pygame.K_LEFT:
                    wifi_kb_move(-1, 0)
                elif key == pygame.K_RIGHT:
                    wifi_kb_move(1, 0)
                elif key == pygame.K_UP:
                    wifi_kb_move(0, -1)
                elif key == pygame.K_DOWN:
                    wifi_kb_move(0, 1)
                elif event.unicode and event.unicode.isprintable():
                    wifi_kb_type(event.unicode)
            else:
                if key == pygame.K_UP:
                    wifi_vertical(-1)
                elif key == pygame.K_DOWN:
                    wifi_vertical(1)
                elif key == pygame.K_PAGEUP:
                    wifi_set_index(wifi_ui["index"] - wifi_ui["visible"])
                elif key == pygame.K_PAGEDOWN:
                    wifi_set_index(wifi_ui["index"] + wifi_ui["visible"])
                elif key == pygame.K_HOME:
                    wifi_set_index(0)
                elif key == pygame.K_END:
                    wifi_set_index(10 ** 6)
                elif key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                    wifi_activate()
                elif key in (pygame.K_ESCAPE, pygame.K_BACKSPACE):
                    wifi_back()
                elif key in (pygame.K_F5, pygame.K_r):
                    wifi_refresh()
                elif key in (pygame.K_DELETE, pygame.K_x):
                    wifi_forget()
        elif event.type == pygame.JOYHATMOTION:
            hx, hy = event.value
            if hx != 0 and last_hat[0] == 0:
                wifi_horizontal(1 if hx > 0 else -1)
            if hy > 0 and last_hat[1] <= 0:
                wifi_vertical(-1)
            elif hy < 0 and last_hat[1] >= 0:
                wifi_vertical(1)
            last_hat = (hx, hy)
        elif event.type == pygame.JOYBUTTONDOWN:
            button = event.button
            if typing:
                if button == 0:
                    wifi_kb_press()
                elif button == 1:
                    wifi_back()
                elif button == 2:
                    wifi_kb_backspace()
                elif button == 3:
                    wifi_kb_toggle_show()
                elif button == 7:
                    wifi_kb_confirm()
            else:
                if button == 0:
                    wifi_activate()
                elif button == 1:
                    wifi_back()
                elif button == 2:
                    wifi_forget()
                elif button == 3:
                    wifi_refresh()

    # ---- ratón ---------------------------------------------------------------
    def handle_wifi_mouse(event):
        ui = wifi_ui
        if event.type == pygame.MOUSEWHEEL:
            if ui["mode"] == "list":
                wifi_set_index(ui["index"] - event.y)
            return
        pos = getattr(event, "pos", None)
        if pos is None:
            return
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 3:
            wifi_back()  # clic derecho = B
            return
        hit = next(((kind, payload) for rect, kind, payload in ui["hits"]
                    if rect.collidepoint(pos)), None)
        if hit is None:
            return
        kind, payload = hit
        if event.type == pygame.MOUSEMOTION:
            if kind == "refresh" and ui["mode"] == "list":
                wifi_set_index(0)
            elif kind == "net" and ui["mode"] == "list":
                wifi_set_index(payload + 1)
            elif kind == "network_settings" and ui["mode"] == "list":
                wifi_set_index(len(wifi.snapshot()["networks"]) + 1)
            elif kind == "key" and ui["mode"] == "keyboard":
                kb = ui["kb"]
                if (kb["row"], kb["col"]) != payload:
                    kb["row"], kb["col"] = payload
                    play(move_sound)
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if kind == "refresh" and ui["mode"] == "list":
                wifi_set_index(0, sound=False)
                wifi_refresh()
            elif kind == "net" and ui["mode"] == "list":
                wifi_set_index(payload + 1, sound=False)
                wifi_activate()
            elif kind == "network_settings" and ui["mode"] == "list":
                wifi_open_network_settings()
            elif kind == "key" and ui["mode"] == "keyboard":
                kb = ui["kb"]
                kb["row"], kb["col"] = payload
                wifi_kb_press()

    def handle_mouse_event(event):
        """Ratón en el panel principal: el icono de Wi-Fi se resalta y se abre con clic."""
        nonlocal focus_area, top_index
        if wifi_ui is not None:
            handle_wifi_mouse(event)
            return
        if (quick_guide is not None or notice is not None or confirm is not None
                or gallery_open or picker is not None or textinput is not None
                or settings_ui is not None):
            return
        pos = getattr(event, "pos", None)
        if pos is None:
            return
        over = hud_wifi_rect(screen.get_width(), fonts, scale).collidepoint(pos)
        if event.type == pygame.MOUSEMOTION:
            if over and not (focus_area == "top" and top_index == TOP_WIFI_INDEX):
                focus_area = "top"
                top_index = TOP_WIFI_INDEX
                play(move_sound)
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 and over:
            focus_area = "top"
            top_index = TOP_WIFI_INDEX
            play(confirm_sound)
            open_wifi()

    # ---- avisos de estado (conectando / conectado / error) --------------------
    def handle_wifi_notification(ev):
        nonlocal wifi_toast
        kind = ev["kind"]
        text = ev["text"]
        mono = time.monotonic()
        if kind == "connecting":
            wifi_toast = {"text": text, "kind": "busy", "until": None}
            wifi_status(text, "busy", None)
        elif kind == "connected":
            wifi_toast = {"text": text, "kind": "ok", "until": mono + 4.0}
            wifi_status(text, "ok", 6.0)
            play(achievement_sound)
        elif kind == "forgotten":
            wifi_toast = {"text": text, "kind": "info", "until": mono + 3.5}
            wifi_status(text, "info", 6.0)
            play(back_sound)
        else:  # failed, bad_password, error
            wifi_toast = {"text": text, "kind": "err", "until": mono + 5.0}
            detail = text
            if kind == "failed" and ev.get("ssid", "").casefold() in wifi.snapshot()["profiles"]:
                detail = text + "  (X: olvidar red)"
            wifi_status(detail, "err", 8.0)
            play(back_sound)

    while running:
        try:
            pygame.event.pump()
        except pygame.error:
            running = False
            break
        now = time.monotonic()
        launcher.poll_global_escape()
        joystick_ready = controller_connected
        combo_pressed = 6 in pressed_joystick_buttons and 7 in pressed_joystick_buttons
        if combo_pressed and launcher.has_active_child():
            ticks = pygame.time.get_ticks()
            if combo_started_ticks is None:
                combo_started_ticks = ticks
            elif not combo_fired and ((ticks - combo_started_ticks) & 0xFFFFFFFF) >= 1500:
                if launcher.close_active():
                    play(back_sound)
                combo_fired = True
        else:
            combo_started_ticks = None
            combo_fired = False

        # Procesa finalización / restauración de aplicaciones lanzadas.
        state = launcher.snapshot()
        if state["active"]:
            elapsed = now - state["started"]
            if state["restore_requested"]:
                if state["minimized"] or state.get("cancelled"):
                    launcher._restore_window()
                with launcher.lock:
                    launcher.state["active"] = False
                    launcher.state["minimized"] = False
                    launcher.state["process"] = None
            elif elapsed >= TOAST_SECONDS and not state["minimized"]:
                process = state["process"]
                if process is not None and process.poll() is None:
                    launcher.minimize_window()
                    with launcher.lock:
                        launcher.state["minimized"] = True
        elif state.get("error"):
            with launcher.lock:
                launch_error = launcher.state["error"]
                launcher.state["error"] = None
            notice = ("No se pudo iniciar", [str(launch_error)])
            music_player.cancel_transition()

        for event in pygame.event.get():
            if event.type == pygame.JOYBUTTONDOWN:
                pressed_joystick_buttons.add(event.button)
            elif event.type == pygame.JOYBUTTONUP:
                pressed_joystick_buttons.discard(event.button)
            elif event.type == pygame.JOYAXISMOTION and event.axis in joystick_axes:
                joystick_axes[event.axis] = event.value

            # Cursor: aparece al mover el ratón y se oculta con teclado / mando.
            if event.type in (pygame.MOUSEMOTION, pygame.MOUSEBUTTONDOWN):
                mouse_wake()
            elif event.type in (pygame.KEYDOWN, pygame.JOYBUTTONDOWN, pygame.JOYHATMOTION):
                set_cursor(False)
            if event.type == pygame.QUIT:
                running = False

            elif (event.type == pygame.KEYDOWN and event.key == pygame.K_g
                  and onboarding is None and textinput is None and not wifi_typing()):
                # G abre la guía; Tab queda disponible como atajo de música.
                toggle_quick_guide()

            elif onboarding is None and event.type == pygame.JOYBUTTONDOWN and event.button == 8:
                toggle_quick_guide()

            elif (
                event.type == pygame.KEYDOWN and event.key in (pygame.K_n, pygame.K_TAB)
                and dashboard_shortcuts_allowed()
            ):
                skip_music(1)

            elif (
                event.type == pygame.JOYBUTTONDOWN and event.button in (4, 5)
                and dashboard_shortcuts_allowed()
            ):
                skip_music(-1 if event.button == 4 else 1)

            elif onboarding is None and event.type in (
                pygame.MOUSEMOTION, pygame.MOUSEBUTTONDOWN, pygame.MOUSEWHEEL
            ):
                handle_mouse_event(event)

            elif onboarding is not None and event.type in (
                pygame.KEYDOWN, pygame.JOYHATMOTION, pygame.JOYBUTTONDOWN
            ):
                handle_onboarding_event(event)

            elif quick_guide is not None and event.type in (
                pygame.KEYDOWN, pygame.JOYHATMOTION, pygame.JOYBUTTONDOWN
            ):
                handle_quick_guide_event(event)

            elif notice is not None:
                # Con un aviso en pantalla, solo se cierra con ENTER / ESC / A / B.
                if event.type == pygame.KEYDOWN and event.key in (
                    pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_ESCAPE,
                    pygame.K_BACKSPACE, pygame.K_SPACE
                ):
                    notice = None
                    if event.type == pygame.KEYDOWN and event.key in (pygame.K_ESCAPE, pygame.K_BACKSPACE):
                        play(back_sound)
                elif event.type == pygame.JOYBUTTONDOWN and event.button in (0, 1):
                    notice = None
                    if event.button == 1:
                        play(back_sound)

            elif confirm is not None:
                # Diálogo de apagado: flechas/cruceta eligen, ENTER/A acepta, ESC/B cancela.
                last_option = len(confirm["options"]) - 1
                chosen = None
                if event.type == pygame.KEYDOWN:
                    if event.key in (pygame.K_UP, pygame.K_LEFT):
                        confirm["index"] = clamp(confirm["index"] - 1, 0, last_option)
                        play(move_sound)
                    elif event.key in (pygame.K_DOWN, pygame.K_RIGHT):
                        confirm["index"] = clamp(confirm["index"] + 1, 0, last_option)
                        play(move_sound)
                    elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                        chosen = confirm["options"][confirm["index"]][1]
                    elif event.key in (pygame.K_ESCAPE, pygame.K_BACKSPACE):
                        confirm = None
                        play(back_sound)
                elif event.type == pygame.JOYHATMOTION:
                    hx, hy = event.value
                    if hy != 0 and last_hat[1] == 0:
                        confirm["index"] = clamp(confirm["index"] + (-1 if hy > 0 else 1), 0, last_option)
                        play(move_sound)
                    last_hat = (hx, hy)
                elif event.type == pygame.JOYBUTTONDOWN:
                    if event.button == 0:
                        chosen = confirm["options"][confirm["index"]][1]
                    elif event.button == 1:
                        confirm = None
                        play(back_sound)
                if chosen is not None:
                    confirm = None
                    play(confirm_sound)
                    run_power_action(chosen)

            elif wifi_ui is not None and event.type in (
                pygame.KEYDOWN, pygame.JOYHATMOTION, pygame.JOYBUTTONDOWN
            ):
                handle_wifi_event(event)

            elif gallery_open and event.type in (
                pygame.KEYDOWN, pygame.JOYHATMOTION, pygame.JOYBUTTONDOWN
            ):
                if event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_LEFT:
                        move_gallery(dx=-1)
                    elif event.key == pygame.K_RIGHT:
                        move_gallery(dx=1)
                    elif event.key == pygame.K_UP:
                        move_gallery(dy=-1)
                    elif event.key == pygame.K_DOWN:
                        move_gallery(dy=1)
                    elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                        if gallery_items:
                            play(confirm_sound)
                            start_launch(gallery_items[gallery_index])
                    elif event.key in (pygame.K_ESCAPE, pygame.K_BACKSPACE):
                        gallery_open = False
                        play(back_sound)
                elif event.type == pygame.JOYHATMOTION:
                    hx, hy = event.value
                    if hx != 0 and last_hat[0] == 0:
                        move_gallery(dx=1 if hx > 0 else -1)
                    if hy > 0 and last_hat[1] <= 0:
                        move_gallery(dy=-1)
                    elif hy < 0 and last_hat[1] >= 0:
                        move_gallery(dy=1)
                    last_hat = (hx, hy)
                elif event.type == pygame.JOYBUTTONDOWN:
                    if event.button == 0 and gallery_items:
                        play(confirm_sound)
                        start_launch(gallery_items[gallery_index])
                    elif event.button == 1:
                        gallery_open = False
                        play(back_sound)

            elif picker is not None and event.type in (
                pygame.KEYDOWN, pygame.JOYHATMOTION, pygame.JOYBUTTONDOWN
            ):
                handle_picker_event(event)

            elif textinput is not None and event.type in (
                pygame.KEYDOWN, pygame.JOYHATMOTION, pygame.JOYBUTTONDOWN
            ):
                handle_text_event(event)

            elif settings_ui is not None and event.type in (
                pygame.KEYDOWN, pygame.JOYHATMOTION, pygame.JOYBUTTONDOWN
            ):
                handle_settings_event(event)

            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_LEFT:
                    move_horizontal(-1)
                elif event.key == pygame.K_RIGHT:
                    move_horizontal(1)
                elif event.key == pygame.K_UP:
                    move_vertical(-1)
                elif event.key == pygame.K_DOWN:
                    move_vertical(1)
                elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                    activate_current()
                elif event.key in (pygame.K_ESCAPE, pygame.K_BACKSPACE):
                    # ESC sigue siendo Guía global al ejecutar un juego; en el menú
                    # también produce el SFX de volver sin cerrar Torbox360.
                    play(back_sound)

            elif event.type == pygame.JOYHATMOTION:
                hx, hy = event.value
                if hx != 0 and last_hat[0] == 0:
                    move_horizontal(1 if hx > 0 else -1)
                if hy > 0 and last_hat[1] <= 0:
                    move_vertical(-1)
                elif hy < 0 and last_hat[1] >= 0:
                    move_vertical(1)
                last_hat = (hx, hy)

            elif event.type == pygame.JOYBUTTONDOWN:
                if event.button == 0:
                    activate_current()
                elif event.button == 1:
                    play(back_sound)

            elif event.type == pygame.JOYDEVICEADDED:
                try:
                    if joystick is None:
                        joystick = pygame.joystick.Joystick(event.device_index)
                        joystick.init()
                        controller_connected = True
                except Exception:
                    pass

            elif event.type == pygame.JOYDEVICEREMOVED:
                try:
                    if joystick is not None:
                        joystick.quit()
                except Exception:
                    pass
                joystick = None
                controller_connected = False
                pressed_joystick_buttons.clear()
                joystick_axes = {0: 0.0, 1: 0.0}
                last_hat = (0, 0)

        if mouse_visible and time.monotonic() > mouse_hide_at:
            set_cursor(False)

        # Ejes desde eventos; evita sondear el dispositivo en cada fotograma.
        joystick_ready = controller_connected
        if joystick_ready and time.monotonic() >= axis_cooldown_until:
            axis_x = joystick_axes[0]
            axis_y = joystick_axes[1]
            threshold = STICK_THRESHOLDS.get(settings["stick_level"], 0.70)
            if onboarding is not None:
                if abs(axis_y) > threshold:
                    onboarding_move(dy=-1 if axis_y < 0 else 1)
                    axis_cooldown_until = time.monotonic() + 0.22
                elif abs(axis_x) > threshold:
                    onboarding_move(dx=1 if axis_x > 0 else -1)
                    axis_cooldown_until = time.monotonic() + 0.22
            elif quick_guide is not None:
                if abs(axis_y) > threshold:
                    guide_move(-1 if axis_y < 0 else 1)
                    axis_cooldown_until = time.monotonic() + 0.22
                elif abs(axis_x) > threshold:
                    if quick_guide.get("page") in GUIDE_PAGES:
                        guide_change_page(1 if axis_x > 0 else -1)
                    else:
                        guide_adjust_volume(1 if axis_x > 0 else -1)
                    axis_cooldown_until = time.monotonic() + 0.22
            elif notice is None and confirm is None and abs(axis_x) > threshold:
                nav_horizontal(1 if axis_x > 0 else -1)
                axis_cooldown_until = time.monotonic() + 0.22
            elif notice is None and confirm is None and abs(axis_y) > threshold:
                nav_vertical(1 if axis_y > 0 else -1)
                axis_cooldown_until = time.monotonic() + 0.22

        wifi_snap = wifi.snapshot()
        music_player.tick()
        cover_images_loaded = 0
        if pending_cover_images:
            apply_cover_image(pending_cover_images.pop(0))
            cover_images_loaded += 1
        for _ in range(16):
            try:
                cover_event = cover_manager.events.get_nowait()
            except queue.Empty:
                break
            event_kind = cover_event[0]
            if event_kind == "library":
                items = cover_event[1]
                cover_paths = {
                    key: COVERS_DIR / filename
                    for key, filename in cover_event[2].items()
                }
                cover_paths_normalized = {
                    "".join(ch for ch in key if ch.isalnum()): path
                    for key, path in cover_paths.items()
                }
                gallery_items = [
                    item for item in items
                    if item.kind in ("xenia_game", "native_game")
                ]
                selected_index = clamp(selected_index, 0, max(0, len(items) - 1))
                gallery_index = clamp(gallery_index, 0, max(0, len(gallery_items) - 1))
                for canonical, names in aliases.items():
                    if canonical in cover_images or canonical in pending_cover_keys:
                        continue
                    candidate = next(
                        (cover_paths[name.casefold()] for name in names
                         if name.casefold() in cover_paths),
                        None,
                    )
                    if candidate is not None:
                        pending_cover_keys.add(canonical)
                        cover_manager.request_image(canonical, candidate)
                for item in items:
                    apply_item_cover(item)
            elif event_kind == "cover":
                _, cache_key, filename = cover_event
                path = COVERS_DIR / filename
                cover_paths[cache_key] = path
                if cache_key not in pending_cover_keys:
                    pending_cover_keys.add(cache_key)
                    cover_manager.request_image(cache_key, path)
            elif event_kind == "image":
                if cover_images_loaded:
                    pending_cover_images.append(cover_event)
                else:
                    apply_cover_image(cover_event)
                    cover_images_loaded += 1
            elif event_kind == "complete":
                settings["cover_cache"] = dict(cover_manager.cache)
                save_settings(settings)
                notice = ("Escaneo completado", [
                    f"Carátulas disponibles: {cover_event[1]}",
                ])
        if pending_launch is not None and now >= pending_launch["deadline"]:
            launch = pending_launch
            pending_launch = None
            launch_now(launch["item"], launch["label"])
        for wifi_event in wifi.take_events():
            handle_wifi_notification(wifi_event)
        if wifi_ui is not None:
            wifi_sync_selection(wifi_snap)
            wifi_scroll_fix(len(wifi_snap["networks"]))
        if wifi_toast is not None:
            if wifi_toast["kind"] == "busy":
                if not wifi_snap["connecting"]:
                    wifi_toast = None
            elif wifi_toast["until"] is not None and now >= wifi_toast["until"]:
                wifi_toast = None

        state = launcher.snapshot()
        should_suspend_music = (
            state["active"]
            and state.get("group") in (BROWSER_GROUPS | {"xenia", "xenia_dashboard"})
        )
        if should_suspend_music and not music_suspended:
            music_player.pause_for_app()
        elif not should_suspend_music and music_suspended:
            music_player.resume_from_app()
        music_suspended = should_suspend_music
        begin_frame_surfaces()
        avatar_file = settings["avatars"].get(current_user())
        avatar_surface = (
            circle_image(AVATARS_DIR / avatar_file, int(19 * scale) * 2, check_mtime=False)
            if avatar_file else None
        )
        if gallery_open:
            draw_game_gallery(
                screen, fonts, scale, gallery_items, gallery_index, cover_images,
                current_user(), profile_gamerscore(profile_data, current_user()),
                internet.connected, controller_connected,
            )
        else:
            draw_dashboard(
                screen, fonts, scale, items, selected_index, focus_area,
                cover_images, internet.connected, controller_connected, now,
                state, bottom_index, top_index,
                current_user(), settings["animated_bg"], avatar_surface,
                profile_gamerscore(profile_data, current_user()),
                wifi_tip=(("Wi-Fi: " + wifi_snap["current"]) if wifi_snap["current"] else "Red Wi-Fi"),
            )
        if music_toast is not None:
            if now >= music_toast["until"]:
                music_toast = None
            elif not state["active"] and onboarding is None:
                draw_music_toast(screen, fonts, music_toast, scale)
        if achievement_toast is not None:
            elapsed_achievement = time.monotonic() - achievement_toast.get("started", 0.0)
            if elapsed_achievement < 4.2:
                draw_achievement_banner(screen, fonts, achievement_toast, scale)
            else:
                achievement_toast = None
        if wifi_toast is not None and wifi_ui is None:
            draw_wifi_toast(screen, fonts, wifi_toast, scale,
                            int(66 * scale) if state["active"] else 0)
        if settings.get("debug_fps", False):
            fps_surface = cached_text(
                fonts["small"], f"{clock.get_fps():.0f} FPS", MUTED,
            )
            screen.blit(fps_surface, (
                screen.get_width() - fps_surface.get_width() - int(45 * scale), int(86 * scale)
            ))
        if settings_ui is not None:
            draw_settings(
                screen, fonts, SETTINGS_TITLES.get(settings_ui["page"], "Ajustes"),
                settings_rows(settings_ui["page"]), settings_ui["index"], scale,
            )
        if picker is not None:
            pick_path = picker["entries"][picker["index"]][1]
            draw_picker(
                screen, fonts, picker, scale,
                circle_image(pick_path, int(150 * scale), check_mtime=False)
                if pick_path is not None else None,
            )
        if textinput is not None:
            draw_textinput(screen, fonts, textinput, scale)
        if wifi_ui is not None:
            draw_wifi(screen, fonts, wifi_ui, wifi_snap, scale)
        if confirm is not None:
            draw_confirm(screen, fonts, confirm, scale)
        if notice is not None:
            draw_notice(screen, fonts, notice, scale)
        if quick_guide is not None:
            draw_quick_guide(
                screen, fonts, quick_guide, scale, current_user(),
                profile_gamerscore(profile_data, current_user()),
                profile_data, master_volume.snapshot(), music_player,
            )
        if onboarding is not None:
            draw_onboarding(screen, fonts, onboarding, scale)
        pygame.display.flip()
        clock.tick(settings["fps_limit"])

    # Salida limpia: cierra Xenia / Edge / Chrome lanzados y libera el Job Object.
    cover_manager.close()
    music_player.close()
    internet.close()
    try:
        launcher.shutdown()
    except Exception:
        pass
    try:
        if joystick is not None:
            joystick.quit()
    except Exception:
        pass
    try:
        pygame.quit()
    except Exception:
        pass


if __name__ == "__main__":
    try:
        try:  # TORBOX v1.7: tarjeta "+" (nunca debe impedir el arranque)
            import torbox_emulators_mobile
            torbox_emulators_mobile.install(globals())
        except Exception as _tbx_exc:
            print("[Torbox v1.7] tarjeta + no disponible:", _tbx_exc)
        import touch_overlay
        touch_overlay.install(globals())
        main()
    except KeyboardInterrupt:
        try:
            pygame.quit()
        except Exception:
            pass
        sys.exit(0)
    except Exception:
        # Último recurso: guarda el error en un log y avisa, en vez de cerrarse sin decir nada.
        import traceback
        details = traceback.format_exc()
        try:
            LOG_FILE.write_text(details, encoding="utf-8")
        except OSError:
            pass
        try:
            pygame.quit()
        except Exception:
            pass
        if os.name == "nt":
            try:
                ctypes.windll.user32.MessageBoxW(
                    0,
                    "Torbox360 encontró un error inesperado y se cerró.\n\n"
                    + details[-600:] + "\n\nDetalle guardado en:\n" + str(LOG_FILE),
                    "Torbox360",
                    0x10,
                )
            except Exception:
                pass
        sys.exit(1)
