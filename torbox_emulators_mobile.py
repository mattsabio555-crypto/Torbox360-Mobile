# -*- coding: utf-8 -*-
"""Emuladores y accesos locales adicionales para Torbox360 Mobile."""
from __future__ import annotations

import json
import os
import re
import sys
import time
import traceback
import types
from pathlib import Path

import pygame

VERSION = "1.7"
PLUS_KIND = "torbox_emulators_add"
ITEM_KIND = "torbox_emulator"
PLUS_TITLE = "Agregar Emulador, App o Juego"
SUPPORTED_EXTENSIONS = {
    ".apk", ".pkg", ".fpkg", ".iso", ".chd", ".rvz", ".cso", ".nsp",
    ".xci", ".bin", ".cue", ".zip", ".7z", ".gcz", ".wbfs", ".wia",
    ".3ds", ".cia", ".nds", ".gba", ".gbc", ".nes", ".sfc", ".smc",
    ".dol", ".elf", ".wad", ".exe", ".msi",
}
EXTENSION_PACKAGES = {
    ".rvz": ("org.dolphinemu.dolphinemu",),
    ".gcz": ("org.dolphinemu.dolphinemu",),
    ".wbfs": ("org.dolphinemu.dolphinemu",),
    ".wia": ("org.dolphinemu.dolphinemu",),
    ".chd": ("org.ppsspp.ppsspp", "org.ppsspp.ppssppgold",
             "xyz.aethersx2.android"),
    ".cso": ("org.ppsspp.ppsspp", "org.ppsspp.ppssppgold",
             "xyz.aethersx2.android"),
    ".nsp": ("org.sudachi.sudachi_emu", "com.yuzu.yuzu_emu"),
    ".xci": ("org.sudachi.sudachi_emu", "com.yuzu.yuzu_emu"),
    ".3ds": ("org.azahar.emu", "org.citra.citra_emu"),
    ".cia": ("org.azahar.emu", "org.citra.citra_emu"),
}
EMULATOR_SEARCH_WORDS = {
    "vita": ("vita3k", "org.vita3k.emulator"),
    "ps3": ("aps3e",),
    "dolphin": ("dolphin", "org.dolphinemu.dolphinemu"),
    "ps2": ("nethersx2", "aethersx2", "xyz.aethersx2.android"),
    "psp": ("ppsspp", "org.ppsspp"),
    "3ds": ("azahar", "citra", "org.azahar.emu"),
    "switch": ("sudachi", "yuzu"),
    "windows": ("winlator",),
}
ANDROID = (
    hasattr(sys, "getandroidapilevel")
    or "ANDROID_ARGUMENT" in os.environ
    or "ANDROID_ROOT" in os.environ
)

_G = {}
_OVERLAY = None
_MAIN_ITEMS = None


def _activity():
    from jnius import autoclass
    for class_name in (
        "org.kivy.android.PythonActivity", "org.renpy.android.PythonActivity",
    ):
        try:
            activity = autoclass(class_name).mActivity
            if activity is not None:
                return activity
        except Exception:
            continue
    raise RuntimeError("PythonActivity no disponible")


def _android_sdk():
    try:
        from jnius import autoclass
        return int(autoclass("android.os.Build$VERSION").SDK_INT)
    except Exception:
        return 0


def _all_files_access():
    if not ANDROID or _android_sdk() < 30:
        return True
    try:
        from jnius import autoclass
        return bool(autoclass("android.os.Environment").isExternalStorageManager())
    except Exception:
        return False


def _request_all_files_access():
    from jnius import autoclass
    Intent = autoclass("android.content.Intent")
    Settings = autoclass("android.provider.Settings")
    Uri = autoclass("android.net.Uri")
    activity = _activity()
    intent = Intent(
        Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION,
        Uri.parse("package:" + activity.getPackageName()),
    )
    intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
    activity.startActivity(intent)


def _installed_apps():
    if not ANDROID:
        return []
    try:
        activity = _activity()
        manager = activity.getPackageManager()
        applications = manager.getInstalledApplications(0)
        result = []
        for application in applications:
            package = str(application.packageName)
            if not package:
                continue
            try:
                label = str(manager.getApplicationLabel(application))
            except Exception:
                label = package
            result.append({"label": label, "package_name": package})
        return sorted(result, key=lambda row: (row["label"].casefold(),
                                               row["package_name"].casefold()))
    except Exception as exc:
        raise RuntimeError("No se pudieron consultar las apps instaladas: " + str(exc))


def _settings_path():
    value = _G.get("SETTINGS_FILE")
    if value:
        return Path(value)
    return Path(os.environ.get("TORBOX_SETTINGS_FILE", "torbox_settings.json"))


def _read_custom_entries():
    try:
        raw = json.loads(_settings_path().read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return []
    rows = raw.get("torbox_emulators", []) if isinstance(raw, dict) else []
    if not isinstance(rows, list):
        return []
    cleaned = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        name = row.get("name")
        kind = row.get("kind")
        if not isinstance(name, str) or not name.strip() or kind not in ("app", "file"):
            continue
        entry = {"name": name.strip()[:80], "kind": kind}
        for key in ("package_name", "path", "emulator_package", "platform"):
            value = row.get(key)
            if isinstance(value, str) and value:
                entry[key] = value
        if (kind == "app" and entry.get("package_name")) or (
            kind == "file" and entry.get("path")
        ):
            cleaned.append(entry)
    return cleaned


def _save_entry(settings, entry):
    rows = settings.get("torbox_emulators")
    if not isinstance(rows, list):
        rows = _read_custom_entries()
    identity = (
        entry.get("package_name") if entry["kind"] == "app"
        else entry.get("path")
    )
    for old in rows:
        old_identity = old.get("package_name") if entry["kind"] == "app" else old.get("path")
        if old.get("kind") == entry["kind"] and old_identity == identity:
            old.update(entry)
            break
    else:
        rows.append(dict(entry))
    settings["torbox_emulators"] = rows
    saver = _G.get("save_settings")
    if saver is None or not saver(settings):
        raise OSError("No se pudo guardar torbox_settings.json")


def _detect_pkg_platform(path):
    """Clasificación heurística: el magic PKG es común a Vita, PS3 y PS4."""
    try:
        with open(path, "rb") as stream:
            header = stream.read(4096)
    except OSError:
        return "desconocido"
    if len(header) < 4 or header[:4] != b"\x7fPKG":
        return "desconocido"
    text = header.decode("latin-1", "ignore").upper()
    if re.search(r"\bCUSA\d{5}\b", text):
        return "PS4"
    if re.search(r"\b(?:PCSA|PCSE|PCSF|PCSB|PCSC|PCSG|PCSH|PCSD)\d{5}\b", text):
        return "PS Vita"
    if re.search(r"\b(?:NPUB|NPEB|BLUS|BLES|BCUS|BLES|NPJA|NPUA)\d{5}\b", text):
        return "PS3"
    return "PKG sin plataforma identificable"


def _root_directory():
    return Path("/storage/emulated/0") if ANDROID else Path.home()


def _list_directory(path):
    try:
        items = []
        with os.scandir(str(path)) as scan:
            for entry in scan:
                try:
                    if entry.is_dir(follow_symlinks=False):
                        items.append((entry.name, Path(entry.path), True))
                    elif Path(entry.name).suffix.casefold() in SUPPORTED_EXTENSIONS:
                        items.append((entry.name, Path(entry.path), False))
                except OSError:
                    continue
        items.sort(key=lambda row: (not row[2], row[0].casefold()))
        return items
    except OSError as exc:
        raise OSError(f"No se puede explorar {path}: {exc}")


def _launch_package(package_name, path=None):
    if not ANDROID:
        raise RuntimeError("El lanzamiento de aplicaciones solo está disponible en Android.")
    from jnius import autoclass
    activity = _activity()
    manager = activity.getPackageManager()
    intent = manager.getLaunchIntentForPackage(package_name)
    if intent is None:
        raise RuntimeError(f"No está instalada la app {package_name}.")
    intent.addFlags(autoclass("android.content.Intent").FLAG_ACTIVITY_NEW_TASK)
    if path:
        Intent = autoclass("android.content.Intent")
        Uri = autoclass("android.net.Uri")
        File = autoclass("java.io.File")
        try:
            import download_manager
            download_manager._relax_strict_mode()
        except (ImportError, AttributeError):
            raise RuntimeError("download_manager._relax_strict_mode no está disponible.")
        intent.setAction(Intent.ACTION_VIEW)
        mime = _mime_type(path)
        intent.setDataAndType(Uri.fromFile(File(str(path))), mime)
        intent.setPackage(package_name)
        intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
    activity.startActivity(intent)
    return package_name


def _mime_type(path):
    suffix = Path(path).suffix.casefold()
    if suffix == ".apk":
        return "application/vnd.android.package-archive"
    if suffix in (".pkg", ".fpkg"):
        return "application/octet-stream"
    if suffix in (".zip", ".7z"):
        return "application/zip" if suffix == ".zip" else "application/x-7z-compressed"
    return "application/octet-stream"


def _find_installed_package(wanted, apps):
    installed = {row["package_name"].casefold(): row["package_name"] for row in apps}
    for package in wanted:
        match = installed.get(package.casefold())
        if match:
            return match
    return None


def _suggest_emulator(path, platform, apps):
    if platform == "PS Vita":
        words = EMULATOR_SEARCH_WORDS["vita"]
    elif platform == "PS3":
        words = EMULATOR_SEARCH_WORDS["ps3"]
    elif platform == "PS4":
        return None
    elif Path(path).suffix.casefold() in (".exe", ".msi"):
        words = EMULATOR_SEARCH_WORDS["windows"]
    else:
        words = EXTENSION_PACKAGES.get(Path(path).suffix.casefold(), ())
    match = _find_installed_package(words, apps)
    if match:
        return match
    if platform not in ("PS Vita", "PS3", "PS4"):
        suffix = Path(path).suffix.casefold()
        group = (
            "dolphin" if suffix in (".rvz", ".gcz", ".wbfs", ".wia")
            else "ps2" if suffix in (".chd", ".cso")
            else None
        )
        if group:
            keywords = EMULATOR_SEARCH_WORDS[group]
            for row in apps:
                value = (row["label"] + " " + row["package_name"]).casefold()
                if any(word.casefold() in value for word in keywords):
                    return row["package_name"]
    return None


def _font(scale):
    maker = _G.get("make_fonts")
    if maker:
        fonts = maker(scale)
        return fonts.get("notice_body") or fonts.get("bottom")
    return pygame.font.Font(None, max(18, int(25 * scale)))


def _palette(model):
    theme = model.get("settings", {}).get("theme", "xbox_dark")
    accents = {
        "xbox_dark": ((28, 190, 96), (12, 24, 21)),
        "xbox_360": ((103, 210, 45), (24, 37, 20)),
        "wii_clean": ((40, 145, 220), (14, 31, 45)),
        "spider_red": ((225, 48, 65), (45, 16, 25)),
    }
    return accents.get(theme, accents["xbox_dark"])


def draw_emulator_modal(screen, fonts, model, scale):
    width, height = screen.get_size()
    accent, surface_color = _palette(model)
    overlay = pygame.Surface((width, height), pygame.SRCALPHA)
    overlay.fill((0, 0, 0, 190))
    screen.blit(overlay, (0, 0))
    margin = max(14, int(34 * scale))
    panel = pygame.Rect(margin, margin, width - margin * 2, height - margin * 2)
    pygame.draw.rect(screen, _G.get("SURFACE", (12, 18, 22)), panel,
                     border_radius=max(8, int(14 * scale)))
    pygame.draw.rect(screen, accent, panel, max(2, int(2 * scale)),
                     border_radius=max(8, int(14 * scale)))
    font = _font(scale)
    title_font = _G.get("make_fonts", lambda _s: {})(scale).get("notice_title")
    if title_font is None:
        title_font = pygame.font.Font(None, max(24, int(34 * scale)))
    title = model.get("title", "Agregar Emulador, App o Juego")
    screen.blit(title_font.render(title[:70], True, _G.get("WHITE", (245, 245, 245))),
                (panel.left + int(22 * scale), panel.top + int(16 * scale)))
    hint = model.get("hint", "Flechas / mando: mover · A / Enter: elegir · B / Esc: volver")
    screen.blit(font.render(hint[:120], True, _G.get("MUTED", (170, 180, 185))),
                (panel.left + int(22 * scale), panel.bottom - int(38 * scale)))

    left = panel.left + int(22 * scale)
    top = panel.top + int(66 * scale)
    row_h = max(30, int(42 * scale))
    model["hit_rows"] = []
    state = model["state"]
    if state == "menu":
        choices = [
            ("Apps instaladas", "apps"),
            ("Explorar archivos locales", "files"),
            ("Cerrar", "close"),
        ]
    elif state in ("apps", "assign"):
        choices = model.get("visible_rows", [])
    elif state == "files":
        choices = model.get("visible_rows", [])
    elif state == "name":
        choices = [("Nombre: " + model.get("name", ""), "name"),
                   ("Guardar", "save"), ("Cancelar", "back")]
    elif state in ("message", "install_offer"):
        choices = [("Aceptar", "ok"), ("Cancelar", "back")]
    else:
        choices = [("Cerrar", "close")]
    available_h = max(row_h, panel.height - int(128 * scale))
    count = max(1, min(len(choices), available_h // row_h))
    start = model.get("scroll", 0)
    for row_index, row in enumerate(choices[start:start + count]):
        if isinstance(row, dict):
            label = row.get("label", row.get("package_name", ""))
            action = ("entry", start + row_index)
        else:
            label, action = row
        rect = pygame.Rect(left, top + row_index * row_h,
                           panel.width - int(44 * scale), row_h - max(2, int(4 * scale)))
        selected = start + row_index == model.get("index", 0)
        pygame.draw.rect(screen, surface_color if selected else
                         _G.get("SURFACE_ALT", (28, 36, 40)), rect,
                         border_radius=max(4, int(7 * scale)))
        if selected:
            pygame.draw.rect(screen, accent, rect, max(1, int(2 * scale)),
                             border_radius=max(4, int(7 * scale)))
        text = font.render(str(label)[:96], True, _G.get("WHITE", (245, 245, 245)))
        screen.blit(text, (rect.left + int(10 * scale),
                           rect.centery - text.get_height() // 2))
        model["hit_rows"].append((rect, action))

    if state in ("apps", "assign"):
        search_rect = pygame.Rect(left, top - row_h, panel.width - int(44 * scale),
                                  row_h - max(2, int(4 * scale)))
        pygame.draw.rect(screen, _G.get("SURFACE_ALT", (28, 36, 40)), search_rect,
                         border_radius=max(4, int(6 * scale)))
        prefix = "Buscar: " if state == "apps" else "Emulador: "
        text = font.render(prefix + model.get("query", ""), True,
                           _G.get("WHITE", (245, 245, 245)))
        screen.blit(text, (search_rect.left + int(10 * scale),
                           search_rect.centery - text.get_height() // 2))
        model["search_rect"] = search_rect
    elif state == "name":
        model["search_rect"] = pygame.Rect(
            left, top, panel.width - int(44 * scale),
            row_h - max(2, int(4 * scale)),
        )
        pygame.draw.rect(screen, _G.get("SURFACE_ALT", (28, 36, 40)),
                         model["search_rect"], border_radius=max(4, int(6 * scale)))
        text = font.render("Nombre: " + model.get("name", ""), True,
                           _G.get("WHITE", (245, 245, 245)))
        screen.blit(text, (model["search_rect"].left + int(10 * scale),
                           model["search_rect"].centery - text.get_height() // 2))
    else:
        model["search_rect"] = None
    model["panel_rect"] = panel


def _modal_tap(self, pos, args, rects, cards, captured):
    model = args["model"]
    search = model.get("search_rect")
    if search is not None and search.collidepoint(pos):
        model["typing"] = "name" if model["state"] == "name" else "query"
        try:
            pygame.key.start_text_input()
        except pygame.error:
            pass
        return []
    model["typing"] = False
    try:
        pygame.key.stop_text_input()
    except pygame.error:
        pass
    for rect, action in model.get("hit_rows", []):
        if rect.collidepoint(pos):
            if action[0] == "entry":
                model["index"] = action[1]
                model["command"] = "choose"
            else:
                model["command"] = action[1]
            return []
    return []


def _filtered(model):
    rows = model.get("entries", [])
    query = model.get("query", "").casefold().strip()
    if not query:
        return rows
    return [
        row for row in rows
        if query in row.get("label", "").casefold()
        or query in row.get("package_name", "").casefold()
        or query in row.get("name", "").casefold()
    ]


def _set_entries(model, rows):
    model["entries"] = rows
    model["filtered"] = _filtered(model)
    model["index"] = 0
    model["scroll"] = 0


def _show_message(model, title, text, callback=None):
    model["state"] = "message"
    model["typing"] = False
    model["title"] = title
    model["message"] = text
    model["hint"] = text
    model["after_message"] = callback
    model["index"] = 0
    model["scroll"] = 0


def _finish_message(model):
    callback = model.pop("after_message", None)
    return_state = model.pop("return_state", "menu")
    if callback:
        callback()
    else:
        model["state"] = return_state
        model["index"] = 0
        model["scroll"] = 0


def _file_select(model, path):
    suffix = path.suffix.casefold()
    if suffix == ".apk":
        try:
            import download_manager
            ok, message = download_manager.install_apk(str(path))
        except Exception as exc:
            ok, message = False, str(exc)
        if not ok:
            _show_message(model, "No se pudo abrir el instalador", message)
            return
        model["apk_path"] = str(path)
        model["state"] = "install_offer"
        model["title"] = "Instalador nativo abierto"
        model["hint"] = "Al terminar, podés agregar la app instalada al carrusel."
        model["index"] = 0
        return
    platform = _detect_pkg_platform(path) if suffix in (".pkg", ".fpkg") else ""
    model["selected_path"] = str(path)
    model["platform"] = platform
    model["name"] = path.stem[:80]
    model["state"] = "name"
    model["title"] = "Nombre del elemento"
    model["hint"] = "Escribí el nombre con teclado; continuar con Enter."
    model["index"] = 0


def _save_selected_file(model):
    path = model.get("selected_path", "")
    platform = model.get("platform", "")
    if platform == "PS4":
        _show_message(model, "PKG de PS4 detectado",
                      "No hay un emulador PS4 de Android conocido. Se guardará el archivo, "
                      "pero no se podrá abrir desde aquí.")
        model["after_message"] = lambda: _save_file_without_emulator(model)
        return
    try:
        apps = model.get("apps", [])
        suggested = _suggest_emulator(path, platform, apps)
        candidates = apps
        if platform in ("PS Vita", "PS3"):
            words = EMULATOR_SEARCH_WORDS["vita" if platform == "PS Vita" else "ps3"]
            candidates = [
                row for row in apps
                if any(word.casefold() in (row["label"] + " " + row["package_name"]).casefold()
                       for word in words)
            ]
            if not candidates:
                needed = "Vita3K (org.vita3k.emulator)" if platform == "PS Vita" else "aps3e"
                _show_message(model, "Emulador compatible no encontrado",
                              f"Instalá {needed} y volvé a vincular el archivo.")
                return
        candidates = list(candidates)
        candidates.append({"label": "Guardar sin emulador", "package_name": ""})
        model["suggested_package"] = suggested
        model["return_state"] = "assign"
        model["query"] = ""
        _set_entries(model, candidates)
        if suggested:
            for index, row in enumerate(candidates):
                if row.get("package_name") == suggested:
                    model["index"] = index
                    break
        model["state"] = "assign"
        model["title"] = "Elegir emulador instalado"
        model["hint"] = "Elegí una app o Guardar sin emulador; Esc vuelve."
    except Exception as exc:
        _show_message(model, "No se pudo comprobar el emulador", str(exc))


def _save_file_without_emulator(model):
    _persist_file(model, "")


def _persist_file(model, package):
    path = model.get("selected_path", "")
    try:
        entry = {
            "name": model.get("name", Path(path).stem).strip() or Path(path).stem,
            "kind": "file",
            "path": path,
            "platform": model.get("platform", ""),
        }
        if package:
            entry["emulator_package"] = package
        _save_entry(model["settings"], entry)
        model["entries_changed"] = True
        _show_message(model, "Guardado en el carrusel", entry["name"])
    except Exception as exc:
        _show_message(model, "No se pudo guardar", str(exc))


def _choose_app(model, row):
    try:
        _save_entry(model["settings"], {
            "name": row["label"],
            "kind": "app",
            "package_name": row["package_name"],
        })
        model["entries_changed"] = True
        _show_message(model, "Guardado en el carrusel", row["label"])
    except Exception as exc:
        _show_message(model, "No se pudo guardar", str(exc))


def _command(model, command):
    state = model["state"]
    if command == "close":
        model["done"] = True
        return
    if command == "back":
        model["state"] = "files" if state in ("name", "assign") else "menu"
        model["title"] = PLUS_TITLE
        model["index"] = 0
        model["scroll"] = 0
        return
    if command == "ok" and state in ("message", "install_offer"):
        if state == "install_offer":
            model["state"] = "apps"
            model["title"] = "Elegir la app instalada"
            model["query"] = ""
            _set_entries(model, model.get("apps", []))
            return
        _finish_message(model)
        return
    if command == "apps":
        model["state"] = "apps"
        model["title"] = "Apps instaladas"
        model["query"] = ""
        try:
            _set_entries(model, _installed_apps())
            model["apps"] = model["filtered"]
            model["hint"] = "Buscar por nombre o package_name; Enter agrega al carrusel."
        except Exception as exc:
            _show_message(model, "Error al listar aplicaciones", str(exc))
        return
    if command == "files":
        if ANDROID and not _all_files_access():
            try:
                _request_all_files_access()
                _show_message(
                    model, "Permiso de archivos requerido",
                    "Concedé Acceso a todos los archivos en Ajustes y luego reabrí esta tarjeta.",
                )
            except Exception as exc:
                _show_message(model, "No se pudo solicitar el permiso", str(exc))
            return
        model["path"] = _root_directory()
        _browse(model)
        return
    if command == "choose":
        rows = model.get("filtered", [])
        index = model.get("index", 0)
        if index < 0 or index >= len(rows):
            return
        row = rows[index]
        if state == "apps":
            _choose_app(model, row)
        elif state == "assign":
            _persist_file(model, row["package_name"])
        elif state == "files":
            if row[2]:
                model["path"] = row[1]
                _browse(model)
            else:
                _file_select(model, row[1])
        elif state == "name":
            model["state"] = "assign"
            _save_selected_file(model)
        return
    if command == "save" and state == "name":
        _save_selected_file(model)


def _browse(model):
    try:
        path = model["path"]
        rows = []
        if path.parent != path:
            rows.append(("..", path.parent, True))
        rows.extend(_list_directory(path))
        _set_entries(model, rows)
        model["state"] = "files"
        model["title"] = "Explorador local: " + str(path)[-56:]
        model["hint"] = "Carpetas y formatos compatibles · Enter abre/elige · Esc vuelve"
    except OSError as exc:
        _show_message(model, "Error de acceso", str(exc))


def _apply_command(model):
    command = model.pop("command", None)
    if command:
        _command(model, command)


def _modal_events(model, events):
    for event in events:
        if event.type == pygame.QUIT:
            model["done"] = True
            continue
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            pos = getattr(event, "pos", (-1, -1))
            for rect, action in model.get("hit_rows", []):
                if rect.collidepoint(pos):
                    model["index"] = action[1] if action[0] == "entry" else model.get("index", 0)
                    model["command"] = "choose" if action[0] == "entry" else action[1]
                    break
            if model.get("search_rect") and model["search_rect"].collidepoint(pos):
                model["typing"] = "name" if model["state"] == "name" else "query"
                try:
                    pygame.key.start_text_input()
                except pygame.error:
                    pass
        elif event.type == pygame.MOUSEWHEEL and model["state"] in ("apps", "assign", "files"):
            model["index"] = max(0, model["index"] - event.y)
        elif event.type == pygame.KEYDOWN:
            key = event.key
            if key == pygame.K_ESCAPE and model.get("typing"):
                model["typing"] = False
                try:
                    pygame.key.stop_text_input()
                except pygame.error:
                    pass
                continue
            if key in (pygame.K_ESCAPE, pygame.K_BACKSPACE) and not model.get("typing"):
                if model["state"] == "message":
                    _finish_message(model)
                elif model["state"] == "menu":
                    model["done"] = True
                else:
                    _command(model, "back")
            elif key == pygame.K_UP:
                model["index"] = max(0, model.get("index", 0) - 1)
            elif key == pygame.K_DOWN:
                model["index"] = model.get("index", 0) + 1
            elif key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
                if model["state"] == "message":
                    _finish_message(model)
                elif model["state"] == "install_offer":
                    _command(model, "ok")
                elif model["state"] == "menu":
                    choices = ("apps", "files", "close")
                    _command(model, choices[min(model.get("index", 0), 2)])
                elif model["state"] == "name":
                    _command(model, "save")
                elif model["state"] == "assign" and model.get("index", 0) >= len(model.get("filtered", [])):
                    _persist_file(model, "")
                else:
                    _command(model, "choose")
            elif model["state"] == "name" and key == pygame.K_BACKSPACE:
                model["name"] = model.get("name", "")[:-1]
            elif model.get("typing") == "query" and key == pygame.K_BACKSPACE:
                model["query"] = model.get("query", "")[:-1]
                model["filtered"] = _filtered(model)
            elif model.get("typing") == "query" and event.unicode and event.unicode.isprintable():
                if len(model.get("query", "")) < 60:
                    model["query"] = model.get("query", "") + event.unicode
                    model["index"] = 0
                    model["filtered"] = _filtered(model)
            elif model["state"] == "name" and event.unicode and event.unicode.isprintable():
                if len(model.get("name", "")) < 80:
                    model["name"] += event.unicode
        elif event.type == pygame.JOYHATMOTION:
            _x, y = event.value
            if y:
                model["index"] = max(0, model.get("index", 0) + (-1 if y > 0 else 1))
        elif event.type == pygame.JOYBUTTONDOWN:
            if event.button == 1:
                _command(model, "back")
            elif event.button == 0:
                if model["state"] == "message":
                    _finish_message(model)
                elif model["state"] == "menu":
                    _command(model, ("apps", "files", "close")[min(model.get("index", 0), 2)])
                elif model["state"] == "name":
                    _command(model, "save")
                else:
                    _command(model, "choose")


def _run_modal(settings):
    display = getattr(_OVERLAY, "virtual", None) if _OVERLAY is not None else None
    if display is None:
        display = pygame.display.get_surface()
    if display is None:
        raise RuntimeError("No hay una ventana Pygame activa para abrir el explorador.")
    if ANDROID and not _all_files_access():
        try:
            _request_all_files_access()
        except Exception:
            pass
    apps = []
    if ANDROID:
        try:
            apps = _installed_apps()
        except Exception as exc:
            apps = []
            traceback.print_exc()
    model = {
        "state": "menu", "title": PLUS_TITLE,
        "hint": "Elegí apps instaladas o explorá archivos locales.",
        "settings": settings, "apps": apps, "index": 0, "scroll": 0,
        "query": "", "done": False, "entries_changed": False,
    }
    overlay = _OVERLAY
    if overlay is not None:
        try:
            overlay.layers = []
        except Exception:
            pass
    clock = pygame.time.Clock()
    try:
        while not model["done"]:
            events = pygame.event.get()
            _modal_events(model, events)
            _apply_command(model)
            if model["state"] in ("apps", "assign"):
                model["filtered"] = _filtered(model)
            rows = model.get("filtered", [])
            if rows:
                model["index"] = min(model.get("index", 0), len(rows) - 1)
            else:
                model["index"] = 0
            visible = 8
            model["scroll"] = max(0, min(
                model.get("scroll", 0),
                max(0, len(rows) - visible),
            ))
            if model["index"] < model["scroll"]:
                model["scroll"] = model["index"]
            elif model["index"] >= model["scroll"] + visible:
                model["scroll"] = model["index"] - visible + 1
            if model["state"] in ("apps", "assign", "files"):
                model["visible_rows"] = rows
            scale_fn = _G.get("compute_scale")
            try:
                scale = scale_fn(display, settings.get("ui_scale", 1.0)) if scale_fn else 1.0
            except Exception:
                scale = settings.get("ui_scale", 1.0)
            draw = _G.get("draw_emulator_modal", draw_emulator_modal)
            draw(display, None, model, scale)
            pygame.display.flip()
            clock.tick(30)
    finally:
        try:
            pygame.key.stop_text_input()
        except pygame.error:
            pass
        if overlay is not None:
            overlay.layers = []
            overlay.pending = []
    if model.get("entries_changed"):
        return True
    return False


def populate_items(items, settings, menu_item):
    result = [item for item in items
              if getattr(item, "kind", None) not in (PLUS_KIND, ITEM_KIND)]
    for entry in settings.get("torbox_emulators", []):
        if entry.get("kind") == "app":
            item = menu_item(entry["name"], ITEM_KIND, cover_key="emulator_plus")
        else:
            item = menu_item(entry["name"], ITEM_KIND, Path(entry["path"]),
                             "emulator_plus")
        item._torbox_entry = dict(entry)
        result.append(item)
    result.append(menu_item(PLUS_TITLE, PLUS_KIND, cover_key="emulator_plus"))
    return result


def _draw_plus_icon(size):
    icon = pygame.Surface((size, size), pygame.SRCALPHA)
    color = _G.get("ICON_COLOR", (245, 245, 245))
    width = max(3, size // 9)
    pygame.draw.line(icon, color, (size // 2, size // 5),
                     (size // 2, size * 4 // 5), width)
    pygame.draw.line(icon, color, (size // 5, size // 2),
                     (size * 4 // 5, size // 2), width)
    return icon


def _wrap_start_launch(original, settings):
    def wrapped(item, label=None):
        if getattr(item, "kind", None) == PLUS_KIND:
            _run_modal(settings)
            if _MAIN_ITEMS is not None:
                _MAIN_ITEMS[:] = populate_items(
                    _MAIN_ITEMS, settings, _G["MenuItem"],
                )
            return
        return original(item, label)
    return wrapped


def _wrap_load_settings(original):
    def wrapped():
        settings = original()
        settings["torbox_emulators"] = _read_custom_entries()
        return settings
    return wrapped


def _wrap_preflight(original):
    def wrapped(item):
        if getattr(item, "kind", None) == ITEM_KIND:
            entry = getattr(item, "_torbox_entry", {})
            if entry.get("kind") == "file":
                path = Path(entry.get("path", ""))
                if not path.is_file():
                    return ("Archivo no disponible", [str(path)])
                if path.suffix.casefold() in (".pkg", ".fpkg"):
                    platform = entry.get("platform") or _detect_pkg_platform(path)
                    if platform == "PS4":
                        return ("PKG de PS4 detectado", [
                            "No hay un emulador PS4 compatible conocido para Android.",
                            "El archivo permanecerá en el carrusel, pero no se puede abrir.",
                        ])
                    if platform in ("PS Vita", "PS3") and not entry.get("emulator_package"):
                        return ("Falta vincular un emulador", [
                            "Instalá Vita3K (org.vita3k.emulator) para PS Vita o aps3e para PS3.",
                            "Volvé a agregar el archivo y elegí una app compatible.",
                        ])
            return None
        return original(item)
    return wrapped


def _wrap_factory(original):
    def wrapped(item):
        if getattr(item, "kind", None) != ITEM_KIND:
            return original(item)
        entry = getattr(item, "_torbox_entry", {})

        def launch():
            if entry.get("kind") == "app":
                return _launch_package(entry["package_name"])
            path = Path(entry["path"])
            if path.suffix.casefold() == ".apk":
                import download_manager
                ok, message = download_manager.install_apk(str(path))
                if not ok:
                    raise RuntimeError(message)
                return message
            platform = entry.get("platform") or (
                _detect_pkg_platform(path) if path.suffix.casefold() in (".pkg", ".fpkg")
                else ""
            )
            package = entry.get("emulator_package")
            if not package:
                package = _suggest_emulator(str(path), platform, _installed_apps())
            if not package:
                raise RuntimeError(
                    "No se encontró un emulador compatible instalado para este formato."
                )
            return _launch_package(package, path)
        return launch, "android"
    return wrapped


def install(module_globals):
    global _G, _OVERLAY
    if module_globals.get("_torbox_emulators_v17_installed"):
        return
    _G = module_globals
    _G["_torbox_emulators_v17_installed"] = True
    _G["load_settings"] = _wrap_load_settings(_G["load_settings"])
    _G["preflight"] = _wrap_preflight(_G["preflight"])
    _G["make_launch_factory"] = _wrap_factory(_G["make_launch_factory"])
    _G["ICON_DRAWERS"]["emulator_plus"] = _draw_plus_icon
    original_card = _G["draw_cover_card"]

    def draw_cover_card(surface, rect, title, image, *args, **kwargs):
        if title == PLUS_TITLE:
            kwargs.setdefault("tag", "APPS / JUEGOS")
            kwargs["icon_key"] = "emulator_plus"
        return original_card(surface, rect, title, image, *args, **kwargs)
    _G["draw_cover_card"] = draw_cover_card

    overlay = module_globals.get("_touch_overlay")
    if overlay is None:
        overlay = sys.modules.get("touch_overlay")
    if overlay is not None:
        _OVERLAY = getattr(overlay, "_INSTALLED", None)
        if _OVERLAY is not None:
            overlay.CAPAS.add("draw_emulator_modal")
            overlay.CON_VOLVER.add("draw_emulator_modal")
            _OVERLAY.tap_emulator_modal = types.MethodType(_modal_tap, _OVERLAY)
            _G["draw_emulator_modal"] = _OVERLAY.wrap(
                "draw_emulator_modal", draw_emulator_modal,
            )


def install_for_main(settings, items):
    global _MAIN_ITEMS
    _MAIN_ITEMS = items
    return items


def wrap_start_launch(start_launch, settings):
    return _wrap_start_launch(start_launch, settings)
