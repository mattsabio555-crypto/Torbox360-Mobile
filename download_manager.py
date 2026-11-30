# -*- coding: utf-8 -*-
"""download_manager.py v1.3 - Gestor de descargas multi-hilo para Torbox360 Mobile.

Solo libreria estandar (urllib, threading, os, json, time, zipfile): no agrega
nada a `requirements` de buildozer.spec.

* Consulta HEAD + GET "Range: bytes=0-0" para saber si el servidor acepta rangos.
* Con rangos: hasta 6 hilos, cada uno escribe en su offset dentro de <nombre>.part.
* Sin rangos (o redireccion dinamica): cae solo a 1 hilo, sin fallar.
* Estado en <nombre>.meta.json (guardado cada ~1 s): pausa / corte de internet /
  cierre de la app -> REANUDAR continua desde el ultimo byte de cada hilo.
* Android: guarda en Download/Torbox360 (pyjnius); instala APK; extrae ZIP.

Prueba en PC:   python download_manager.py <url> [carpeta]
"""
from __future__ import annotations

import http.client
import json
import mimetypes
import os
import re
import shutil
import socket
import ssl
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from collections import deque

VERSION = "1.3"
THREADS = 6                      # hilos simultaneos con soporte de Range
CHUNK = 64 * 1024                # bytes por lectura
TIMEOUT = 20                     # segundos de espera por socket
MAX_RETRIES = 10                 # reintentos seguidos por hilo antes de rendirse
MIN_SEGMENT = 512 * 1024         # no se parte en trozos menores a esto
META_EVERY = 1.0                 # segundos entre guardados del .meta.json
SUBDIR = "Torbox360"
GAMES_SUBDIR = "Juegos"
USER_AGENT = ("Mozilla/5.0 (Linux; Android 14; Torbox360) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/120.0 Mobile Safari/537.36")

ANDROID = (
    hasattr(sys, "getandroidapilevel")
    or "ANDROID_ARGUMENT" in os.environ
    or "ANDROID_ROOT" in os.environ
)

# estados
PROBING, RUNNING, PAUSING, PAUSED = "probing", "downloading", "pausing", "paused"
ERROR, DONE, CANCELLED = "error", "done", "cancelled"

_NET_ERRORS = (urllib.error.URLError, socket.timeout, TimeoutError, ConnectionError,
               http.client.HTTPException, ssl.SSLError)
_RETRY_HTTP = (408, 425, 429, 500, 502, 503, 504)


class _Fatal(Exception):
    """Error que no se arregla reintentando (disco, 404, certificado...)."""


class _RangeRefused(Exception):
    """El servidor dejo de respetar 'Range' a mitad de la descarga."""


# ==============================================================================
# ANDROID (pyjnius)
# ==============================================================================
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


def _sdk():
    try:
        from jnius import autoclass
        return int(autoclass("android.os.Build$VERSION").SDK_INT)
    except Exception:
        return 0


def request_storage_permissions():
    """Pide permisos de almacenamiento en tiempo de ejecucion (si hay modulo android)."""
    if not ANDROID:
        return
    try:
        from android.permissions import request_permissions, Permission
        request_permissions([Permission.READ_EXTERNAL_STORAGE,
                             Permission.WRITE_EXTERNAL_STORAGE])
    except Exception:
        pass


def has_all_files_access():
    if not ANDROID or _sdk() < 30:
        return True
    try:
        from jnius import autoclass
        return bool(autoclass("android.os.Environment").isExternalStorageManager())
    except Exception:
        return True


def request_all_files_access():
    """Abre Ajustes > 'Acceso a todos los archivos' para esta app (Android 11+)."""
    try:
        from jnius import autoclass
        Intent = autoclass("android.content.Intent")
        Settings = autoclass("android.provider.Settings")
        Uri = autoclass("android.net.Uri")
        act = _activity()
        intent = Intent(Settings.ACTION_MANAGE_APP_ALL_FILES_ACCESS_PERMISSION,
                        Uri.parse("package:" + act.getPackageName()))
        intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        act.startActivity(intent)
        return True
    except Exception:
        traceback.print_exc()
        return False


def _writable(path):
    try:
        os.makedirs(path, exist_ok=True)
        probe = os.path.join(path, ".w%d" % os.getpid())
        with open(probe, "wb") as fh:
            fh.write(b"0")
        os.remove(probe)
        return True
    except OSError:
        return False


_DIR = None


def get_download_dir(refresh=False):
    """Carpeta de descargas: Download/Torbox360 (publica) o la mejor alternativa."""
    global _DIR
    if _DIR and not refresh and os.path.isdir(_DIR):
        return _DIR
    cands = []
    override = os.environ.get("TORBOX_DOWNLOAD_DIR")
    if override:
        cands.append(override)
    if ANDROID:
        try:
            from jnius import autoclass
            env = autoclass("android.os.Environment")
            pub = env.getExternalStoragePublicDirectory(env.DIRECTORY_DOWNLOADS)
            cands.append(os.path.join(pub.getAbsolutePath(), SUBDIR))
        except Exception:
            pass
        cands.append("/storage/emulated/0/Download/" + SUBDIR)
        try:                                   # respaldo: carpeta propia de la app
            ext = _activity().getExternalFilesDir(None)
            if ext is not None:
                cands.append(os.path.join(ext.getAbsolutePath(), "Download", SUBDIR))
        except Exception:
            pass
        cands.append(os.path.join(os.getcwd(), "Download", SUBDIR))
    else:
        cands.append(os.path.join(os.path.expanduser("~"), "Downloads", SUBDIR))
        cands.append(os.path.join(os.getcwd(), "Torbox360_Downloads"))
    seen = set()
    for cand in cands:
        if cand in seen:
            continue
        seen.add(cand)
        if _writable(cand):
            _DIR = cand
            return cand
    raise OSError("No hay carpeta de descargas con permiso de escritura")


def is_public_dir(path):
    return path.startswith(("/storage/emulated/0/Download", "/sdcard/Download"))


def can_install_packages():
    if not ANDROID or _sdk() < 26:
        return True
    try:
        return bool(_activity().getPackageManager().canRequestPackageInstalls())
    except Exception:
        return True


def _open_unknown_sources_settings():
    from jnius import autoclass
    Intent = autoclass("android.content.Intent")
    Settings = autoclass("android.provider.Settings")
    Uri = autoclass("android.net.Uri")
    act = _activity()
    intent = Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                    Uri.parse("package:" + act.getPackageName()))
    intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
    act.startActivity(intent)


def _relax_strict_mode():
    """Android 7+: evita FileUriExposedException al usar Uri.fromFile()."""
    try:
        if _sdk() >= 24:
            from jnius import autoclass
            StrictMode = autoclass("android.os.StrictMode")
            Builder = autoclass("android.os.StrictMode$VmPolicy$Builder")
            StrictMode.setVmPolicy(Builder().build())
    except Exception:
        traceback.print_exc()


def _view_file(path, mime):
    from jnius import autoclass
    Intent = autoclass("android.content.Intent")
    Uri = autoclass("android.net.Uri")
    File = autoclass("java.io.File")
    _relax_strict_mode()
    intent = Intent(Intent.ACTION_VIEW)
    intent.setDataAndType(Uri.fromFile(File(path)), mime)
    intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_GRANT_READ_URI_PERMISSION)
    _activity().startActivity(intent)


def install_apk(path):
    """Lanza el instalador nativo. Devuelve (ok, mensaje)."""
    if not ANDROID:
        return False, "Instalar APK solo en Android: " + path
    if not os.path.isfile(path):
        return False, "No se encuentra el archivo"
    try:
        if not can_install_packages():
            _open_unknown_sources_settings()
            return False, "Activa 'Instalar apps desconocidas' y toca INSTALAR otra vez"
        _view_file(path, "application/vnd.android.package-archive")
        return True, "Abriendo instalador..."
    except Exception as exc:
        traceback.print_exc()
        return False, "No se pudo abrir el instalador: " + str(exc)[:60]


def open_file(path):
    """Abre un archivo con la app que corresponda. Devuelve (ok, mensaje)."""
    if not os.path.exists(path):
        return False, "No se encuentra: " + path
    if not ANDROID:
        try:
            if sys.platform.startswith("win"):
                os.startfile(path)                       # type: ignore[attr-defined]
            else:
                import subprocess
                subprocess.Popen(["xdg-open", path])
            return True, "Abriendo..."
        except Exception:
            return False, path
    try:
        mime = mimetypes.guess_type(path)[0] or "*/*"
        _view_file(path, mime)
        return True, "Abriendo..."
    except Exception:
        return False, "Guardado en: " + path


# ==============================================================================
# RED
# ==============================================================================
_OPENER = None


def _ssl_context():
    """Contexto TLS. En Android el OpenSSL de python-for-android no trae CA:
    se cargan las del sistema (/system/etc/security/cacerts) o certifi si existe."""
    ctx = ssl.create_default_context()
    try:
        import certifi                                    # opcional
        ctx.load_verify_locations(cafile=certifi.where())
        return ctx
    except Exception:
        pass
    if ANDROID:
        loaded = 0
        for folder in ("/apex/com.android.conscrypt/cacerts", "/system/etc/security/cacerts"):
            try:
                names = os.listdir(folder)
            except OSError:
                continue
            for fname in names:
                try:
                    ctx.load_verify_locations(cafile=os.path.join(folder, fname))
                    loaded += 1
                except Exception:
                    pass
        if not loaded:
            print("[download_manager] sin certificados CA del sistema; agrega certifi")
    return ctx


def _opener():
    global _OPENER
    if _OPENER is None:
        _OPENER = urllib.request.build_opener(
            urllib.request.HTTPSHandler(context=_ssl_context()))
    return _OPENER


def _open(url, headers=None, method=None, timeout=TIMEOUT):
    hdr = {"User-Agent": USER_AGENT, "Accept": "*/*", "Accept-Encoding": "identity"}
    if headers:
        hdr.update(headers)
    return _opener().open(urllib.request.Request(url, headers=hdr, method=method),
                          timeout=timeout)


def _net_message(exc):
    reason = getattr(exc, "reason", exc)
    if isinstance(reason, ssl.SSLCertVerificationError):
        return "Certificado HTTPS no verificable"
    if isinstance(reason, socket.gaierror):
        return "Sin conexion a internet"
    if isinstance(exc, (socket.timeout, TimeoutError)) or isinstance(reason, socket.timeout):
        return "Tiempo de espera agotado"
    if isinstance(exc, ConnectionResetError):
        return "Conexion interrumpida"
    return "Error de red: " + str(reason)[:50]


def _is_cert_error(exc):
    reason = getattr(exc, "reason", exc)
    return isinstance(reason, ssl.SSLCertVerificationError) or \
        isinstance(exc, ssl.SSLCertVerificationError)


def _safe_name(name):
    name = urllib.parse.unquote(name or "").replace("\\", "/").split("/")[-1].strip().strip(".")
    name = re.sub(r'[\x00-\x1f<>:"|?*]', "_", name)
    return name[:150] or "descarga.bin"


def _name_from(headers, url):
    cd = headers.get("Content-Disposition") or "" if headers is not None else ""
    m = re.search(r"filename\*\s*=\s*[^']*'[^']*'([^;]+)", cd, re.I)
    if m:
        return _safe_name(m.group(1).strip().strip('"'))
    m = re.search(r'filename\s*=\s*"?([^";]+)"?', cd, re.I)
    if m:
        return _safe_name(m.group(1))
    return _safe_name(urllib.parse.urlparse(url).path)


def probe(url):
    """HEAD y despues GET Range 0-0. Devuelve dict con total, ranges, name, etag..."""
    info = {"total": 0, "ranges": False, "name": None, "etag": None,
            "last_modified": None, "ctype": ""}

    def absorb(resp):
        h = resp.headers
        info["name"] = info["name"] or _name_from(h, resp.geturl())
        info["etag"] = info["etag"] or h.get("ETag")
        info["last_modified"] = info["last_modified"] or h.get("Last-Modified")
        info["ctype"] = (h.get("Content-Type") or info["ctype"] or "").lower()

    try:                                              # 1) HEAD (puede fallar: es opcional)
        with _open(url, method="HEAD") as resp:
            cl = resp.headers.get("Content-Length")
            if cl and cl.isdigit():
                info["total"] = int(cl)
            info["ranges"] = "bytes" in (resp.headers.get("Accept-Ranges") or "").lower()
            absorb(resp)
    except urllib.error.HTTPError:
        pass
    except _NET_ERRORS:
        pass                                          # el GET de abajo da el error real
    with _open(url, {"Range": "bytes=0-0"}) as resp:  # 2) GET Range: decide de verdad
        if resp.status == 206:
            m = re.search(r"/(\d+)\s*$", resp.headers.get("Content-Range") or "")
            info["ranges"] = bool(m)
            if m:
                info["total"] = int(m.group(1))
        else:
            info["ranges"] = False
            cl = resp.headers.get("Content-Length")
            if cl and cl.isdigit():
                info["total"] = int(cl)
        absorb(resp)
    return info


# ==============================================================================
# DESCARGA
# ==============================================================================
def _write_all(fh, data):
    view = memoryview(data)
    while view:
        n = fh.write(view)
        view = view[n or 0:]


def _unique_name(folder, name, url):
    """Nombre libre; si ya hay un .meta.json con la misma URL se reutiliza (reanudar)."""
    base, ext = os.path.splitext(name)
    n = 0
    while True:
        cand = name if n == 0 else "%s (%d)%s" % (base, n, ext)
        final = os.path.join(folder, cand)
        meta = final + ".meta.json"
        if os.path.exists(meta):
            try:
                with open(meta, encoding="utf-8") as fh:
                    if json.load(fh).get("url") == url:
                        return cand
            except Exception:
                pass
            n += 1
        elif os.path.exists(final) or os.path.exists(final + ".part"):
            n += 1
        else:
            return cand


class Download:
    def __init__(self, mgr, url, name, folder):
        self.mgr = mgr
        self.url = url
        self.id = "%x%x" % (int(time.time() * 1000) & 0xFFFFFFF, id(self) & 0xFFFF)
        self.dir = folder
        self.total = 0
        self.ranges = False
        self.etag = None
        self.last_modified = None
        self.segs = []
        self.state = PAUSED
        self.error = ""
        self.final = None
        self.notified = False
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.ctrl = None
        self.workers = []
        self.retries = 0
        self.extract = {"state": "idle", "done": 0, "total": 0, "dest": "", "error": ""}
        self._cancelled = False
        self._want_resume = False
        self._downgrade = False
        self._fatal = None
        self._backoff = set()
        self._samples = deque()
        self._set_name(name)

    # -- rutas ---------------------------------------------------------------
    def _set_name(self, name):
        self.name = name
        self.part = os.path.join(self.dir, name + ".part")
        self.meta = os.path.join(self.dir, name + ".meta.json")

    def is_apk(self):
        return self.name.lower().endswith(".apk")

    def is_zip(self):
        return self.name.lower().endswith(".zip")

    # -- control publico -----------------------------------------------------
    def resume(self):
        with self.lock:
            if self.state in (DONE, CANCELLED):
                return
            if self.ctrl is not None and self.ctrl.is_alive():
                if self.state == PAUSING:            # reanudar antes de terminar de pausar
                    self._want_resume = True
                    self.state = RUNNING
                return
            self.error = ""
            self.state = PROBING
            self.stop = threading.Event()
            self.ctrl = threading.Thread(target=self._control, name="dl-" + self.id,
                                         daemon=True)
            self.ctrl.start()

    start = resume

    def pause(self):
        with self.lock:
            if self.state in (PROBING, RUNNING):
                self.state = PAUSING
                self._want_resume = False
                self.stop.set()

    def cancel(self):
        with self.lock:
            self._cancelled = True
            self.state = CANCELLED
            self.stop.set()
            ctrl = self.ctrl

        def cleanup():
            if ctrl is not None and ctrl.is_alive():
                ctrl.join(30)
            for path in (self.part, self.meta, self.meta + ".tmp"):
                try:
                    os.remove(path)
                except OSError:
                    pass
            self.mgr.remove(self)

        threading.Thread(target=cleanup, daemon=True).start()

    # -- numeros en vivo -----------------------------------------------------
    def downloaded(self):
        if self.state == DONE and self.total:
            return self.total
        got = 0
        for seg in list(self.segs):
            top = seg["pos"] if seg["end"] is None else min(seg["pos"], seg["end"] + 1)
            got += max(0, top - seg["start"])
        return got

    def snapshot(self):
        """Datos para la interfaz: porcentaje, MB, MB/s, ETA, estado..."""
        now = time.monotonic()
        done = self.downloaded()
        speed = 0.0
        if self.state == RUNNING:
            smp = self._samples
            if smp and now - smp[-1][0] > 2.0:         # la UI no pedia datos: reiniciar
                smp.clear()
            if not smp or now - smp[-1][0] >= 0.25:
                smp.append((now, done))
            while len(smp) > 2 and now - smp[0][0] > 5.0:
                smp.popleft()
            if len(smp) >= 2 and smp[-1][0] > smp[0][0]:
                speed = max(0.0, (smp[-1][1] - smp[0][1]) / (smp[-1][0] - smp[0][0]))
        else:
            self._samples.clear()
        total = self.total
        eta = None
        if total and speed > 1024:
            eta = max(0.0, (total - done) / speed)
        alive = sum(1 for t in self.workers if t.is_alive())
        return {
            "name": self.name, "state": self.state, "error": self.error,
            "percent": (100.0 * done / total) if total else 0.0,
            "known": bool(total),
            "done_mb": done / 1048576.0, "total_mb": total / 1048576.0,
            "speed_mbs": speed / 1048576.0, "eta": eta,
            "threads": alive if self.state == RUNNING else len(self.segs),
            "ranged": self.ranges, "retrying": bool(self._backoff),
            "path": self.final or self.part,
        }

    # -- metadatos -----------------------------------------------------------
    def save_meta(self):
        data = {"version": VERSION, "url": self.url, "name": self.name,
                "total": self.total, "ranges": self.ranges, "etag": self.etag,
                "last_modified": self.last_modified, "saved_at": time.time(),
                "segs": [dict(s) for s in self.segs]}
        tmp = self.meta + ".tmp"
        try:
            with self.lock:
                with open(tmp, "w", encoding="utf-8") as fh:
                    json.dump(data, fh)
                os.replace(tmp, self.meta)
        except OSError:
            pass

    @classmethod
    def load(cls, mgr, meta_path):
        try:
            with open(meta_path, encoding="utf-8") as fh:
                m = json.load(fh)
            folder = os.path.dirname(meta_path)
            item = cls(mgr, m["url"], _safe_name(m["name"]), folder)
            item.total = int(m.get("total") or 0)
            item.ranges = bool(m.get("ranges"))
            item.etag, item.last_modified = m.get("etag"), m.get("last_modified")
            item.segs = [{"start": int(s["start"]),
                          "end": None if s["end"] is None else int(s["end"]),
                          "pos": int(s["pos"])} for s in m.get("segs", [])]
        except Exception:
            return None
        if not os.path.isfile(item.part):
            try:
                os.remove(meta_path)
            except OSError:
                pass
            return None
        item.state = PAUSED
        return item

    # -- plan de segmentos ---------------------------------------------------
    def _plan(self):
        total = self.total
        if self.ranges and total >= 2 * MIN_SEGMENT:
            n = max(1, min(THREADS, total // MIN_SEGMENT))
            size = total // n
            segs = []
            for i in range(n):
                start = i * size
                end = total - 1 if i == n - 1 else (i + 1) * size - 1
                segs.append({"start": start, "end": end, "pos": start})
            return segs
        if total:
            return [{"start": 0, "end": total - 1, "pos": 0}]
        return [{"start": 0, "end": None, "pos": 0}]

    def _reset_file(self):
        with open(self.part, "wb") as fh:
            if self.total:
                fh.truncate(self.total)

    @staticmethod
    def _seg_done(seg):
        return seg["end"] is not None and seg["pos"] > seg["end"]

    def complete(self):
        return bool(self.segs) and all(self._seg_done(s) for s in self.segs)

    # -- hilo controlador ----------------------------------------------------
    def _fail(self, message):
        with self.lock:
            self.error = message
            self.state = ERROR
        if self.segs:
            self.save_meta()

    def _control(self):
        try:
            while True:
                self._want_resume = False
                self._fatal = None
                self._downgrade = False
                stop = self.stop
                if not self._prepare(stop):
                    if self._want_resume and not self._cancelled:
                        self.stop = threading.Event()
                        continue
                    return
                with self.lock:
                    if self.state in (PROBING, PAUSING):
                        self.state = RUNNING if not stop.is_set() else PAUSING
                workers = [threading.Thread(target=self._worker, args=(i, stop),
                                            name="dl-%s-%d" % (self.id, i), daemon=True)
                           for i in range(len(self.segs))]
                self.workers = workers
                for t in workers:
                    t.start()
                last = time.monotonic()
                while any(t.is_alive() for t in workers):
                    time.sleep(0.2)
                    if time.monotonic() - last >= META_EVERY:
                        self.save_meta()
                        last = time.monotonic()
                with self.lock:
                    if self._cancelled:
                        return
                    if self._downgrade:                     # el servidor ignoro Range
                        self.ranges = False
                        self.segs = self._plan()
                        try:
                            self._reset_file()
                        except OSError as exc:
                            self._fail("Error de disco: %s" % exc)
                            return
                        self.stop = threading.Event()
                        self.state = RUNNING
                        continue
                    if self._fatal:
                        self.error, self.state = self._fatal, ERROR
                        self.save_meta()
                        return
                    if self.complete():
                        self._finalize()
                        return
                    if stop.is_set():
                        self.state = PAUSED
                        self.save_meta()
                        if self._want_resume:
                            self.stop = threading.Event()
                            self.state = PROBING
                            continue
                        return
                    self.error, self.state = "Descarga incompleta", ERROR
                    self.save_meta()
                    return
        except Exception as exc:                            # nunca matar la app
            traceback.print_exc()
            self._fail("Error interno: %s" % str(exc)[:60])

    def _prepare(self, stop):
        """Sondea el servidor y deja listo .part y los segmentos. False si no sigue."""
        with self.lock:
            self.state = PROBING
        resumed = bool(self.segs)
        info, last_exc = None, None
        for attempt in range(4):
            if stop.is_set():
                break
            try:
                info = probe(self.url)
                break
            except urllib.error.HTTPError as exc:
                self._fail("El servidor respondio HTTP %d" % exc.code)
                return False
            except _NET_ERRORS as exc:
                last_exc = exc
                if _is_cert_error(exc):
                    self._fail("Certificado HTTPS no verificable (agrega certifi)")
                    return False
                stop.wait(1.5 * (attempt + 1))
        if stop.is_set():
            with self.lock:
                self.state = PAUSED
            if self.segs:
                self.save_meta()
            return False
        if info is None:
            self._fail(_net_message(last_exc) + " - toca REANUDAR")
            return False
        if "text/html" in info["ctype"] and not resumed and not self.is_apk():
            self._fail("El enlace abre una pagina web, no un archivo directo")
            return False
        try:
            if resumed:
                changed = (info["total"] and self.total and info["total"] != self.total) or \
                    (info["etag"] and self.etag and info["etag"] != self.etag)
                if changed:                                   # el archivo cambio: empezar de cero
                    self.segs = []
                    resumed = False
            if not resumed:
                self.total = info["total"]
                self.ranges = info["ranges"]
                self.etag, self.last_modified = info["etag"], info["last_modified"]
                if info["name"] and not os.path.splitext(self.name)[1] \
                        and os.path.splitext(info["name"])[1]:
                    self._set_name(_unique_name(self.dir, info["name"], self.url))
                self.segs = self._plan()
            elif not info["ranges"] and self.ranges:
                self.ranges = False                           # ya no se puede continuar
                self.segs = self._plan()
                resumed = False
            need = self.total - self.downloaded() if self.total else 0
            try:
                if need and shutil.disk_usage(self.dir).free < need:
                    self._fail("Espacio insuficiente en el telefono")
                    return False
            except OSError:
                pass
            exists = os.path.isfile(self.part)
            size_ok = exists and (not self.total or os.path.getsize(self.part) == self.total)
            if not size_ok:                                   # nada valido en disco
                self.segs = self._plan()
                self._reset_file()
            elif not self.ranges and self.downloaded() > 0:   # sin rangos no se puede seguir
                self.segs = self._plan()
                self._reset_file()
        except OSError as exc:
            self._fail("Error de disco: %s" % exc)
            return False
        self.save_meta()
        return True

    # -- hilos de descarga ---------------------------------------------------
    def _worker(self, idx, stop):
        seg = self.segs[idx]
        fails = 0
        while not stop.is_set() and not self._seg_done(seg):
            got = 0
            try:
                headers = {}
                if self.ranges:
                    end = "" if seg["end"] is None else seg["end"]
                    headers["Range"] = "bytes=%d-%s" % (seg["pos"], end)
                else:
                    seg["pos"] = seg["start"]                 # sin rangos: siempre desde 0
                with _open(self.url, headers) as resp:
                    if self.ranges:
                        if resp.status != 206:
                            raise _RangeRefused()
                        m = re.match(r"\s*bytes\s+(\d+)-",
                                     resp.headers.get("Content-Range") or "")
                        if not m or int(m.group(1)) != seg["pos"]:
                            raise _RangeRefused()
                    elif resp.status != 200:
                        raise _Fatal("Respuesta HTTP %d" % resp.status)
                    got = self._pump(resp, seg, stop)
                if stop.is_set():
                    return
                if seg["end"] is None:                        # tamano desconocido: EOF = fin
                    seg["end"] = seg["pos"] - 1
                    self.total = seg["pos"]
                elif not self._seg_done(seg):
                    raise ConnectionResetError("conexion cerrada antes de tiempo")
                fails = 0
            except _RangeRefused:
                self._downgrade = True
                stop.set()
                return
            except _Fatal as exc:
                self._fatal = self._fatal or str(exc)
                stop.set()
                return
            except urllib.error.HTTPError as exc:
                if exc.code in _RETRY_HTTP:
                    fails = self._retry(fails, got, stop, idx, "HTTP %d" % exc.code)
                elif exc.code == 416:
                    self._fatal = self._fatal or "El archivo cambio en el servidor"
                    stop.set()
                    return
                else:
                    self._fatal = self._fatal or ("El servidor respondio HTTP %d" % exc.code)
                    stop.set()
                    return
            except _NET_ERRORS as exc:
                if _is_cert_error(exc):
                    self._fatal = self._fatal or "Certificado HTTPS no verificable"
                    stop.set()
                    return
                fails = self._retry(fails, got, stop, idx, _net_message(exc))
            except OSError as exc:                            # p. ej. ENETUNREACH
                fails = self._retry(fails, got, stop, idx, str(exc)[:50])
            if self._fatal:
                return

    def _retry(self, fails, got, stop, idx, why):
        fails = 1 if got > 0 else fails + 1
        if fails > MAX_RETRIES:
            self._fatal = self._fatal or ("%s - toca REANUDAR" % why)
            stop.set()
            return fails
        self.retries += 1
        self._backoff.add(idx)
        try:
            stop.wait(min(1.5 ** fails, 10.0))
        finally:
            self._backoff.discard(idx)
        return fails

    def _pump(self, resp, seg, stop):
        got = 0
        try:
            fh = open(self.part, "r+b", buffering=0)
            fh.seek(seg["pos"])
        except OSError as exc:
            raise _Fatal("Error de disco: %s" % exc)
        with fh:
            while not stop.is_set():
                want = CHUNK
                if seg["end"] is not None:
                    want = min(CHUNK, seg["end"] - seg["pos"] + 1)
                    if want <= 0:
                        break
                data = resp.read(want)
                if not data:
                    break
                try:
                    _write_all(fh, data)
                except OSError as exc:
                    raise _Fatal("Error de disco: %s" % exc)
                seg["pos"] += len(data)
                got += len(data)
        return got

    # -- fin -----------------------------------------------------------------
    def _finalize(self):
        try:
            size = os.path.getsize(self.part)
            if self.total and size != self.total:
                self.error, self.state = "Tamano final incorrecto", ERROR
                return
            base, ext = os.path.splitext(self.name)
            final, n = os.path.join(self.dir, self.name), 1
            while os.path.exists(final):
                final = os.path.join(self.dir, "%s (%d)%s" % (base, n, ext))
                n += 1
            os.replace(self.part, final)
            for path in (self.meta, self.meta + ".tmp"):
                try:
                    os.remove(path)
                except OSError:
                    pass
            self.final = final
            self.name = os.path.basename(final)
            self.total = self.total or size
            self.state = DONE
        except OSError as exc:
            self.error, self.state = "Error de disco: %s" % exc, ERROR

    # -- ZIP -----------------------------------------------------------------
    def start_extract(self):
        """Extrae el .zip en Download/Torbox360/Juegos/ (en un hilo)."""
        ex = self.extract
        if self.state != DONE or ex["state"] == "running" or not self.final:
            return False
        ex.update(state="running", done=0, total=0, error="", dest="")

        def work():
            try:
                def progress(done, total):
                    ex["done"], ex["total"] = done, total
                ex["dest"] = extract_zip(self.final, progress=progress)
                ex["state"] = "done"
            except Exception as exc:
                ex["state"], ex["error"] = "error", str(exc)[:70]

        threading.Thread(target=work, name="zip-" + self.id, daemon=True).start()
        return True


def extract_zip(zip_path, dest_root=None, progress=None):
    """Extrae con proteccion contra rutas '../' (zip-slip). Devuelve la carpeta destino.
    Un solo elemento raiz -> directo en Juegos/; si no, en Juegos/<nombre_zip>/."""
    if dest_root is None:
        dest_root = os.path.join(get_download_dir(), GAMES_SUBDIR)
    with zipfile.ZipFile(zip_path) as zf:
        infos = [i for i in zf.infolist() if not i.filename.startswith("__MACOSX/")]
        tops = {i.filename.split("/")[0] for i in infos if i.filename}
        dest = dest_root if len(tops) == 1 else os.path.join(
            dest_root, os.path.splitext(os.path.basename(zip_path))[0])
        os.makedirs(dest, exist_ok=True)
        real = os.path.realpath(dest)
        for k, info in enumerate(infos, 1):
            target = os.path.realpath(os.path.join(dest, info.filename))
            if target != real and not target.startswith(real + os.sep):
                continue                                      # ruta maliciosa: se ignora
            if info.is_dir():
                os.makedirs(target, exist_ok=True)
            else:
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with zf.open(info) as src, open(target, "wb") as out:
                    shutil.copyfileobj(src, out, 1 << 20)
            if progress:
                progress(k, len(infos))
    return dest


# ==============================================================================
# ADMINISTRADOR
# ==============================================================================
class Manager:
    def __init__(self):
        self.items = []
        self.lock = threading.RLock()
        self.notice = ""

    def add(self, url, name=None):
        """Crea (o reanuda) una descarga y la inicia. Lanza ValueError / OSError."""
        url = (url or "").strip()
        if urllib.parse.urlparse(url).scheme not in ("http", "https"):
            raise ValueError("El enlace debe empezar con http:// o https://")
        with self.lock:
            for item in self.items:
                if item.url == url and item.state not in (DONE, CANCELLED):
                    if item.state in (PAUSED, ERROR):
                        item.resume()
                    return item
        self.notice = ""
        request_storage_permissions()
        folder = get_download_dir()
        if ANDROID and not is_public_dir(folder):
            if _sdk() >= 30 and not has_all_files_access():
                request_all_files_access()
                self.notice = ("Sin permiso de archivos: guardo en la carpeta de la app. "
                               "Activa 'Acceso a todos los archivos' para Download/")
            else:
                self.notice = "Guardando en: " + folder
        base = _safe_name(name) if name else _name_from(None, url)
        item = Download(self, url, _unique_name(folder, base, url), folder)
        with self.lock:
            self.items.append(item)
        item.resume()
        return item

    def scan_pending(self):
        """Carga las descargas que quedaron a medias (.meta.json) como PAUSADAS."""
        try:
            folder = get_download_dir()
            names = sorted(os.listdir(folder))
        except OSError:
            return 0
        known = {i.meta for i in self.items}
        added = 0
        for fname in names:
            path = os.path.join(folder, fname)
            if fname.endswith(".meta.json") and path not in known:
                item = Download.load(self, path)
                if item is not None:
                    with self.lock:
                        self.items.append(item)
                    added += 1
        return added

    def remove(self, item):
        with self.lock:
            if item in self.items:
                self.items.remove(item)

    def pause_all(self):
        for item in list(self.items):
            item.pause()

    def active(self):
        return [i for i in self.items if i.state in (PROBING, RUNNING, PAUSING)]


if __name__ == "__main__":                       # python download_manager.py <url> [carpeta]
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    if len(sys.argv) > 2:
        os.environ["TORBOX_DOWNLOAD_DIR"] = sys.argv[2]
    mgr = Manager()
    mgr.scan_pending()
    dl = mgr.add(sys.argv[1])
    try:
        while dl.state not in (DONE, ERROR, CANCELLED):
            s = dl.snapshot()
            eta = "--" if s["eta"] is None else "%ds" % s["eta"]
            print("\r%-11s %5.1f%%  %8.1f/%.1f MB  %5.2f MB/s  ETA %-6s hilos:%d" % (
                s["state"], s["percent"], s["done_mb"], s["total_mb"], s["speed_mbs"],
                eta, s["threads"]), end="", flush=True)
            time.sleep(0.5)
    except KeyboardInterrupt:
        dl.pause()
        time.sleep(1.5)
        print("\nPausado. Vuelve a ejecutar el mismo comando para reanudar.")
    print("\n", dl.state, dl.error or dl.final or "")
