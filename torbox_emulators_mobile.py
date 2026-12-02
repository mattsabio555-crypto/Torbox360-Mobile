# -*- coding: utf-8 -*-
"""torbox_emulators_mobile.py v1.7 - Tarjeta "+" (Agregar Emulador, App o Juego).

Modulo externo para Torbox360 Mobile. No toca main.py. Se engancha a
torbox360_mobile.py en tiempo de ejecucion (igual que tutor_store.py) y lo hace
parchear_v17.py con unos pocos reemplazos verificados.

* Tarjeta "+" en el carrusel (draw_cover_card, 4 temas, escala UI 80 %-200 %).
* Al abrirla: pantalla propia (bucle modal, como TutorStore) con 2 modos:
    1) Apps / emuladores ya instalados (pyjnius, PackageManager) + buscador.
    2) Archivo local en /storage/emulated/0/ (incluye Download/) con explorador tactil.
* Deteccion por extension + bytes de cabecera (APK, PKG/fPKG, ISO, CHD, RVZ, NSP...).
* APK -> instalador nativo (reusa download_manager.install_apk: Uri.fromFile +
  StrictMode aislado, opcion A). PKG/ROM -> emulador Android vinculado por Intent.
* Todo se guarda en torbox_settings.json: "custom_items" y "custom_emulators".

Mando: cruceta / stick = mover, A = elegir, B = volver, X = borrar, Y = teclado,
L1/R1 = pagina, START = listo. Tacto: tocar = elegir, arrastrar = desplazar.
"""
from __future__ import annotations

import functools
import json
import os
import struct
import sys
import threading
import time
import traceback
import uuid
import zipfile
from pathlib import Path

import pygame

VERSION = "1.7"

ANDROID = (
    hasattr(sys, "getandroidapilevel")
    or "ANDROID_ARGUMENT" in os.environ
    or "ANDROID_ROOT" in os.environ
)
SIMULAR = os.environ.get("TORBOX_MOVIL") == "1"

KIND_ADD = "tbx_add"
KIND_APP = "tbx_app"
KIND_FILE = "tbx_file"
PLUS_KEY = "tbx_add"
CARD_TITLE = "Agregar"
CARD_TAG = "Emulador, App o Juego"
SITE_DEFAULT = "TUTORJECTS.net"

ROOT_DIR = "/storage/emulated/0"
if not os.path.isdir(ROOT_DIR):                      # PC de pruebas
    ROOT_DIR = str(Path.home())
DOWNLOAD_DIR = os.path.join(ROOT_DIR, "Download")

APK_EXTS = {".apk"}
BUNDLE_EXTS = {".xapk", ".apks"}
ARCHIVE_EXTS = {".zip", ".7z", ".rar"}
ROM_EXTS = {
    ".iso", ".cso", ".zso", ".chd", ".rvz", ".wia", ".wbfs", ".gcm", ".gcz", ".ciso",
    ".nsp", ".xci", ".nsz", ".xcz", ".3ds", ".cci", ".cia", ".cxi", ".3dsx",
    ".bin", ".cue", ".img", ".mdf", ".nds", ".pkg", ".fpkg", ".wua", ".wux", ".wud",
}
ALL_EXTS = APK_EXTS | BUNDLE_EXTS | ARCHIVE_EXTS | ROM_EXTS

# -----------------------------------------------------------------------------
# EMULADORES ANDROID
#   mode "view"  : ACTION_VIEW + archivo, limitado a ese paquete (mejor esfuerzo)
#   mode "extra" : Intent explicito a una Activity con el ruta como extra
#   mode "open"  : solo abre la app (Vita3K, aps3e, Winlator: el juego se elige dentro)
# Si el Intent directo falla, siempre se cae a "abrir la app" y se avisa la ruta.
# Los nombres de paquete son editables aqui.
# -----------------------------------------------------------------------------
EMULATORS = {
    "dolphin": {"name": "Dolphin", "mode": "view",
                "packages": ("org.dolphinemu.dolphinemu", "org.dolphinemu.mmjr")},
    "nethersx2": {"name": "NetherSX2", "mode": "extra",
                  "packages": ("xyz.aethersx2.android",),
                  "activity": "xyz.aethersx2.android.EmulationActivity", "extra": "bootPath"},
    "duckstation": {"name": "DuckStation", "mode": "view",
                    "packages": ("com.github.stenzek.duckstation",)},
    "ppsspp": {"name": "PPSSPP", "mode": "view",
               "packages": ("org.ppsspp.ppssppgold", "org.ppsspp.ppsspp"),
               "activity": "org.ppsspp.ppsspp.PpssppActivity"},
    "azahar": {"name": "Azahar", "mode": "view", "packages": ("org.azahar_emu.azahar",)},
    "citra": {"name": "Citra / Lime3DS", "mode": "view",
              "packages": ("org.citra.citra_emu", "org.citra.citra_emu.canary",
                           "io.github.lime3ds.android", "org.citra.emu")},
    "sudachi": {"name": "Sudachi", "mode": "view", "packages": ("org.sudachi.sudachi_emu",)},
    "yuzu": {"name": "Yuzu / Eden", "mode": "view",
             "packages": ("org.yuzu.yuzu_emu", "dev.eden.eden_emulator", "dev.suyu.suyu_emu")},
    "melonds": {"name": "melonDS", "mode": "view", "packages": ("me.magnum.melonds",)},
    "flycast": {"name": "Flycast", "mode": "view", "packages": ("com.flycast.emulator",)},
    "winlator": {"name": "Winlator", "mode": "open", "packages": ("com.winlator", "com.winlator.cmod"),
                 "note": "Winlator no recibe archivos por Intent: abrilo y elegi el juego adentro."},
    "vita3k": {"name": "Vita3K", "mode": "open", "packages": ("org.vita3k.emulator",),
               "note": "Instala el .pkg desde el menu de Vita3K (Archivo > Instalar .pkg)."},
    "aps3e": {"name": "aps3e", "mode": "open", "packages": ("aenu.aps3e",),
              "note": "Instala el .pkg desde el menu de aps3e."},
}

# consola -> (nombre, sigla corta para la tarjeta, emuladores candidatos en orden)
CONSOLES = {
    "ps2": ("PlayStation 2", "PS2", ["nethersx2"]),
    "ps1": ("PlayStation 1", "PS1", ["duckstation"]),
    "psp": ("PSP", "PSP", ["ppsspp"]),
    "gc": ("GameCube", "GC", ["dolphin"]),
    "wii": ("Wii", "WII", ["dolphin"]),
    "gcwii": ("GameCube / Wii", "GC/WII", ["dolphin"]),
    "3ds": ("Nintendo 3DS", "3DS", ["azahar", "citra"]),
    "switch": ("Nintendo Switch", "NSW", ["sudachi", "yuzu"]),
    "nds": ("Nintendo DS", "NDS", ["melonds"]),
    "vita": ("PS Vita (PKG)", "VITA", ["vita3k"]),
    "ps3": ("PlayStation 3 (PKG)", "PS3", ["aps3e"]),
    "ps4": ("PlayStation 4 (PKG / fPKG)", "PS4", []),
    "pkg": ("PKG sin identificar", "PKG", ["vita3k", "aps3e"]),
    "chd": ("CHD (PS1 / PS2 / Dreamcast...)", "CHD", ["nethersx2", "duckstation", "flycast"]),
    "disc": ("Imagen de disco", "DISCO", ["nethersx2", "duckstation", "ppsspp", "dolphin", "flycast"]),
    "wiiu": ("Wii U", "WIIU", []),
    "unknown": ("Archivo sin identificar", "ARCH", []),
}

_ART_CACHE = {}
_ICON_CACHE = {}
_S = {
    "g": None, "settings": None, "save": None, "items": None,
    "skip_fade": False, "installed": False,
}


# =============================================================================
# DETECCION POR EXTENSION + CABECERA MAGICA
# =============================================================================
def _read_at(path, offset, count):
    try:
        with open(path, "rb") as fh:
            fh.seek(offset)
            return fh.read(count)
    except OSError:
        return b""


def _u32be(data):
    return struct.unpack(">I", data[:4])[0] if len(data) >= 4 else -1


def _u32le(data):
    return struct.unpack("<I", data[:4])[0] if len(data) >= 4 else -1


def fmt_size(num):
    size = float(num)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return "%d B" % size if unit == "B" else "%.1f %s" % (size, unit)
        size /= 1024.0
    return "?"


def _zip_has_manifest(path):
    try:
        with zipfile.ZipFile(path) as zf:
            return "AndroidManifest.xml" in zf.namelist()
    except Exception:
        return False


def detect(path):
    """Devuelve {type, console, label, details, ...}. type: apk | rom | archive | bundle | unknown."""
    p = Path(path)
    ext = p.suffix.lower()
    info = {"path": str(p), "name": p.name, "ext": ext, "size": 0, "type": "unknown",
            "console": "unknown", "label": "Archivo sin identificar", "details": [], "apk": None}
    try:
        info["size"] = p.stat().st_size
    except OSError:
        info["details"].append("No se pudo leer el archivo (permiso de almacenamiento).")
        return info
    head = _read_at(p, 0, 16)

    # --- APK / ZIP / paquetes divididos -------------------------------------
    if head[:4] == b"PK\x03\x04" or ext in APK_EXTS | BUNDLE_EXTS | {".zip"}:
        if ext in APK_EXTS or (head[:4] == b"PK\x03\x04" and ext not in BUNDLE_EXTS
                               and _zip_has_manifest(p)):
            info.update(type="apk", console=None, label="Aplicacion Android (APK)")
            info["apk"] = apk_info(str(p))
            return info
        if ext in BUNDLE_EXTS:
            info.update(type="bundle", console=None, label="Paquete dividido (XAPK / APKS)")
            info["details"].append("Android no instala este formato directo. Extraelo y usa el .apk.")
            return info
        if ext == ".zip" or head[:4] == b"PK\x03\x04":
            info.update(type="archive", console=None, label="Archivo ZIP")
            info["details"].append("Se puede extraer en Download/Torbox360/Juegos.")
            return info
    if ext in (".7z", ".rar"):
        info.update(type="archive", console=None, label="Archivo " + ext[1:].upper())
        info["details"].append("Este formato no se puede extraer aca. Descomprimilo con otra app.")
        return info

    # --- PKG de Sony ---------------------------------------------------------
    if head[:4] == b"\x7fPKG":
        pkg_type = struct.unpack(">H", head[6:8])[0] if len(head) >= 8 else 0
        cid = _read_at(p, 0x30, 0x24).split(b"\0")[0].decode("ascii", "ignore")
        tid = cid[7:16]
        if pkg_type == 1:
            console, label = "ps3", "PKG de PlayStation 3"
        elif tid.startswith("PCS") or not cid:
            console, label = "vita", "PKG de PS Vita"
        else:
            console, label = "psp", "PKG de PSP / Minis"
        info.update(type="rom", console=console, label=label)
        if cid:
            info["details"].append("Content ID: " + cid)
        if console == "psp":
            info["details"].append("PPSSPP no instala .pkg: usa la ISO o CSO del juego.")
        return info
    if head[:4] == b"\x7fCNT":
        info.update(type="rom", console="ps4", label="PKG de PlayStation 4 (PKG / fPKG)")
        info["details"].append("No hay un emulador de PS4 estable en Android. Podes vincular uno manualmente.")
        return info
    if ext in (".pkg", ".fpkg"):
        info.update(type="rom", console="pkg", label="PKG sin cabecera reconocida")
        info["details"].append("La cabecera no es de PS3 / Vita / PS4. Elegi el emulador a mano.")
        return info

    # --- Nintendo ------------------------------------------------------------
    gcwii = _read_at(p, 0x18, 8)
    if _u32be(gcwii[:4]) == 0x5D1C9EA3:
        info.update(type="rom", console="wii", label="Disco de Wii")
        info["details"].append("ID: " + head[:6].decode("ascii", "ignore"))
        return info
    if _u32be(gcwii[4:8]) == 0xC2339F3D:
        info.update(type="rom", console="gc", label="Disco de GameCube")
        info["details"].append("ID: " + head[:6].decode("ascii", "ignore"))
        return info
    if head[:4] == b"RVZ\x01" or head[:4] == b"WIA\x01":
        info.update(type="rom", console="gcwii", label="Imagen comprimida " + ext[1:].upper())
        return info
    if head[:4] == b"WBFS":
        info.update(type="rom", console="wii", label="Imagen WBFS de Wii")
        return info
    if head[:4] == b"PFS0":
        info.update(type="rom", console="switch", label="NSP de Nintendo Switch")
        return info
    if _read_at(p, 0x100, 4) == b"HEAD":
        info.update(type="rom", console="switch", label="XCI de Nintendo Switch")
        return info
    sig = _read_at(p, 0x100, 4)
    if sig in (b"NCSD", b"NCCH") or head[:4] == b"3DSX" or (ext == ".cia" and _u32le(head) == 0x2020):
        info.update(type="rom", console="3ds", label="Juego de Nintendo 3DS")
        return info

    # --- Comprimidos de disco -------------------------------------------------
    if head[:4] == b"ZISO":
        info.update(type="rom", console="psp", label="ZSO de PSP")
        return info
    if head[:4] == b"CISO":
        if _u32le(head[4:8]) == 0x18 or ext == ".cso":
            info.update(type="rom", console="psp", label="CSO de PSP")
        else:
            info.update(type="rom", console="gcwii", label="CISO de GameCube / Wii")
        return info
    if head[:8] == b"MComprHD":
        info.update(type="rom", console="chd", label="Imagen CHD")
        info["details"].append("El CHD no dice la consola: elegi el emulador (PS2 / PS1 / Dreamcast).")
        return info

    # --- ISO 9660 ------------------------------------------------------------
    pvd = _read_at(p, 0x8000, 0x30)
    if len(pvd) >= 6 and pvd[1:6] == b"CD001":
        sysid = pvd[8:40].decode("latin-1", "ignore").upper()
        if "PSP GAME" in sysid:
            info.update(type="rom", console="psp", label="ISO de PSP (UMD)")
        elif "PLAYSTATION" in sysid:
            blob = _read_at(p, 0, 4 * 1024 * 1024)
            if b"BOOT2" in blob:
                console = "ps2"
            elif b"BOOT =" in blob or b"BOOT=" in blob:
                console = "ps1"
            else:
                console = "ps2" if info["size"] >= 900 * 1024 * 1024 else "ps1"
            info.update(type="rom", console=console,
                        label="ISO de " + CONSOLES[console][0])
        else:
            info.update(type="rom", console="disc", label="ISO (consola sin identificar)")
            info["details"].append("Elegi el emulador que corresponde.")
        return info

    # --- solo extension --------------------------------------------------------
    by_ext = {".gcm": "gc", ".gcz": "gcwii", ".nds": "nds", ".nsz": "switch", ".xcz": "switch",
              ".nsp": "switch", ".xci": "switch", ".3ds": "3ds", ".cci": "3ds", ".cxi": "3ds",
              ".cia": "3ds", ".3dsx": "3ds", ".rvz": "gcwii", ".wbfs": "wii", ".wia": "gcwii",
              ".cso": "psp", ".zso": "psp", ".chd": "chd", ".wua": "wiiu", ".wux": "wiiu",
              ".wud": "wiiu", ".iso": "disc", ".bin": "disc", ".cue": "disc", ".img": "disc",
              ".mdf": "disc"}
    if ext in by_ext:
        console = by_ext[ext]
        info.update(type="rom", console=console,
                    label="%s (por extension)" % CONSOLES[console][0])
        info["details"].append("La cabecera no coincide con ningun formato conocido.")
        if console == "wiiu":
            info["details"].append("No hay emulador de Wii U para Android.")
        return info
    info["details"].append("Formato no reconocido. Podes agregarlo igual y vincular un emulador.")
    return info


# =============================================================================
# ANDROID (pyjnius)
# =============================================================================
_FAKE_APPS = [
    ("Dolphin Emulator", "org.dolphinemu.dolphinemu"), ("NetherSX2", "xyz.aethersx2.android"),
    ("PPSSPP Gold", "org.ppsspp.ppssppgold"), ("Vita3K", "org.vita3k.emulator"),
    ("Winlator", "com.winlator"), ("Chrome", "com.android.chrome"),
]


def _activity():
    from jnius import autoclass
    for name in ("org.kivy.android.PythonActivity", "org.renpy.android.PythonActivity"):
        try:
            act = autoclass(name).mActivity
            if act is not None:
                return act
        except Exception:
            continue
    raise RuntimeError("PythonActivity no disponible")


def has_all_files_access():
    if not ANDROID:
        return True
    try:
        import download_manager as dm
        return dm.has_all_files_access()
    except Exception:
        return True


def request_all_files_access():
    try:
        import download_manager as dm
        return dm.request_all_files_access()
    except Exception:
        return False


def list_installed_apps():
    """[{name, package, system, launchable}] ordenado por nombre."""
    if not ANDROID:                                   # PC de pruebas: lista de ejemplo
        return [{"name": n, "package": p, "system": False, "launchable": True}
                for n, p in _FAKE_APPS]
    from jnius import autoclass
    act = _activity()
    pm = act.getPackageManager()
    app_info = autoclass("android.content.pm.ApplicationInfo")
    lst = pm.getInstalledApplications(0)
    own = act.getPackageName()
    out = []
    for i in range(lst.size()):
        try:
            ai = lst.get(i)
            pkg = ai.packageName
            if pkg == own:
                continue
            launchable = pm.getLaunchIntentForPackage(pkg) is not None
            flags = ai.flags
            system = bool(flags & app_info.FLAG_SYSTEM) and not bool(flags & app_info.FLAG_UPDATED_SYSTEM_APP)
            try:
                name = pm.getApplicationLabel(ai).toString()
            except Exception:
                name = pkg
            out.append({"name": name, "package": pkg, "system": system, "launchable": launchable})
        except Exception:
            continue
    out.sort(key=lambda a: a["name"].casefold())
    return out


def app_installed(package):
    if not package:
        return False
    if not ANDROID:
        return package in {p for _n, p in _FAKE_APPS}
    try:
        return _activity().getPackageManager().getLaunchIntentForPackage(package) is not None
    except Exception:
        return False


def first_installed(emulator_keys):
    """(clave, paquete) del primer emulador instalado, o (None, None)."""
    for key in emulator_keys:
        for pkg in EMULATORS.get(key, {}).get("packages", ()):
            if app_installed(pkg):
                return key, pkg
    return None, None


def emulator_key_for_package(package):
    for key, emu in EMULATORS.items():
        if package in emu["packages"]:
            return key
    return "generic"


def launch_package(package):
    if not ANDROID:
        raise RuntimeError("Solo disponible en Android")
    from jnius import autoclass
    Intent = autoclass("android.content.Intent")
    act = _activity()
    intent = act.getPackageManager().getLaunchIntentForPackage(package)
    if intent is None:
        raise RuntimeError("La aplicacion no esta instalada: " + package)
    intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
    act.startActivity(intent)
    return package


def _file_uri(path):
    """Opcion A: Uri.fromFile + StrictMode relajado, aislado en esta funcion."""
    from jnius import autoclass
    Uri = autoclass("android.net.Uri")
    File = autoclass("java.io.File")
    try:
        import download_manager as dm
        dm._relax_strict_mode()
    except Exception:
        try:
            StrictMode = autoclass("android.os.StrictMode")
            Builder = autoclass("android.os.StrictMode$VmPolicy$Builder")
            StrictMode.setVmPolicy(Builder().build())
        except Exception:
            traceback.print_exc()
    return Uri.fromFile(File(path))


def launch_rom(emulator_key, package, path):
    """Lanza la ROM. Devuelve 'direct' | 'open'. Lanza RuntimeError si hubo que
    caer a 'abrir la app' (el aviso lleva la ruta)."""
    if not ANDROID:
        raise RuntimeError("Solo disponible en Android")
    emu = EMULATORS.get(emulator_key, {"name": package, "mode": "view"})
    mode = emu.get("mode", "view")
    if mode == "open":
        launch_package(package)
        raise RuntimeError("%s abierto. %s\n%s" % (emu["name"], emu.get("note", ""), path))
    from jnius import autoclass
    Intent = autoclass("android.content.Intent")
    act = _activity()
    try:
        if mode == "extra":
            intent = Intent()
            intent.setClassName(package, emu["activity"])
            intent.putExtra(emu["extra"], path)
        else:
            intent = Intent(Intent.ACTION_VIEW)
            intent.setDataAndType(_file_uri(path), "*/*")
            if emu.get("activity"):
                intent.setClassName(package, emu["activity"])
            else:
                intent.setPackage(package)
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_GRANT_READ_URI_PERMISSION)
        act.startActivity(intent)
        return "direct"
    except Exception:
        traceback.print_exc()
        launch_package(package)
        raise RuntimeError("%s se abrio pero no pudo cargar el archivo directo. "
                           "Elegilo dentro del emulador:\n%s" % (emu["name"], path))


def install_apk(path):
    """Instalador nativo (reusa download_manager.install_apk). Devuelve (ok, mensaje)."""
    if not ANDROID:
        return False, "Instalar APK solo funciona en Android"
    try:
        import download_manager as dm
        return dm.install_apk(path)
    except ImportError:
        pass
    try:
        from jnius import autoclass
        Intent = autoclass("android.content.Intent")
        intent = Intent(Intent.ACTION_VIEW)
        intent.setDataAndType(_file_uri(path), "application/vnd.android.package-archive")
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_GRANT_READ_URI_PERMISSION)
        _activity().startActivity(intent)
        return True, "Abriendo instalador..."
    except Exception as exc:
        traceback.print_exc()
        return False, "No se pudo abrir el instalador: " + str(exc)[:60]


def apk_info(path):
    """{package, label, version} leyendo el APK con PackageManager (o None)."""
    if not ANDROID:
        return None
    try:
        pm = _activity().getPackageManager()
        pi = pm.getPackageArchiveInfo(path, 0)
        if pi is None:
            return None
        ai = pi.applicationInfo
        ai.sourceDir = path
        ai.publicSourceDir = path
        try:
            label = ai.loadLabel(pm).toString()
        except Exception:
            label = pi.packageName
        return {"package": pi.packageName, "label": label, "version": str(pi.versionName or "")}
    except Exception:
        traceback.print_exc()
        return None


def _icons_dir():
    g = _S["g"] or {}
    base = g.get("DATA_DIR")
    folder = Path(base) / "custom_icons" if base else Path(ROOT_DIR) / ".torbox_icons"
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return folder


def export_app_icon(package, size=192):
    """Guarda el icono de la app como PNG (en un hilo; nunca lanza)."""
    if not ANDROID:
        return
    try:
        target = _icons_dir() / (package + ".png")
        if target.is_file():
            return
        from jnius import autoclass
        Bitmap = autoclass("android.graphics.Bitmap")
        Config = autoclass("android.graphics.Bitmap$Config")
        Canvas = autoclass("android.graphics.Canvas")
        Compress = autoclass("android.graphics.Bitmap$CompressFormat")
        Stream = autoclass("java.io.ByteArrayOutputStream")
        drawable = _activity().getPackageManager().getApplicationIcon(package)
        bitmap = Bitmap.createBitmap(size, size, Config.ARGB_8888)
        drawable.setBounds(0, 0, size, size)
        drawable.draw(Canvas(bitmap))
        stream = Stream()
        bitmap.compress(Compress.PNG, 100, stream)
        data = bytes((b & 0xFF) for b in stream.toByteArray())
        target.write_bytes(data)
    except Exception:
        traceback.print_exc()


# =============================================================================
# AJUSTES (torbox_settings.json -> custom_items / custom_emulators)
# =============================================================================
def bind_settings(settings, save_fn=None):
    """Lo llama main() justo despues de load_settings(): se comparte el mismo dict."""
    _S["settings"] = settings
    _S["save"] = save_fn
    settings.setdefault("custom_items", [])
    settings.setdefault("custom_emulators", {})


def _settings():
    data = _S["settings"]
    if data is None:
        data = {}
        try:
            path = (_S["g"] or {}).get("SETTINGS_FILE")
            if path:
                data = json.loads(Path(path).read_text(encoding="utf-8"))
        except Exception:
            data = {}
        if not isinstance(data, dict):
            data = {}
        _S["settings"] = data
    if not isinstance(data.get("custom_items"), list):
        data["custom_items"] = []
    if not isinstance(data.get("custom_emulators"), dict):
        data["custom_emulators"] = {}
    return data


def _persist():
    data = _settings()
    save = _S["save"]
    if save is not None:
        try:
            if save(data) is not False:
                return True
        except Exception:
            traceback.print_exc()
    path = (_S["g"] or {}).get("SETTINGS_FILE")
    if not path:
        return False
    try:
        path = Path(path)
        try:
            disk = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(disk, dict):
                disk = {}
        except Exception:
            disk = {}
        disk["custom_items"] = data["custom_items"]
        disk["custom_emulators"] = data["custom_emulators"]
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(disk, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)
        return True
    except Exception:
        traceback.print_exc()
        return False


def _valid_entry(entry):
    return (isinstance(entry, dict) and isinstance(entry.get("id"), str)
            and isinstance(entry.get("name"), str) and entry.get("kind") in ("app", "file"))


def entries():
    return [e for e in _settings()["custom_items"] if _valid_entry(e)]


def entry_for_key(cover_key):
    if not cover_key or not str(cover_key).startswith("tbx_"):
        return None
    ident = str(cover_key)[4:]
    for entry in entries():
        if entry["id"] == ident:
            return entry
    return None


def _menu_item(entry):
    cls = _S["g"]["MenuItem"]
    target = Path(entry["path"]) if entry.get("path") else None
    return cls(title=entry["name"], kind=KIND_APP if entry["kind"] == "app" else KIND_FILE,
               target=target, cover_key="tbx_" + entry["id"])


def _insert_position(items):
    """Despues de la tarjeta '+' y de las personalizadas que ya haya."""
    idx = next((i for i, it in enumerate(items) if getattr(it, "kind", None) == KIND_ADD), None)
    if idx is None:
        return len(items)
    pos = idx + 1
    while pos < len(items) and getattr(items[pos], "kind", None) in (KIND_APP, KIND_FILE):
        pos += 1
    return pos


def extend_items(items):
    """Lo llama el constructor de tarjetas de torbox360_mobile (parche v1.7)."""
    try:
        new = [_menu_item(e) for e in entries()]
        if new:
            pos = _insert_position(items)
            items[pos:pos] = new
    except Exception:
        traceback.print_exc()
    return items


def add_entry(entry):
    entry = dict(entry)
    entry["id"] = uuid.uuid4().hex[:8]
    _settings()["custom_items"].append(entry)
    _persist()
    items = _S.get("items")
    if items is not None:
        try:
            items.insert(_insert_position(items), _menu_item(entry))
        except Exception:
            traceback.print_exc()
    if entry["kind"] == "app" and entry.get("package"):
        threading.Thread(target=export_app_icon, args=(entry["package"],), daemon=True).start()
    return entry


def remove_entry(ident):
    data = _settings()
    data["custom_items"] = [e for e in data["custom_items"] if not (isinstance(e, dict) and e.get("id") == ident)]
    _persist()
    items = _S.get("items")
    if items is not None:
        try:
            items[:] = [it for it in items if getattr(it, "cover_key", None) != "tbx_" + ident]
        except Exception:
            traceback.print_exc()


def rename_entry(ident, name):
    for entry in _settings()["custom_items"]:
        if isinstance(entry, dict) and entry.get("id") == ident:
            entry["name"] = name
    _persist()
    items = _S.get("items")
    if items is not None:
        for it in items:
            if getattr(it, "cover_key", None) == "tbx_" + ident:
                try:
                    it.title = name
                except Exception:
                    pass


# =============================================================================
# ARTE DE LAS TARJETAS (se pasa como "image" a draw_cover_card)
# =============================================================================
def _col(value):
    return tuple(value)[:3]


def _app_icon(package):
    if package in _ICON_CACHE:
        return _ICON_CACHE[package]
    surf = None
    try:
        path = _icons_dir() / (package + ".png")
        if path.is_file():
            surf = pygame.image.load(str(path)).convert_alpha()
    except Exception:
        surf = None
    if surf is not None or len(_ICON_CACHE) > 80:
        _ICON_CACHE[package] = surf
    return surf


def card_art(size, key):
    g = _S["g"]
    w, h = max(1, int(size[0])), max(1, int(size[1]))
    theme = (_col(g["COVER_START"]), _col(g["COVER_END"]), _col(g["GREEN"]), _col(g["WHITE"]))
    entry = None if key == PLUS_KEY else entry_for_key(key)
    icon = _app_icon(entry["package"]) if entry and entry["kind"] == "app" and entry.get("package") else None
    cache_key = (w, h, key, theme, icon is not None, entry["name"] if entry else "")
    cached = _ART_CACHE.get(cache_key)
    if cached is not None:
        return cached
    surf = pygame.Surface((w, h))
    top, bottom = theme[0], theme[1]
    for y in range(h):
        t = y / max(1, h - 1)
        pygame.draw.line(surf, tuple(int(top[i] * (1 - t) + bottom[i] * t) for i in range(3)), (0, y), (w, y))
    base = min(w, h)
    cx, cy = w // 2, h // 2
    if key == PLUS_KEY:
        arm, thick = int(base * 0.27), max(8, int(base * 0.095))
        pygame.draw.rect(surf, theme[3], (cx - arm, cy - thick // 2, arm * 2, thick), border_radius=thick // 2)
        pygame.draw.rect(surf, theme[3], (cx - thick // 2, cy - arm, thick, arm * 2), border_radius=thick // 2)
    elif icon is not None:
        side = int(base * 0.56)
        surf.blit(pygame.transform.smoothscale(icon, (side, side)), (cx - side // 2, cy - side // 2))
    else:
        label = "APP"
        sub = ""
        if entry and entry["kind"] == "file":
            cons = CONSOLES.get(entry.get("console") or "unknown", CONSOLES["unknown"])
            label = cons[1]
            sub = EMULATORS.get(entry.get("emulator"), {}).get("name", "")
        font = _font(max(14, int(base * (0.20 if len(label) <= 4 else 0.15))), True)
        text = font.render(label, True, theme[3])
        surf.blit(text, text.get_rect(center=(cx, cy - (int(base * 0.05) if sub else 0))))
        if sub:
            small = _font(max(10, int(base * 0.09)), False)
            tx = small.render(sub, True, theme[2])
            surf.blit(tx, tx.get_rect(center=(cx, cy + int(base * 0.16))))
    try:
        surf = surf.convert()
    except Exception:
        pass
    if len(_ART_CACHE) > 60:
        _ART_CACHE.pop(next(iter(_ART_CACHE)))
    _ART_CACHE[cache_key] = surf
    return surf


def _font(size, bold=False):
    g = _S["g"] or {}
    getter = g.get("get_font")
    if getter is not None:
        try:
            return getter(size, bold)
        except Exception:
            pass
    return pygame.font.SysFont("Segoe UI", int(size), bold=bold)


# =============================================================================
# INTERFAZ MODAL (bucle propio, igual que TutorStore: no toca el bucle de main())
# =============================================================================
KB_ROWS = ["1234567890", "qwertyuiop", "asdfghjkl-", "zxcvbnm._"]
KB_SPECIAL = ["Mayus", "Espacio", "Borrar", "Listo"]
KB_WEIGHTS = [1.3, 4.0, 1.6, 1.6]
_COLOR_DEFAULTS = {
    "WHITE": (240, 240, 240), "MUTED": (150, 160, 170), "SURFACE": (28, 34, 40),
    "SURFACE_ALT": (44, 52, 60), "GREEN": (16, 124, 16), "ON_ACCENT": (255, 255, 255),
    "FOCUS": (120, 220, 120), "AMBER": (255, 180, 0), "BLACK": (0, 0, 0),
}


def _info(text):
    return {"style": "info", "label": text, "act": None}


class Page:
    def __init__(self, title, build=None, target=None, tick=None):
        self.title = title
        self.build = build        # build(ui) -> (subtitulo, filas)
        self.target = target      # {"get","set","max","done"}: campo de texto activo
        self.tick = tick
        self.sel = -1
        self.scroll = 0.0


class Modal:
    def __init__(self, g, overlay):
        self.g = g
        self.ov = overlay
        self.running = True
        self.stack = []
        self.rows = []
        self.sub = ""
        self.toast = None
        self.msg = None
        self.kb_open = False
        self.kb_pos = [0, 0]
        self.shift = False
        self.touch = None
        self.axis = [0.0, 0.0]
        self.axis_next = 0.0
        self.last_hat = (0, 0)
        self.s = 1.0
        self.size = (0, 0)
        self.fonts = {}
        self.panel = pygame.Rect(0, 0, 10, 10)
        self.row_rects = []
        self.kb_keys = []
        self.back_rect = None
        self.kbbtn_rect = None
        self.rh = 40
        self.pad = 8
        self.gap = 6
        self.max_scroll = 0.0

    # ------------------------------------------------------------------ utilidades
    def c(self, name):
        value = self.g.get(name)
        return tuple(value)[:3] if value is not None else _COLOR_DEFAULTS[name]

    def text(self, font, text, color):
        cached = self.g.get("cached_text")
        if cached is not None:
            try:
                return cached(font, text, color)
            except Exception:
                pass
        return font.render(str(text), True, color)

    def rounded(self, surface, color, rect, radius, width=0):
        pygame.draw.rect(surface, color, rect, width=width, border_radius=radius)

    def ell(self, font, text, max_w):
        text = str(text)
        if max_w <= 8 or font.size(text)[0] <= max_w:
            return text
        while len(text) > 1 and font.size(text + "...")[0] > max_w:
            text = text[:-1]
        return text + "..."

    def wrap(self, text, max_w=None):
        font = self.fonts["notice_body"]
        max_w = max_w or (self.panel.width - self.pad * 4)
        lines = []
        for paragraph in str(text).split("\n"):
            current = ""
            for word in paragraph.split(" "):
                while font.size(word)[0] > max_w and len(word) > 1:
                    cut = len(word)
                    while cut > 1 and font.size(word[:cut])[0] > max_w:
                        cut -= 1
                    if current:
                        lines.append(current)
                        current = ""
                    lines.append(word[:cut])
                    word = word[cut:]
                candidate = word if not current else current + " " + word
                if font.size(candidate)[0] <= max_w:
                    current = candidate
                else:
                    if current:
                        lines.append(current)
                    current = word
            lines.append(current)
        return lines

    def info_rows(self, text):
        return [_info(line) for line in self.wrap(text) if line.strip()]

    def surface(self):
        if self.ov is not None and getattr(self.ov, "virtual", None) is not None:
            return self.ov.virtual
        return pygame.display.get_surface()

    def calc_scale(self, screen):
        try:
            ui = float(_settings().get("ui_scale", 1.0))
        except (TypeError, ValueError):
            ui = 1.0
        fn = self.g.get("compute_scale")
        if fn is not None:
            try:
                return max(0.5, float(fn(screen, ui)))
            except Exception:
                pass
        return max(0.6, screen.get_height() / 720.0 * ui)

    def make_fonts(self, s):
        fn = self.g.get("make_fonts")
        if fn is not None:
            try:
                return fn(s)
            except Exception:
                pass
        return {"notice_title": _font(max(16, int(24 * s)), True), "notice_body": _font(max(12, int(16 * s))),
                "small": _font(max(10, int(12 * s)), True), "help": _font(max(11, int(13 * s)), True)}

    def say(self, text, seconds=3.0):
        self.toast = (str(text), time.monotonic() + seconds)

    def show(self, title, lines):
        self.msg = (title, [str(x) for x in lines])
        self.touch = None

    # ------------------------------------------------------------------ paginas
    @property
    def page(self):
        return self.stack[-1]

    def push(self, page):
        self.stack.append(page)
        self.kb_open = False
        self.touch = None

    def back(self):
        if self.kb_open:
            self.kb_open = False
        elif len(self.stack) > 1:
            self.stack.pop()
            self.kb_open = False
        else:
            self.running = False

    def go_menu(self):
        while len(self.stack) > 1:
            self.stack.pop()
        self.kb_open = False

    def open_kb(self):
        if self.page.target is not None:
            self.kb_open = True
            self.kb_pos = [0, 0]

    def page_menu(self):
        def build(ui):
            count = len(entries())
            rows = [
                {"label": "Apps / Emuladores instalados", "sub": "Elegi una app del telefono, con buscador",
                 "tag": "MODO 1", "act": lambda: ui.push_apps("Apps instaladas", ui.pick_app_to_add)},
                {"label": "Archivo local (/storage/emulated/0)", "sub": "APK, PKG, ISO, CHD, RVZ, NSP, XCI, ZIP...",
                 "tag": "MODO 2", "act": ui.push_files},
            ]
            if count:
                rows.append({"label": "Administrar agregados", "sub": "%d en el carrusel" % count,
                             "tag": "", "act": ui.push_manage})
            rows.append({"label": "Cerrar", "act": ui.back})
            return "Elegi como agregarlo", rows
        return Page("Agregar Emulador, App o Juego", build)

    # --- nombre -----------------------------------------------------------------
    def push_name(self, title, initial, on_save):
        st = {"text": str(initial)[:32]}
        page = Page(title)

        def save():
            name = st["text"].strip()
            if not name:
                self.say("Escribi un nombre")
                return
            on_save(name)

        def build(ui):
            rows = [{"style": "input", "label": "Nombre", "value": st["text"], "act": ui.open_kb},
                    {"label": "Guardar en el carrusel", "tag": "OK", "act": save},
                    {"label": "Cancelar", "act": ui.back}]
            return "Como se va a ver la tarjeta", rows

        page.build = build
        page.target = {"get": lambda: st["text"], "set": lambda v: st.__setitem__("text", v), "max": 32,
                       "done": lambda: setattr(page, "sel", 1)}
        self.push(page)
        self.kb_open = True

    # --- modo 1: apps instaladas ------------------------------------------------
    def push_apps(self, title, on_pick):
        st = {"query": "", "system": False, "apps": None, "err": ""}

        def load():
            try:
                apps = list_installed_apps()
                for a in apps:
                    a["cf"] = (a["name"] + " " + a["package"]).casefold()
                st["apps"] = apps
            except Exception as exc:
                traceback.print_exc()
                st["err"] = "No se pudo leer la lista: " + str(exc)[:60]
                st["apps"] = []

        threading.Thread(target=load, daemon=True).start()
        page = Page(title)

        def toggle():
            st["system"] = not st["system"]

        def build(ui):
            rows = [{"style": "input", "label": "Buscar", "value": st["query"], "hint": "toca para escribir",
                     "act": ui.open_kb},
                    {"style": "toggle", "label": "Apps del sistema", "value": "Mostrar" if st["system"] else "Ocultar",
                     "act": toggle}]
            apps = st["apps"]
            if apps is None:
                rows.append(_info("Cargando aplicaciones..."))
                return "Leyendo el telefono", rows
            q = st["query"].casefold().strip()
            shown = [a for a in apps if a["launchable"] and (st["system"] or not a["system"])
                     and (not q or q in a["cf"])]
            if not shown:
                rows.append(_info("No hay apps que coincidan."))
            for a in shown:
                rows.append({"label": a["name"], "sub": a["package"], "tag": "",
                             "act": functools.partial(on_pick, a)})
            if st["err"]:
                rows.append(_info(st["err"]))
            return "%d apps - toca una para elegirla" % len(shown), rows

        page.build = build
        page.target = {"get": lambda: st["query"], "set": lambda v: st.__setitem__("query", v), "max": 30}
        self.push(page)

    def pick_app_to_add(self, app):
        if any(e["kind"] == "app" and e.get("package") == app["package"] for e in entries()):
            self.say("Ya esta en el carrusel: " + app["name"])
            return
        self.push_name("Nombre de la app", app["name"], lambda name: self.save_app(app["package"], name))

    def save_app(self, package, name):
        add_entry({"name": name, "kind": "app", "package": package, "path": "", "console": None,
                   "emulator": emulator_key_for_package(package)})
        self.go_menu()
        self.say("Agregado al carrusel: " + name)

    # --- modo 2: explorador de archivos -------------------------------------------
    def push_files(self):
        start = DOWNLOAD_DIR if os.path.isdir(DOWNLOAD_DIR) else ROOT_DIR
        st = {"path": start, "only": True, "cache": None}
        page = Page("Archivo local")

        def scan():
            key = (st["path"], st["only"])
            if st["cache"] is not None and st["cache"][0] == key:
                return st["cache"][1]
            dirs, files, err = [], [], ""
            try:
                with os.scandir(st["path"]) as it:
                    for e in it:
                        if e.name.startswith("."):
                            continue
                        try:
                            if e.is_dir():
                                dirs.append(e.name)
                                continue
                            ext = os.path.splitext(e.name)[1].lower()
                            if st["only"] and ext not in ALL_EXTS:
                                continue
                            files.append((e.name, ext, e.stat().st_size))
                        except OSError:
                            continue
            except PermissionError:
                err = "Sin permiso para leer esta carpeta."
            except OSError as exc:
                err = str(exc)[:70]
            dirs.sort(key=str.casefold)
            files.sort(key=lambda f: f[0].casefold())
            st["cache"] = (key, (dirs, files, err))
            return dirs, files, err

        def go(path):
            st["path"] = path
            page.sel = -1
            page.scroll = 0.0

        def toggle():
            st["only"] = not st["only"]
            page.sel = -1

        def build(ui):
            rows = []
            if ANDROID and not has_all_files_access():
                rows.append({"label": "Falta el permiso 'Acceso a todos los archivos'",
                             "sub": "Toca para abrir Ajustes y activarlo", "tag": "!", "act": request_all_files_access})
            if st["path"] != DOWNLOAD_DIR and os.path.isdir(DOWNLOAD_DIR):
                rows.append({"label": "Ir a Download", "tag": "ATAJO", "act": lambda: go(DOWNLOAD_DIR)})
            if st["path"].rstrip("/") != ROOT_DIR.rstrip("/"):
                rows.append({"label": "Ir a la raiz (almacenamiento)", "tag": "ATAJO", "act": lambda: go(ROOT_DIR)})
                parent = os.path.dirname(st["path"].rstrip("/")) or ROOT_DIR
                if parent.startswith(ROOT_DIR):
                    rows.append({"label": ".. Subir una carpeta", "tag": "", "act": lambda: go(parent)})
            rows.append({"style": "toggle", "label": "Mostrar", "act": toggle,
                         "value": "Solo compatibles" if st["only"] else "Todos los archivos"})
            dirs, files, err = scan()
            if err:
                rows.extend(self.info_rows(err))
            for name in dirs:
                rows.append({"label": name + "/", "tag": "CARPETA",
                             "act": functools.partial(go, os.path.join(st["path"], name))})
            for name, ext, size in files:
                rows.append({"label": name, "sub": fmt_size(size), "tag": ext[1:].upper(),
                             "act": functools.partial(self.push_detect, os.path.join(st["path"], name))})
            if not dirs and not files and not err:
                rows.append(_info("(carpeta vacia)"))
            return st["path"], rows

        page.build = build
        self.push(page)

    # --- deteccion y acciones ---------------------------------------------------------
    def push_detect(self, path):
        info = detect(path)
        st = {"emu": None, "pkg": None, "was": False, "next": 0.0}
        cons = CONSOLES.get(info["console"] or "unknown", CONSOLES["unknown"])
        if info["type"] == "apk":
            st["was"] = bool(info["apk"] and app_installed(info["apk"]["package"]))
        else:
            linked = _settings()["custom_emulators"].get(info["console"])
            if isinstance(linked, dict) and app_installed(linked.get("package")):
                st["emu"], st["pkg"] = linked.get("emulator"), linked.get("package")
            else:
                st["emu"], st["pkg"] = first_installed(cons[2])
        site = self.g.get("EMULATOR_DOWNLOAD_SITE", SITE_DEFAULT)
        page = Page("Detectado: " + info["name"])

        def choose_other():
            def picked(app):
                st["emu"], st["pkg"] = emulator_key_for_package(app["package"]), app["package"]
                self.back()
                self.say("Emulador: " + app["name"])
            self.push_apps("Elegir emulador instalado", picked)

        def try_now():
            try:
                launch_rom(st["emu"], st["pkg"], info["path"])
            except Exception as exc:
                self.show("Lanzamiento", [str(exc)])

        def link_uninstalled():
            key = cons[2][0]
            st["emu"], st["pkg"] = key, EMULATORS[key]["packages"][0]
            add_named()

        def add_named():
            default = Path(info["name"]).stem.replace("_", " ").replace(".", " ").strip() or info["name"]
            self.push_name("Nombre del juego", default, save_file)

        def save_file(name):
            data = _settings()
            data["custom_emulators"][info["console"] or "unknown"] = {"emulator": st["emu"], "package": st["pkg"]}
            add_entry({"name": name, "kind": "file", "path": info["path"], "console": info["console"],
                       "emulator": st["emu"], "package": st["pkg"]})
            self.go_menu()
            self.say("Agregado al carrusel: " + name)

        def install():
            ok, message = install_apk(info["path"])
            self.say(message, 5.0)
            if ok:
                self.show("Instalador abierto", [
                    "Termina la instalacion en la pantalla de Android.",
                    "Despues volve a Torbox360 y toca 'Agregar al carrusel'."])

        def add_apk():
            meta = info["apk"]
            if not meta:
                self.say("No se pudo leer el paquete del APK")
                return
            if any(e["kind"] == "app" and e.get("package") == meta["package"] for e in entries()):
                self.say("Ya esta en el carrusel")
                return
            self.push_name("Nombre de la app", meta["label"] or info["name"],
                           lambda name: self.save_app(meta["package"], name))

        def extract():
            self.say("Extrayendo... puede tardar", 60.0)

            def work():
                try:
                    import download_manager as dm
                    dest = dm.extract_zip(info["path"])
                    self.say("Extraido en: " + str(dest), 6.0)
                except Exception as exc:
                    self.say("No se pudo extraer: " + str(exc)[:60], 6.0)

            threading.Thread(target=work, daemon=True).start()

        def tick(ui):
            if info["type"] == "apk" and info["apk"] and time.monotonic() >= st["next"]:
                st["next"] = time.monotonic() + 2.0
                now_installed = app_installed(info["apk"]["package"])
                if now_installed and not st["was"]:
                    ui.say("Instalada. Ya podes agregarla al carrusel.", 5.0)
                st["was"] = now_installed

        def build(ui):
            rows = [_info("Tipo: " + info["label"]), _info("Tamano: " + fmt_size(info["size"]))]
            for line in info["details"]:
                rows.extend(ui.info_rows(line))
            kind = info["type"]
            if kind == "apk":
                meta = info["apk"]
                if meta:
                    rows.extend(ui.info_rows("App: %s (%s) %s" % (meta["label"], meta["package"], meta["version"])))
                    rows.append(_info("Estado: " + ("ya instalada" if st["was"] else "no instalada")))
                rows.append({"label": "Instalar APK", "sub": "Abre el instalador nativo de Android", "tag": "APK", "act": install})
                rows.append({"label": "Agregar al carrusel", "sub": "Se abre desde la tarjeta cuando este instalada",
                             "tag": "", "act": add_apk})
            elif kind == "archive" and info["ext"] == ".zip":
                rows.append({"label": "Extraer en Download/Torbox360/Juegos", "tag": "ZIP", "act": extract})
            elif kind in ("rom", "unknown"):
                if st["emu"]:
                    emu = EMULATORS.get(st["emu"], {"name": st["pkg"]})
                    rows.append(_info("Emulador: %s (instalado)" % emu["name"]))
                    if emu.get("note"):
                        rows.extend(ui.info_rows(emu["note"]))
                    rows.append({"label": "Agregar al carrusel con " + emu["name"],
                                 "sub": "Se guarda y se vincula a esta consola", "tag": "OK", "act": add_named})
                    rows.append({"label": "Probar ahora", "tag": "", "act": try_now})
                elif cons[2]:
                    names = " / ".join(EMULATORS[k]["name"] for k in cons[2])
                    rows.extend(ui.info_rows("No tenes instalado: %s. Descargalo desde %s." % (names, site)))
                    rows.append({"label": "Agregar igual (vincular sin instalar)", "tag": "", "act": link_uninstalled})
                else:
                    rows.extend(ui.info_rows("No hay emulador conocido para esto. Podes vincular uno a mano."))
                rows.append({"label": "Elegir otro emulador instalado", "tag": "", "act": choose_other})
                if st["emu"] is None and not cons[2]:
                    pass
            rows.append({"label": "Volver", "act": ui.back})
            return info["path"], rows

        page.build = build
        page.tick = tick
        self.push(page)

    # --- administrar ---------------------------------------------------------------------
    def push_manage(self):
        def build(ui):
            rows = []
            for entry in entries():
                detail = entry.get("package") if entry["kind"] == "app" else entry.get("path", "")
                rows.append({"label": entry["name"], "sub": str(detail), "tag": "APP" if entry["kind"] == "app" else "JUEGO",
                             "act": functools.partial(ui.push_entry, entry["id"])})
            if not rows:
                rows.append(_info("No hay elementos agregados."))
            rows.append({"label": "Volver", "act": ui.back})
            return "%d elementos" % len(entries()), rows
        self.push(Page("Administrar agregados", build))

    def push_entry(self, ident):
        entry = next((e for e in entries() if e["id"] == ident), None)
        if entry is None:
            return

        def rename(name):
            rename_entry(ident, name)
            self.back()
            self.back()
            self.say("Renombrado: " + name)

        def remove():
            remove_entry(ident)
            self.back()
            self.say("Quitado del carrusel")

        def build(ui):
            return entry.get("path") or entry.get("package", ""), [
                {"label": "Renombrar", "act": lambda: ui.push_name("Nuevo nombre", entry["name"], rename)},
                {"label": "Quitar del carrusel", "tag": "BORRAR", "act": remove},
                {"label": "Volver", "act": ui.back}]
        self.push(Page(entry["name"], build))

    # ------------------------------------------------------------------ teclado en pantalla
    def kb_rows(self):
        return [list(r) for r in KB_ROWS] + [list(KB_SPECIAL)]

    def type_char(self, ch):
        target = self.page.target
        if target is None or not ch or not ch.isprintable():
            return
        text = target["get"]()
        if len(text) < target.get("max", 40):
            target["set"](text + ch)

    def backspace(self):
        target = self.page.target
        if target is not None:
            target["set"](target["get"]()[:-1])

    def kb_press(self):
        rows = self.kb_rows()
        r = min(self.kb_pos[0], len(rows) - 1)
        c = min(self.kb_pos[1], len(rows[r]) - 1)
        label = rows[r][c]
        if r == len(rows) - 1:
            if label == "Mayus":
                self.shift = not self.shift
            elif label == "Espacio":
                self.type_char(" ")
            elif label == "Borrar":
                self.backspace()
            else:
                self.kb_done()
            return
        self.type_char(label.upper() if self.shift else label)
        self.shift = False

    def kb_done(self):
        self.kb_open = False
        done = (self.page.target or {}).get("done")
        if done:
            done()

    def kb_move(self, dx, dy):
        rows = self.kb_rows()
        r = max(0, min(len(rows) - 1, self.kb_pos[0] + dy))
        c = self.kb_pos[1] + dx
        c = max(0, min(len(rows[r]) - 1, c))
        self.kb_pos = [r, c]

    # ------------------------------------------------------------------ seleccion y scroll
    def selectable(self, index):
        if not 0 <= index < len(self.rows):
            return False
        row = self.rows[index]
        return row.get("act") is not None and row.get("style") != "info"

    def move(self, step):
        page, index = self.page, self.page.sel + step
        while 0 <= index < len(self.rows) and not self.selectable(index):
            index += step
        if 0 <= index < len(self.rows):
            page.sel = index
            self.ensure_visible()

    def ensure_visible(self):
        page = self.page
        top = self.pad + page.sel * (self.rh + self.gap)
        if top < page.scroll:
            page.scroll = float(top - self.pad)
        elif top + self.rh > page.scroll + self.panel.height - self.pad:
            page.scroll = float(top + self.rh - self.panel.height + self.pad * 2)
        page.scroll = max(0.0, min(page.scroll, self.max_scroll))

    def activate(self):
        page = self.page
        if self.selectable(page.sel):
            try:
                self.rows[page.sel]["act"]()
            except Exception as exc:
                traceback.print_exc()
                self.show("Error", [str(exc)[:160]])

    # ------------------------------------------------------------------ eventos
    def tap(self, pos):
        if self.kb_open:
            for rect, r, c in self.kb_keys:
                if rect.collidepoint(pos):
                    self.kb_pos = [r, c]
                    self.kb_press()
                    return
        if self.back_rect is not None and self.back_rect.inflate(10, 10).collidepoint(pos):
            self.back()
            return
        if self.kbbtn_rect is not None and self.kbbtn_rect.inflate(10, 10).collidepoint(pos):
            self.open_kb()
            return
        for rect, index in self.row_rects:
            if rect.collidepoint(pos) and self.selectable(index):
                self.page.sel = index
                self.activate()
                return

    def on_down(self, pos):
        self.touch = {"start": pos, "last": pos, "moved": False}

    def on_move(self, pos):
        t = self.touch
        if t is None:
            return
        threshold = max(12, int(14 * self.s))
        if not t["moved"] and (abs(pos[1] - t["start"][1]) > threshold or abs(pos[0] - t["start"][0]) > threshold * 2):
            t["moved"] = True
        if t["moved"] and self.panel.collidepoint(t["start"]):
            page = self.page
            page.scroll = max(0.0, min(page.scroll - (pos[1] - t["last"][1]), self.max_scroll))
        t["last"] = pos

    def on_up(self, pos):
        t, self.touch = self.touch, None
        if t is not None and not t["moved"]:
            self.tap(pos)

    def handle(self, ev):
        kind = ev.type
        if kind == pygame.QUIT:
            pygame.event.post(pygame.event.Event(pygame.QUIT))
            self.running = False
            return
        if self.msg is not None:
            dismiss = (
                (kind == pygame.KEYDOWN and ev.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_ESCAPE, pygame.K_SPACE))
                or (kind == pygame.JOYBUTTONDOWN and ev.button in (0, 1))
                or (kind == pygame.MOUSEBUTTONDOWN and getattr(ev, "button", 1) == 1))
            if dismiss:
                self.msg = None
                self.touch = None
            return
        if kind == pygame.MOUSEBUTTONDOWN and getattr(ev, "button", 1) == 1:
            self.on_down(tuple(ev.pos))
        elif kind == pygame.MOUSEMOTION:
            self.on_move(tuple(ev.pos))
        elif kind == pygame.MOUSEBUTTONUP and getattr(ev, "button", 1) == 1:
            self.on_up(tuple(ev.pos))
        elif kind == pygame.MOUSEWHEEL:
            page = self.page
            page.scroll = max(0.0, min(page.scroll - ev.y * 60 * self.s, self.max_scroll))
        elif kind == pygame.KEYDOWN:
            key = ev.key
            if key == pygame.K_ESCAPE:
                self.back()
            elif key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                if self.kb_open:
                    self.kb_done()
                else:
                    self.activate()
            elif key == pygame.K_UP:
                self.kb_move(0, -1) if self.kb_open else self.move(-1)
            elif key == pygame.K_DOWN:
                self.kb_move(0, 1) if self.kb_open else self.move(1)
            elif key == pygame.K_LEFT and self.kb_open:
                self.kb_move(-1, 0)
            elif key == pygame.K_RIGHT and self.kb_open:
                self.kb_move(1, 0)
            elif key == pygame.K_PAGEUP:
                self.move(-6)
            elif key == pygame.K_PAGEDOWN:
                self.move(6)
            elif key == pygame.K_BACKSPACE:
                if self.page.target is not None:
                    self.backspace()
                else:
                    self.back()
            elif getattr(ev, "unicode", ""):
                self.type_char(ev.unicode)
        elif kind == pygame.JOYHATMOTION:
            hx, hy = ev.value
            if hy > 0 and self.last_hat[1] <= 0:
                self.kb_move(0, -1) if self.kb_open else self.move(-1)
            elif hy < 0 and self.last_hat[1] >= 0:
                self.kb_move(0, 1) if self.kb_open else self.move(1)
            if hx != 0 and self.last_hat[0] == 0 and self.kb_open:
                self.kb_move(1 if hx > 0 else -1, 0)
            self.last_hat = (hx, hy)
        elif kind == pygame.JOYAXISMOTION:
            if ev.axis in (0, 1):
                self.axis[ev.axis] = ev.value
                if abs(ev.value) < 0.5:
                    self.axis_next = 0.0
        elif kind == pygame.JOYBUTTONDOWN:
            b = ev.button
            if b == 0:
                self.kb_press() if self.kb_open else self.activate()
            elif b == 1:
                self.back()
            elif b == 2:
                self.backspace()
            elif b == 3:
                self.open_kb()
            elif b == 4:
                self.move(-6)
            elif b == 5:
                self.move(6)
            elif b == 7 and self.kb_open:
                self.kb_done()

    def update(self):
        now = time.monotonic()
        if self.msg is None and now >= self.axis_next:
            ay, ax = self.axis[1], self.axis[0]
            if abs(ay) > 0.65:
                step = 1 if ay > 0 else -1
                self.kb_move(0, step) if self.kb_open else self.move(step)
                self.axis_next = now + 0.17
            elif abs(ax) > 0.65 and self.kb_open:
                self.kb_move(1 if ax > 0 else -1, 0)
                self.axis_next = now + 0.17
        if self.toast is not None and now > self.toast[1]:
            self.toast = None
        tick = self.page.tick
        if tick is not None:
            try:
                tick(self)
            except Exception:
                traceback.print_exc()

    # ------------------------------------------------------------------ dibujo
    def layout(self, screen):
        w, h = screen.get_size()
        if (w, h) != self.size or abs(self.calc_scale(screen) - self.s) > 0.001:
            self.size = (w, h)
            self.s = self.calc_scale(screen)
            self.fonts = self.make_fonts(self.s)
        s, f = self.s, self.fonts
        self.m = margin = max(14, int(34 * s))
        self.pad = max(6, int(10 * s))
        self.gap = max(4, int(6 * s))
        head_bottom = margin + f["notice_title"].get_linesize() + f["small"].get_linesize() + int(14 * s)
        foot_h = max(54, min(int(54 * s), 96))
        foot_top = h - max(8, margin // 2) - foot_h
        self.foot = pygame.Rect(margin, foot_top, w - margin * 2, foot_h)
        bottom = foot_top - int(10 * s)
        if self.kb_open:
            kb_h = min(int(h * 0.46), 5 * max(34, int(48 * s)) + 6 * self.gap)
            self.kb_rect = pygame.Rect(margin, bottom - kb_h, w - margin * 2, kb_h)
            bottom = self.kb_rect.top - int(8 * s)
        self.panel = pygame.Rect(margin, head_bottom, w - margin * 2, max(60, bottom - head_bottom))
        page = self.page
        self.sub, self.rows = page.build(self)
        has_sub = any(r.get("sub") for r in self.rows)
        body_h, small_h = f["notice_body"].get_linesize(), f["small"].get_linesize()
        self.rh = max(int(54 * s), body_h + (small_h if has_sub else 0) + int(20 * s))
        total = self.pad * 2 + len(self.rows) * (self.rh + self.gap)
        self.max_scroll = float(max(0, total - self.panel.height))
        if not self.selectable(page.sel):
            page.sel = next((i for i in range(len(self.rows)) if self.selectable(i)), 0)
            self.ensure_visible()
        page.scroll = max(0.0, min(page.scroll, self.max_scroll))

    def draw(self, screen):
        s, f = self.s, self.fonts
        w, h = screen.get_size()
        bg = self.g.get("draw_topographic_background")
        drawn = False
        if bg is not None:
            try:
                bg(screen, time.monotonic(), s)
                drawn = True
            except Exception:
                drawn = False
        if not drawn:
            screen.fill(self.c("SURFACE"))
        white, muted, green = self.c("WHITE"), self.c("MUTED"), self.c("GREEN")
        surface_c, alt, on_accent, focus = self.c("SURFACE"), self.c("SURFACE_ALT"), self.c("ON_ACCENT"), self.c("FOCUS")
        m = self.m
        title = self.text(f["notice_title"], self.page.title, white)
        screen.blit(title, (m, m))
        sub = self.ell(f["small"], self.sub, w - m * 2)
        screen.blit(self.text(f["small"], sub, muted), (m, m + title.get_height() + int(2 * s)))

        # panel + filas
        radius = max(8, int(14 * s))
        self.rounded(screen, surface_c, self.panel, radius)
        self.rounded(screen, green, self.panel, radius, max(2, int(2 * s)))
        screen.set_clip(self.panel.inflate(-4, -4))
        self.row_rects = []
        page = self.page
        y = self.panel.top + self.pad - page.scroll
        for index, row in enumerate(self.rows):
            rect = pygame.Rect(self.panel.left + self.pad, int(y), self.panel.width - self.pad * 2 - int(8 * s), self.rh)
            y += self.rh + self.gap
            if rect.bottom < self.panel.top or rect.top > self.panel.bottom:
                continue
            self.row_rects.append((rect, index))
            self.draw_row(screen, rect, row, index == page.sel)
        screen.set_clip(None)
        if self.max_scroll > 0:
            track = pygame.Rect(self.panel.right - int(9 * s), self.panel.top + self.pad, max(3, int(4 * s)), self.panel.height - self.pad * 2)
            thumb_h = max(int(24 * s), int(track.height * self.panel.height / (self.panel.height + self.max_scroll)))
            thumb = pygame.Rect(track.left, track.top + int((track.height - thumb_h) * page.scroll / self.max_scroll), track.width, thumb_h)
            self.rounded(screen, alt, track, track.width // 2)
            self.rounded(screen, green, thumb, track.width // 2)

        if self.kb_open:
            self.draw_keyboard(screen)

        # pie: volver / teclado / ayuda
        foot = self.foot
        label = "Cerrar teclado" if self.kb_open else "<  Volver (B)"
        surf = self.text(f["notice_body"], label, white)
        self.back_rect = pygame.Rect(foot.left, foot.top, surf.get_width() + max(36, int(40 * s)), foot.height)
        self.rounded(screen, surface_c, self.back_rect, radius)
        self.rounded(screen, green, self.back_rect, radius, max(2, int(3 * s)))
        screen.blit(surf, surf.get_rect(center=self.back_rect.center))
        self.kbbtn_rect = None
        left = self.back_rect.right + int(14 * s)
        if page.target is not None and not self.kb_open:
            ks = self.text(f["notice_body"], "Teclado (Y)", white)
            self.kbbtn_rect = pygame.Rect(left, foot.top, ks.get_width() + max(36, int(40 * s)), foot.height)
            self.rounded(screen, surface_c, self.kbbtn_rect, radius)
            self.rounded(screen, green, self.kbbtn_rect, radius, max(2, int(3 * s)))
            screen.blit(ks, ks.get_rect(center=self.kbbtn_rect.center))
            left = self.kbbtn_rect.right + int(14 * s)
        help_text = "Tocar: elegir   Arrastrar: desplazar   Mando: A elegir, B volver, X borrar, Y teclado"
        room = foot.right - left
        if room > int(180 * s):
            ht = self.text(f["help"], self.ell(f["help"], help_text, room), muted)
            screen.blit(ht, (left, foot.centery - ht.get_height() // 2))

        if self.toast is not None:
            ts = self.text(f["notice_body"], self.ell(f["notice_body"], self.toast[0], w - m * 4), white)
            box = ts.get_rect().inflate(int(40 * s), int(22 * s))
            box.midbottom = (w // 2, foot.top - int(8 * s))
            self.rounded(screen, surface_c, box, radius)
            self.rounded(screen, self.c("AMBER"), box, radius, max(2, int(2 * s)))
            screen.blit(ts, ts.get_rect(center=box.center))
        if self.msg is not None:
            self.draw_msg(screen)

    def draw_row(self, screen, rect, row, selected):
        s, f = self.s, self.fonts
        white, muted = self.c("WHITE"), self.c("MUTED")
        style = row.get("style", "item")
        if style == "info":
            t = self.text(f["notice_body"], self.ell(f["notice_body"], row["label"], rect.width - 8), muted)
            screen.blit(t, (rect.left + int(6 * s), rect.centery - t.get_height() // 2))
            return
        enabled = row.get("act") is not None
        fill = self.c("GREEN") if selected else self.c("SURFACE_ALT")
        self.rounded(screen, fill, rect, max(6, int(10 * s)))
        fg = self.c("ON_ACCENT") if selected else (white if enabled else muted)
        sub_c = self.c("ON_ACCENT") if selected else muted
        right_w = 0
        value = row.get("tag", "")
        if style in ("input", "toggle"):
            value = row.get("value", "")
            if style == "input":
                caret = "_" if (self.kb_open and selected and int(time.monotonic() * 2) % 2 == 0) else ""
                value = (value + caret) if value or caret else row.get("hint", "")
        if value:
            vc = self.c("ON_ACCENT") if selected else self.c("FOCUS")
            vf = f["small"] if style not in ("input", "toggle") else f["notice_body"]
            vt = self.text(vf, self.ell(vf, value, int(rect.width * 0.45)), vc)
            screen.blit(vt, (rect.right - int(14 * s) - vt.get_width(), rect.centery - vt.get_height() // 2))
            right_w = vt.get_width() + int(22 * s)
        max_w = rect.width - int(28 * s) - right_w
        label = self.text(f["notice_body"], self.ell(f["notice_body"], row["label"], max_w), fg)
        if row.get("sub"):
            sub = self.text(f["small"], self.ell(f["small"], row["sub"], max_w), sub_c)
            total = label.get_height() + sub.get_height()
            y0 = rect.centery - total // 2
            screen.blit(label, (rect.left + int(14 * s), y0))
            screen.blit(sub, (rect.left + int(14 * s), y0 + label.get_height()))
        else:
            screen.blit(label, (rect.left + int(14 * s), rect.centery - label.get_height() // 2))

    def draw_keyboard(self, screen):
        s, f = self.s, self.fonts
        rect = self.kb_rect
        radius = max(8, int(12 * s))
        self.rounded(screen, self.c("SURFACE"), rect, radius)
        self.rounded(screen, self.c("GREEN"), rect, radius, max(2, int(2 * s)))
        rows = self.kb_rows()
        gap = self.gap
        n = len(rows)
        key_h = (rect.height - gap * (n + 1)) // n
        self.kb_keys = []
        y = rect.top + gap
        inner_w = rect.width - gap * 2
        for r, row in enumerate(rows):
            special = r == n - 1
            weights = KB_WEIGHTS if special else [1.0] * len(row)
            unit = (inner_w - gap * (len(row) - 1)) / sum(weights)
            x = rect.left + gap
            for c, label in enumerate(row):
                width = int(unit * weights[c])
                key = pygame.Rect(int(x), y, width, key_h)
                x += width + gap
                self.kb_keys.append((key, r, c))
                selected = (self.kb_pos[0], min(self.kb_pos[1], len(rows[self.kb_pos[0]]) - 1)) == (r, c)
                self.rounded(screen, self.c("GREEN") if selected else self.c("SURFACE_ALT"), key, max(5, int(8 * s)))
                if special and label == "Mayus" and self.shift and not selected:
                    self.rounded(screen, self.c("GREEN"), key, max(5, int(8 * s)), max(2, int(2 * s)))
                shown = label.upper() if (self.shift and not special) else label
                t = self.text(f["notice_body"], shown, self.c("ON_ACCENT") if selected else self.c("WHITE"))
                screen.blit(t, t.get_rect(center=key.center))
            y += key_h + gap

    def draw_msg(self, screen):
        s, f = self.s, self.fonts
        w, h = screen.get_size()
        shade = pygame.Surface((w, h), pygame.SRCALPHA)
        shade.fill((0, 0, 0, 170))
        screen.blit(shade, (0, 0))
        title, lines = self.msg
        pad = int(26 * s)
        panel_w = min(int(720 * s), w - int(60 * s))
        body = f["notice_body"]
        wrapped = []
        for line in lines:
            wrapped.extend(self.wrap(line, panel_w - pad * 2))
        tt = self.text(f["notice_title"], title, self.c("WHITE"))
        foot = self.text(f["help"], "TOCAR / A: CONTINUAR", self.c("MUTED"))
        panel_h = pad * 2 + tt.get_height() + int(14 * s) + body.get_linesize() * len(wrapped) + int(20 * s) + foot.get_height()
        rect = pygame.Rect(0, 0, panel_w, min(panel_h, h - int(30 * s)))
        rect.center = (w // 2, h // 2)
        self.rounded(screen, self.c("SURFACE"), rect, int(16 * s))
        self.rounded(screen, self.c("AMBER"), rect, int(16 * s), max(2, int(2 * s)))
        y = rect.top + pad
        screen.blit(tt, (rect.left + pad, y))
        y += tt.get_height() + int(14 * s)
        for line in wrapped:
            if line.strip():
                screen.blit(self.text(body, line, self.c("MUTED")), (rect.left + pad, y))
            y += body.get_linesize()
        screen.blit(foot, (rect.left + pad, min(y + int(20 * s), rect.bottom - pad - foot.get_height())))

    # ------------------------------------------------------------------ bucle
    def run(self):
        ov = self.ov
        previous = None
        if ov is not None:
            previous = getattr(ov, "modal_raw", False)
            ov.modal_raw = True
            ov.drag = None
        self.push(self.page_menu())
        clock = pygame.time.Clock()
        try:
            while self.running:
                clock.tick(60)
                screen = self.surface()
                if screen is None:
                    break
                self.layout(screen)
                for ev in pygame.event.get():
                    self.handle(ev)
                    if not self.running:
                        break
                if not self.running:
                    break
                self.update()
                self.layout(screen)
                self.draw(screen)
                pygame.display.flip()
        finally:
            if ov is not None:
                ov.modal_raw = previous
                ov.drag = None


def run_modal(g, items=None):
    if isinstance(items, list):
        _S["items"] = items
    Modal(g, g.get("TOUCH_OVERLAY")).run()


# =============================================================================
# ENGANCHES EN torbox360_mobile (se llama una vez, antes de touch_overlay.install)
# =============================================================================
def _check_item(g, item):
    entry = entry_for_key(item.cover_key)
    if entry is None:
        return ("Elemento no encontrado", ["Ya no esta en los ajustes. Volve a agregarlo con la tarjeta +."])
    if not ANDROID and not SIMULAR:
        return ("Solo disponible en Android", ["Esta tarjeta se lanza con pyjnius en el telefono."])
    site = g.get("EMULATOR_DOWNLOAD_SITE", SITE_DEFAULT)
    if entry["kind"] == "app":
        if not app_installed(entry.get("package")):
            return ("Falta " + entry["name"], [
                "%s no esta instalado en este telefono." % entry.get("package", "La app"),
                "Instalalo (o descargalo desde %s) y volve a abrirlo desde Torbox360." % site])
        return None
    path = entry.get("path")
    if not path or not os.path.exists(path):
        return ("No se encontro el archivo", [str(path)])
    key, pkg = resolve_emulator(entry)
    if pkg is None:
        cons = CONSOLES.get(entry.get("console") or "unknown", CONSOLES["unknown"])
        names = " / ".join(EMULATORS[k]["name"] for k in cons[2]) or "un emulador compatible"
        return ("Falta el emulador", ["Para este juego necesitas: " + names + ".",
                                      "Descargalo desde %s, instalalo y volve a abrirlo." % site])
    return None


def resolve_emulator(entry):
    package = entry.get("package")
    if package and app_installed(package):
        return entry.get("emulator") or emulator_key_for_package(package), package
    cons = CONSOLES.get(entry.get("console") or "unknown", CONSOLES["unknown"])
    return first_installed(cons[2])


def launch_item(item):
    entry = entry_for_key(item.cover_key)
    if entry is None:
        raise RuntimeError("El elemento ya no esta en los ajustes")
    if entry["kind"] == "app":
        return launch_package(entry["package"])
    key, pkg = resolve_emulator(entry)
    if pkg is None:
        raise RuntimeError("Falta el emulador para este juego")
    launch_rom(key, pkg, entry["path"])
    return pkg


def _key_in(args, kwargs):
    """Clave tbx_* en cualquier kwarg o argumento posicional (no depende del nombre)."""
    for value in list(kwargs.values()) + list(args):
        if isinstance(value, str) and value.startswith("tbx_"):
            return value
    return None


def _key_for_title(title):
    if title == CARD_TITLE:
        return PLUS_KEY
    for entry in entries():
        if entry["name"] == title:
            return "tbx_" + entry["id"]
    return None


def install(g):
    """Conecta la tarjeta '+'. Llamar una sola vez, ANTES de touch_overlay.install(globals())."""
    if _S["installed"]:
        return
    _S["g"] = g

    # 1) Arte de la tarjeta "+" y de las agregadas (se pasa como 'image').
    original_card = g["draw_cover_card"]

    @functools.wraps(original_card)
    def draw_cover_card(surface, rect, title, image, *args, **kwargs):
        key = _key_in(args, kwargs) or _key_for_title(title)
        if key is not None:
            if key == PLUS_KEY and not kwargs.get("tag"):
                kwargs["tag"] = CARD_TAG
            if image is None:
                try:
                    image = card_art(rect.size, key)
                except Exception:
                    traceback.print_exc()
            for name in ("icon_key", "cover_key"):
                if name in kwargs:
                    kwargs[name] = None
        return original_card(surface, rect, title, image, *args, **kwargs)

    g["draw_cover_card"] = draw_cover_card

    # Red de seguridad: si draw_cover_card llega al arte por defecto (el aro verde),
    # lo reemplazamos aqui por el arte de la tarjeta.
    original_fallback = g.get("draw_fallback_art")
    if original_fallback is not None:
        @functools.wraps(original_fallback)
        def draw_fallback_art(surface, rect, title, *args, **kwargs):
            key = _key_in(args, kwargs) or _key_for_title(title)
            if key is not None:
                try:
                    surface.blit(card_art(rect.size, key), rect.topleft)
                    return None
                except Exception:
                    traceback.print_exc()
            return original_fallback(surface, rect, title, *args, **kwargs)

        g["draw_fallback_art"] = draw_fallback_art

    # 2) Guarda la lista 'items' viva para insertar/quitar tarjetas sin reiniciar.
    original_dashboard = g["draw_dashboard"]

    @functools.wraps(original_dashboard)
    def draw_dashboard(*args, **kwargs):
        items = args[3] if len(args) > 3 else kwargs.get("items")
        if isinstance(items, list):
            _S["items"] = items
        return original_dashboard(*args, **kwargs)

    g["draw_dashboard"] = draw_dashboard

    # 3) Preflight / lanzador.
    original_preflight = g["preflight"]

    def preflight(item):
        kind = getattr(item, "kind", None)
        if kind == KIND_ADD:
            _S["skip_fade"] = True
            return None
        if kind in (KIND_APP, KIND_FILE):
            return _check_item(g, item)
        return original_preflight(item)

    g["preflight"] = preflight

    original_factory = g["make_launch_factory"]

    def make_launch_factory(item):
        kind = getattr(item, "kind", None)
        if kind == KIND_ADD:
            return (lambda: None), KIND_ADD
        if kind in (KIND_APP, KIND_FILE):
            return (lambda: launch_item(item)), "android"
        return original_factory(item)

    g["make_launch_factory"] = make_launch_factory

    base = g["LaunchController"]

    class EmulatorsLauncher(base):
        def launch(self, label, group, process_factory):
            if group == KIND_ADD:
                try:
                    run_modal(g)
                except Exception as exc:
                    traceback.print_exc()
                    with self.lock:
                        self.state["error"] = "Agregar: " + str(exc)
                return True
            return base.launch(self, label, group, process_factory)

    g["LaunchController"] = EmulatorsLauncher

    music = g.get("BackgroundMusic")
    if music is not None and hasattr(music, "fade_out_for_app"):
        original_fade = music.fade_out_for_app

        def fade_out_for_app(self, duration=1.0):
            if _S["skip_fade"]:
                _S["skip_fade"] = False
                return False
            return original_fade(self, duration)

        music.fade_out_for_app = fade_out_for_app

    # 4) Ganchos que llama el codigo parcheado de torbox360_mobile.py.
    g["_tbx_emu_extend"] = extend_items
    g["_tbx_emu_bind"] = bind_settings
    g["BUILTIN_CARDS"] = int(g.get("BUILTIN_CARDS", 4)) + 1      # la tarjeta '+' es fija
    _S["installed"] = True
    print("[Torbox v1.7] tarjeta + instalada")
