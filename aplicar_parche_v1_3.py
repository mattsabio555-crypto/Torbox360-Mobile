# -*- coding: utf-8 -*-
"""aplicar_parche_v1_3.py - Agrega el gestor de descargas multi-hilo a tutor_store.py.

Uso (en la carpeta del proyecto, junto a tutor_store.py y download_manager.py):

    python aplicar_parche_v1_3.py                 # parchea tutor_store.py + buildozer.spec
    python aplicar_parche_v1_3.py --todos-archivos  # ademas MANAGE_EXTERNAL_STORAGE
    python aplicar_parche_v1_3.py --sin-spec        # no toca buildozer.spec

* Hace copia de seguridad: tutor_store.py.bak_v1_2 y buildozer.spec.bak_v1_3
* Es idempotente: si ya esta aplicado, no hace nada.
* Cada reemplazo exige que el texto original aparezca UNA sola vez; si algo no
  coincide aborta SIN modificar ningun archivo.
* No toca main.py ni torbox360_mobile.py.
"""
from __future__ import annotations

import re
import shutil
import sys
from pathlib import Path

MARK = "# --- v1.3 descargas ---"
HERE = Path(__file__).resolve().parent

# ------------------------------------------------------------------------------
# 1) Imports y version
# ------------------------------------------------------------------------------
IMPORTS_OLD = "import math\nimport os\nimport subprocess\n"
IMPORTS_NEW = "import math\nimport os\nimport re\nimport subprocess\n"

HEADER_OLD = 'import pygame\n\nVERSION = "1.2"\n'
HEADER_NEW = '''import pygame

try:                                  # v1.3: gestor de descargas multi-hilo
    import download_manager as dm
except Exception:                     # la tienda sigue funcionando sin el
    dm = None

VERSION = "1.3"
'''

DOC_OLD = '"""tutor_store.py - TutorStore y mejoras v1.2 para Torbox360 Mobile (Android).'
DOC_NEW = ('"""tutor_store.py - TutorStore y mejoras v1.3 para Torbox360 Mobile (Android).\n\n'
           'v1.3: gestor de descargas multi-hilo integrado (ver download_manager.py).')

# ------------------------------------------------------------------------------
# 2) Tarjeta nueva "Descargar enlace"
# ------------------------------------------------------------------------------
ENTRY_OLD = '''     "colors": ((104, 104, 128), (16, 16, 30))},
]
'''
ENTRY_NEW = '''     "colors": ((104, 104, 128), (16, 16, 30))},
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
'''

ART_OLD = '''_ART = {"wasm": _art_wasm, "itch": _art_itch, "dolphin": _art_dolphin,
        "ps2": _art_ps2, "psp": _art_psp}
'''
ART_NEW = '''def _art_dl(w, h, c1, c2):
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
'''

TILE_STATUS_OLD = '''        if self.installed.get(entry["key"]):
            status, bg = "INSTALADO", accent
'''
TILE_STATUS_NEW = '''        if entry.get("action") == "clipboard":
            status, bg = "MULTI-HILO", (255, 205, 0)
        elif self.installed.get(entry["key"]):
            status, bg = "INSTALADO", accent
'''
TILE_CHIP_OLD = '        self.chip(screen, "ABRIR", _font(14 * s), (rect.right - pad, rect.bottom - pad),'
TILE_CHIP_NEW = ('        self.chip(screen, "DESCARGAR" if entry.get("action") == "clipboard" else "ABRIR",\n'
                 '                  _font(14 * s), (rect.right - pad, rect.bottom - pad),')

# ------------------------------------------------------------------------------
# 3) Ayudas de modulo (antes de la clase Store)
# ------------------------------------------------------------------------------
STORE_ANCHOR = '''# ==============================================================================
# LA TIENDA
# =============================================================================='''

HELPERS = r'''# --- v1.3 descargas ---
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


''' + STORE_ANCHOR

# ------------------------------------------------------------------------------
# 4) Clase Store: estado, eventos, dibujo
# ------------------------------------------------------------------------------
INIT_OLD = '''        self.running = True
        self.installed = {}
        self.refresh_installed()
'''
INIT_NEW = '''        self.running = True
        self.installed = {}
        self.dl_open = False            # v1.3: panel de descargas
        self.dl_index = 0
        self.dl_cancel = None           # (id, hasta) = "toca de nuevo para cancelar"
        self._dl_live = set()           # descargas vistas en curso (sonido/instalar)
        self._veil = None
        _manager()
        self.refresh_installed()
'''

OPEN_OLD = '''        entry = ENTRIES[index % len(ENTRIES)]
        try:
            message = launch_entry(entry)
'''
OPEN_NEW = '''        entry = ENTRIES[index % len(ENTRIES)]
        if entry.get("action") == "clipboard":          # v1.3
            self.start_from_clipboard()
            return
        if entry.get("download") and not self.installed.get(entry["key"]):
            self.start_download(entry["download"])
            return
        try:
            message = launch_entry(entry)
'''

HANDLE_OLD = '''    def handle(self, event):
        kind = event.type
        if kind == pygame.QUIT:
'''
HANDLE_NEW = '''    def handle(self, event):
        if self.dl_handle(event):                       # v1.3: panel de descargas abierto
            return
        kind = event.type
        if kind == pygame.QUIT:
'''

MOVE_OLD = '''    def on_move(self, pos):
        press = self.press
'''
MOVE_NEW = '''    def on_move(self, pos):
        if self.dl_open:                                # v1.3: no hacer scroll detras del panel
            return
        press = self.press
'''

TAP_OLD = '''                elif action == "open":
                    self.open_entry(arg)
                return
'''
TAP_NEW = '''                elif action == "open":
                    self.open_entry(arg)
                elif action.startswith("dl_"):
                    self.dl_action(action, arg)
                return
'''

UPDATE_OLD = '''    def update(self, dt):
        if self.press is not None and self.press["mode"] == "y":
            return
'''
UPDATE_NEW = '''    def update(self, dt):
        self.dl_update()
        if self.press is not None and self.press["mode"] == "y":
            return
'''

DRAW_OLD = '''        self.draw_floating(screen, s, accent)
        self.draw_toast(screen, s, accent)
'''
DRAW_NEW = '''        self.draw_floating(screen, s, accent)
        self.draw_downloads(screen, s, accent)
        self.draw_toast(screen, s, accent)
'''

PANEL_ANCHOR = '    def panel(self, screen, rect, fill, border, radius, s):\n'

METHODS = r'''    # -- descargas v1.3 -----------------------------------------------------------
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

''' + PANEL_ANCHOR

# ------------------------------------------------------------------------------
# lista de reemplazos sobre tutor_store.py
# ------------------------------------------------------------------------------
STORE_EDITS = [
    ("docstring", DOC_OLD, DOC_NEW),
    ("imports", IMPORTS_OLD, IMPORTS_NEW),
    ("encabezado", HEADER_OLD, HEADER_NEW),
    ("tarjeta Descargar enlace", ENTRY_OLD, ENTRY_NEW),
    ("arte de la tarjeta", ART_OLD, ART_NEW),
    ("ayudas de descargas", STORE_ANCHOR, HELPERS),
    ("Store.__init__", INIT_OLD, INIT_NEW),
    ("open_entry", OPEN_OLD, OPEN_NEW),
    ("handle", HANDLE_OLD, HANDLE_NEW),
    ("on_move", MOVE_OLD, MOVE_NEW),
    ("tap", TAP_OLD, TAP_NEW),
    ("update", UPDATE_OLD, UPDATE_NEW),
    ("draw", DRAW_OLD, DRAW_NEW),
    ("draw_tile estado", TILE_STATUS_OLD, TILE_STATUS_NEW),
    ("draw_tile boton", TILE_CHIP_OLD, TILE_CHIP_NEW),
    ("metodos de descargas", PANEL_ANCHOR, METHODS),
]


def _read(path):
    raw = path.read_bytes().decode("utf-8")
    crlf = "\r\n" in raw
    return raw.replace("\r\n", "\n"), crlf


def _write(path, text, crlf):
    if crlf:
        text = text.replace("\n", "\r\n")
    path.write_bytes(text.encode("utf-8"))


def patch_store(path):
    text, crlf = _read(path)
    if MARK in text:
        print("tutor_store.py: ya tiene el parche v1.3 (sin cambios)")
        return False
    for label, old, new in STORE_EDITS:
        found = text.count(old)
        if found != 1:
            sys.exit("ERROR: '%s' aparece %d veces en tutor_store.py (se esperaba 1).\n"
                     "No se modifico nada. Tu tutor_store.py difiere del de v1.2." % (label, found))
        text = text.replace(old, new, 1)
    shutil.copy2(path, path.with_name(path.name + ".bak_v1_2"))
    _write(path, text, crlf)
    print("tutor_store.py: parcheado (copia: %s.bak_v1_2)" % path.name)
    return True


def patch_spec(path, todos_archivos):
    text, crlf = _read(path)
    match = re.search(r"^(android\.permissions\s*=\s*)(.*)$", text, re.M)
    if not match:
        print("buildozer.spec: no encontre 'android.permissions'; agregalo a mano")
        return False
    perms = [p.strip() for p in match.group(2).split(",") if p.strip()]
    wanted = ["REQUEST_INSTALL_PACKAGES"] + (["MANAGE_EXTERNAL_STORAGE"] if todos_archivos else [])
    missing = [p for p in wanted if p not in perms]
    if not missing:
        print("buildozer.spec: permisos ya presentes")
        return False
    shutil.copy2(path, path.with_name(path.name + ".bak_v1_3"))
    text = text[:match.start(2)] + ",".join(perms + missing) + text[match.end(2):]
    _write(path, text, crlf)
    print("buildozer.spec: agregado " + ", ".join(missing))
    return True


def main(argv):
    folder = HERE
    store = folder / "tutor_store.py"
    if not store.is_file():
        sys.exit("No encuentro tutor_store.py en " + str(folder))
    if not (folder / "download_manager.py").is_file():
        sys.exit("Falta download_manager.py junto a tutor_store.py")
    patch_store(store)
    spec = folder / "buildozer.spec"
    if "--sin-spec" not in argv and spec.is_file():
        patch_spec(spec, "--todos-archivos" in argv)
    print("Listo. Compila con buildozer como siempre (download_manager.py ya entra por .py).")


if __name__ == "__main__":
    main(sys.argv[1:])
