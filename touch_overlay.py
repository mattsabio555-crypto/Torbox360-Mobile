# -*- coding: utf-8 -*-
"""touch_overlay.py v1.7 - Tactil, escalado y compatibilidad Android para Torbox360 Mobile.

v1.7: boton flotante (abajo a la derecha) y combo de mando (L3+R3 o Select+Start)
para ocultar / mostrar los controles tactiles virtuales (Volver / Musica). Al ocultarlos
queda solo un indicador minimo para restaurarlos. El estado se recuerda entre sesiones.

No modifica el diseno: se engancha a las funciones de torbox360.py en tiempo de
ejecucion. Los toques se traducen a las mismas teclas / botones que ya entiende
el launcher, asi que sonidos, logros y logica son los originales.

Uso (justo antes de llamar a main()):

    import touch_overlay
    touch_overlay.install(globals())

Variables de entorno opcionales:
    TORBOX_MOVIL=1             probar en PC el escalado de celular
    TORBOX_VENTANA=1280x590    tamano de la ventana en esa prueba

Escalado (v1.1): todo se dibuja en un lienzo virtual HD de 1280x720 y se
escala con smoothscale a la resolucion fisica. En pantallas mas anchas que
16:9 (p. ej. 2400x1080 = 20:9) el lienzo se ensancha (1600x720) en vez de
deformarse, y los toques se convierten de pantalla fisica a lienzo.
"""
from __future__ import annotations

import inspect
import os
import subprocess
import sys
import time

import pygame

# -- Ajustes rapidos ----------------------------------------------------------
BOTON_MUSICA = True      # boton discreto "MUSICA >>" abajo a la derecha
BOTON_VOLVER = True      # boton "< Volver (B)" abajo a la izquierda en submenus
BOTON_CONTROLES = True   # boton flotante para ocultar / mostrar los controles tactiles
# Combos de mando (indices de boton SDL). Se pueden cambiar sin tocar el codigo con la
# variable de entorno TORBOX_COMBO, por ejemplo "8,9;6,7"  (combos separados por ;).
COMBOS_MANDO = ((9, 10), (6, 7))      # L3+R3  y  Select+Start
ALTO_LOGICO = 720        # lienzo virtual HD 16:9 (1280x720)
ANCHO_LOGICO = 1280

ANDROID = (
    hasattr(sys, "getandroidapilevel")
    or "ANDROID_ARGUMENT" in os.environ
    or "ANDROID_ROOT" in os.environ
)
SIMULAR = os.environ.get("TORBOX_MOVIL") == "1"
WINDOWS = os.name == "nt"

# Capas que reciben toques (los avisos flotantes no bloquean lo de abajo).
CAPAS = {
    "draw_dashboard", "draw_game_gallery", "draw_settings", "draw_picker",
    "draw_textinput", "draw_wifi", "draw_confirm", "draw_notice",
    "draw_quick_guide", "draw_onboarding",
}
CON_VOLVER = CAPAS - {"draw_dashboard", "draw_onboarding"}


def logical_size(real_w, real_h):
    """Superficie logica con la misma proporcion que la pantalla (sin franjas)."""
    aspect = real_w / max(1, real_h)
    if aspect < 1.0:                     # vertical: 1280x720 centrado
        return ANCHO_LOGICO, ALTO_LOGICO
    if aspect >= ANCHO_LOGICO / ALTO_LOGICO:
        return int(round(ALTO_LOGICO * aspect)), ALTO_LOGICO
    return ANCHO_LOGICO, int(round(ANCHO_LOGICO / aspect))


def viewport(logical, real):
    """(factor, x, y, ancho, alto) del dibujo escalado dentro de la ventana."""
    lw, lh = logical
    rw, rh = real
    factor = min(rw / lw, rh / lh)
    w, h = max(1, int(round(lw * factor))), max(1, int(round(lh * factor)))
    return factor, (rw - w) // 2, (rh - h) // 2, w, h


def _dedupe(rects):
    out = []
    for rect in rects:
        if not out or out[-1] != rect:
            out.append(rect)
    return out


def _hit(rects, pos, grow=4):
    for index, rect in enumerate(rects):
        if rect.inflate(grow, grow).collidepoint(pos):
            return index
    return None


def _combos_desde_entorno():
    raw = os.environ.get("TORBOX_COMBO", "").strip()
    if not raw:
        return COMBOS_MANDO
    combos = []
    try:
        for part in raw.split(";"):
            nums = tuple(int(x) for x in part.split(",") if x.strip())
            if len(nums) >= 2:
                combos.append(nums)
    except ValueError:
        return COMBOS_MANDO
    return tuple(combos) or COMBOS_MANDO


class TouchOverlay:
    def __init__(self, g):
        self.g = g                  # globals() de torbox360
        self.virtual = None         # superficie logica (solo en modo escalado)
        self.scaled = ANDROID or SIMULAR
        self.pending = []           # capas del fotograma que se esta dibujando
        self.layers = []            # capas del ultimo fotograma mostrado
        self.capture = None         # rectangulos de la funcion en curso
        self.cards = None
        self.scale = 1.0
        self.back_rect = None
        self.music_rect = None
        self.drag = None
        # v1.7: ocultar / mostrar controles tactiles + modo "crudo" para pantallas modales
        self.toggle_rect = None
        self.controls_hidden = self._load_hidden()
        self.combos = _combos_desde_entorno()
        self._pad_down = set()
        self._fired = set()
        self._swallow = set()
        self.modal_raw = False      # torbox_emulators_mobile lo activa en su bucle propio
        self._modal_last = None

    # ======================================================================
    # PANTALLA Y ESCALADO
    # ======================================================================
    def patch_display(self):
        self._set_mode = pygame.display.set_mode
        self._flip = pygame.display.flip
        self._get = pygame.event.get
        pygame.display.set_mode = self.set_mode
        pygame.display.flip = self.flip
        pygame.event.get = self.get_events

    def set_mode(self, size=(0, 0), flags=0, *args, **kwargs):
        if not self.scaled:
            return self._set_mode(size, flags, *args, **kwargs)
        if ANDROID:
            real = self._set_mode((0, 0), pygame.FULLSCREEN)
            try:
                pygame.key.stop_text_input()    # usas tu propio teclado virtual
            except Exception:
                pass
        else:
            text = os.environ.get("TORBOX_VENTANA", "1280x590")
            try:
                win = tuple(int(v) for v in text.lower().split("x"))[:2]
                real = self._set_mode(win, pygame.RESIZABLE)
            except Exception:
                real = self._set_mode((1280, 590), pygame.RESIZABLE)
        surface = pygame.Surface(logical_size(*real.get_size()), 0, 32)
        try:
            surface = surface.convert()
        except Exception:
            pass
        self.virtual = surface
        return surface

    def flip(self):
        self.layers, self.pending = self.pending, []
        target = self.virtual if self.virtual is not None else pygame.display.get_surface()
        if target is not None:
            self.draw_buttons(target)
        if self.virtual is not None:
            real = pygame.display.get_surface()
            _f, x, y, w, h = viewport(self.virtual.get_size(), real.get_size())
            if (w, h) == self.virtual.get_size():
                image = self.virtual
            elif not (x or y) and (w, h) == real.get_size():
                # Pantalla completa sin franjas: smoothscale directo a la
                # superficie fisica (sin crear ni copiar una imagen intermedia).
                try:
                    pygame.transform.smoothscale(self.virtual, (w, h), real)
                    return self._flip()
                except (ValueError, pygame.error):
                    image = pygame.transform.scale(self.virtual, (w, h))
            else:
                try:
                    image = pygame.transform.smoothscale(self.virtual, (w, h))
                except (ValueError, pygame.error):
                    image = pygame.transform.scale(self.virtual, (w, h))
            if x or y:
                real.fill((0, 0, 0))
            real.blit(image, (x, y))
        return self._flip()

    def to_logical(self, x, y):
        """Pixel de la ventana real -> pixel de tu interfaz."""
        if self.virtual is None:
            return int(x), int(y)
        real = pygame.display.get_surface().get_size()
        factor, ox, oy, _w, _h = viewport(self.virtual.get_size(), real)
        return int((x - ox) / factor), int((y - oy) / factor)

    # ======================================================================
    # BOTONES FLOTANTES
    # ======================================================================
    def top_layer(self):
        for layer in reversed(self.layers):
            if layer[0] in CAPAS:
                return layer
        return None

    def draw_buttons(self, surface):
        self.back_rect = self.music_rect = self.toggle_rect = None
        layer = None
        for item in reversed(self.layers):
            if item[0] in CAPAS:
                layer = item
                break
        if layer is None:
            return
        name, args = layer[0], layer[1]
        s = self.scale
        width, height = surface.get_size()
        if BOTON_CONTROLES:
            self.toggle_rect = self.draw_toggle(surface, width, height)
        if self.controls_hidden:
            return                      # solo queda el indicador minimo
        if BOTON_VOLVER and name in CON_VOLVER:
            x = int(18 * s)
            guide = args.get("guide")
            if name == "draw_quick_guide" and guide.get("page") not in self.g["GUIDE_PAGES"]:
                # La guia rapida ocupa la izquierda: el boton va a su lado.
                x = int(14 * s) + min(int(470 * s), width - int(28 * s)) + int(14 * s)
            self.back_rect = self.button(surface, "<  Volver (B)", x, height - int(14 * s))
        elif BOTON_MUSICA and name == "draw_dashboard":
            right = width - int(45 * s)
            if self.toggle_rect is not None:          # no pisar el boton de controles
                right = self.toggle_rect.left - int(10 * s)
            self.music_rect = self.button(
                surface, "MUSICA  >>", right, height - int(14 * s), right=True)

    # ======================================================================
    # v1.7: OCULTAR / MOSTRAR CONTROLES TACTILES
    # ======================================================================
    def _state_file(self):
        base = self.g.get("DATA_DIR")
        return os.path.join(str(base), "touch_overlay_state.json") if base else None

    def _load_hidden(self):
        path = self._state_file()
        if not path:
            return False
        try:
            import json
            with open(path, "r", encoding="utf-8") as fh:
                return bool(json.load(fh).get("controls_hidden", False))
        except Exception:
            return False

    def set_controls_hidden(self, hidden):
        self.controls_hidden = bool(hidden)
        if self.controls_hidden:
            self.back_rect = self.music_rect = None
        path = self._state_file()
        if path:
            try:
                import json
                with open(path, "w", encoding="utf-8") as fh:
                    json.dump({"controls_hidden": self.controls_hidden}, fh)
            except Exception:
                pass

    def draw_toggle(self, surface, width, height):
        """Indicador / boton flotante abajo a la derecha. Devuelve su rect."""
        g, s = self.g, self.scale
        side = max(46, min(int(42 * s), 84))
        rect = pygame.Rect(0, 0, side, side)
        margin = max(8, int(10 * s))
        rect.bottomright = (width - margin, height - margin)
        hidden = self.controls_hidden
        tile = pygame.Surface(rect.size, pygame.SRCALPHA)
        radius = max(8, side // 4)
        surf_c = tuple(g["SURFACE"])[:3]
        green = tuple(g["GREEN"])[:3]
        ink = tuple(g["WHITE"])[:3] + (140 if hidden else 255,)
        pygame.draw.rect(tile, surf_c + (90 if hidden else 235,), tile.get_rect(), border_radius=radius)
        pygame.draw.rect(tile, green + (80 if hidden else 255,), tile.get_rect(),
                         width=max(2, side // 22), border_radius=radius)
        cx, cy = side // 2, side // 2
        body = pygame.Rect(0, 0, int(side * 0.64), int(side * 0.38))
        body.center = (cx, cy)
        thick = max(2, side // 24)
        pygame.draw.rect(tile, ink, body, width=thick, border_radius=body.height // 2)
        arm = int(side * 0.07)
        lx = body.left + int(body.width * 0.26)
        pygame.draw.line(tile, ink, (lx - arm, cy), (lx + arm, cy), thick)
        pygame.draw.line(tile, ink, (lx, cy - arm), (lx, cy + arm), thick)
        rx = body.right - int(body.width * 0.26)
        pygame.draw.circle(tile, ink, (rx - arm, cy), max(2, side // 20))
        pygame.draw.circle(tile, ink, (rx + arm, cy - arm // 2), max(2, side // 20))
        if hidden:                       # barra: los controles tactiles estan ocultos
            pygame.draw.line(tile, ink, (int(side * 0.18), int(side * 0.82)),
                             (int(side * 0.82), int(side * 0.18)), thick + 1)
        surface.blit(tile, rect.topleft)
        return rect

    def track_combo(self, event):
        """Detecta el combo de mando. True = el evento se consume (no llega al launcher)."""
        button = getattr(event, "button", None)
        if event.type == pygame.JOYBUTTONUP:
            self._pad_down.discard(button)
            for combo in list(self._fired):
                if button in combo:
                    self._fired.discard(combo)
            if button in self._swallow:
                self._swallow.discard(button)
                return True
            return False
        self._pad_down.add(button)
        for combo in self.combos:
            if button in combo and combo not in self._fired and all(b in self._pad_down for b in combo):
                self._fired.add(combo)
                self._swallow.add(button)
                self.set_controls_hidden(not self.controls_hidden)
                return True
        return False

    def _modal_translate(self, event):
        """En pantallas modales propias el toque se entrega como raton logico (pos, rel)."""
        kind = event.type
        if kind in (pygame.FINGERDOWN, pygame.FINGERMOTION, pygame.FINGERUP):
            real = pygame.display.get_surface()
            if real is None:
                return []
            w, h = real.get_size()
            pos = self.to_logical(event.x * w, event.y * h)
            last = self._modal_last or pos
            rel = (pos[0] - last[0], pos[1] - last[1])
            if kind == pygame.FINGERDOWN:
                self._modal_last = pos
                return [pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=pos, button=1)]
            if kind == pygame.FINGERMOTION:
                self._modal_last = pos
                return [pygame.event.Event(pygame.MOUSEMOTION, pos=pos, rel=rel, buttons=(1, 0, 0))]
            self._modal_last = None
            return [pygame.event.Event(pygame.MOUSEBUTTONUP, pos=pos, button=1)]
        if kind in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP, pygame.MOUSEMOTION):
            if getattr(event, "touch", False):
                return []                # copia del toque: ya llego como FINGER*
            data = dict(event.dict)
            data["pos"] = self.to_logical(*event.pos)
            return [pygame.event.Event(kind, data)]
        return None

    def button(self, surface, text, x, bottom, right=False):
        # v1.2: botones grandes para el pulgar (mismas coordenadas logicas).
        g, s = self.g, self.scale
        font = g["make_fonts"](s)["notice_body"]
        label = font.render(text, True, g["WHITE"])
        rect = pygame.Rect(0, 0, label.get_width() + max(36, int(40 * s)),
                           max(64, min(int(58 * s), 104)))
        rect.bottom = bottom
        if right:
            rect.right = x
        else:
            rect.left = x
        radius = max(8, int(14 * s))
        self._rounded(surface, g["SURFACE"], rect, radius)
        self._rounded(surface, g["GREEN"], rect, radius, max(2, int(3 * s)))
        surface.blit(label, label.get_rect(center=rect.center))
        return rect

    # ======================================================================
    # CAPTURA DE LA GEOMETRIA REAL (no se duplica tu diseno)
    # ======================================================================
    def patch_drawing(self):
        g = self.g
        self._rounded = g["rounded_rect"]
        cover = g["draw_cover_card"]

        def rounded_rect(surface, color, rect, *args, **kwargs):
            if self.capture is not None:
                self.capture.append((surface, pygame.Rect(rect)))
            return self._rounded(surface, color, rect, *args, **kwargs)

        def draw_cover_card(surface, rect, *args, **kwargs):
            if self.cards is not None:
                self.cards.append((pygame.Rect(rect), kwargs.get("seed", 0)))
            return cover(surface, rect, *args, **kwargs)

        g["rounded_rect"] = rounded_rect
        g["draw_cover_card"] = draw_cover_card
        for name in CAPAS | {"draw_music_toast"}:
            g[name] = self.wrap(name, g[name])

    def wrap(self, name, original):
        signature = inspect.signature(original)

        def wrapper(*args, **kwargs):
            bound = signature.bind(*args, **kwargs)
            bound.apply_defaults()
            data = dict(bound.arguments)
            self.scale = data.get("scale", self.scale)
            previous = self.capture, self.cards
            self.capture, self.cards = [], []
            real_rect = pygame.draw.rect
            if name == "draw_quick_guide":
                # La guia dibuja sus filas con pygame.draw.rect sobre un panel.
                def spy(surface, color, rect, *a, **k):
                    self.capture.append((surface, pygame.Rect(rect)))
                    return real_rect(surface, color, rect, *a, **k)
                pygame.draw.rect = spy
            try:
                result = original(*args, **kwargs)
                self.pending.append((name, data, self.capture, self.cards))
                return result
            finally:
                pygame.draw.rect = real_rect
                self.capture, self.cards = previous

        return wrapper

    # ======================================================================
    # EVENTOS
    # ======================================================================
    @staticmethod
    def key(code):
        return pygame.event.Event(pygame.KEYDOWN, key=code, mod=0, unicode="", scancode=0)

    def keys(self, code, count=1):
        return [self.key(code) for _ in range(count)]

    def steps(self, delta, negative, positive):
        return self.keys(positive if delta > 0 else negative, abs(delta))

    @staticmethod
    def pad_a():
        """Boton A del mando: pulsar y soltar."""
        return [pygame.event.Event(kind, button=0, joy=0, instance_id=0)
                for kind in (pygame.JOYBUTTONDOWN, pygame.JOYBUTTONUP)]

    def get_events(self, *args, **kwargs):
        out = []
        for event in self._get(*args, **kwargs):
            out.extend(self.translate(event))
        return out

    def translate(self, event):
        kind = event.type
        if self.modal_raw:
            out = self._modal_translate(event)
            if out is not None:
                return out
        if kind in (pygame.JOYBUTTONDOWN, pygame.JOYBUTTONUP) and self.track_combo(event):
            return []
        if kind in (pygame.FINGERDOWN, pygame.FINGERMOTION, pygame.FINGERUP):
            real = pygame.display.get_surface()
            if real is None:
                return []
            w, h = real.get_size()
            pos = self.to_logical(event.x * w, event.y * h)
            finger = ("finger", getattr(event, "finger_id", 0))
            if kind == pygame.FINGERDOWN:
                return self.press(finger, pos)
            if kind == pygame.FINGERMOTION:
                return self.move(finger, pos)
            return self.release(finger, pos)

        if kind in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP, pygame.MOUSEMOTION):
            if getattr(event, "touch", False):
                return []               # copia del toque: ya llega como FINGER*
            pos = self.to_logical(*event.pos)
            if kind == pygame.MOUSEMOTION:
                if self.drag and self.drag["id"] == "mouse":
                    if event.buttons[0]:
                        return self.move("mouse", pos)
                    self.drag = None
                return [pygame.event.Event(kind, dict(event.dict, pos=pos))]
            if event.button == 1:
                if kind == pygame.MOUSEBUTTONDOWN:
                    return self.press("mouse", pos)
                return self.release("mouse", pos)
            return [pygame.event.Event(kind, dict(event.dict, pos=pos))]

        if kind == pygame.KEYDOWN and event.key == getattr(pygame, "K_AC_BACK", None):
            return [self.key(pygame.K_ESCAPE)]          # boton Atras de Android

        if ANDROID:
            self.background(kind)
        return [event]

    def background(self, kind):
        """Pausa la musica cuando la app pasa a segundo plano en Android."""
        try:
            if kind == getattr(pygame, "APP_WILLENTERBACKGROUND", -1):
                pygame.mixer.pause()
                pygame.mixer.music.pause()
            elif kind == getattr(pygame, "APP_DIDENTERFOREGROUND", -1):
                pygame.mixer.unpause()
                pygame.mixer.music.unpause()
        except Exception:
            pass

    # -- gestos --------------------------------------------------------------
    def press(self, pointer, pos):
        if self.drag and self.drag["id"] != pointer \
                and time.monotonic() - self.drag["time"] < 2.0:
            return []                   # segundo dedo: se ignora
        self.drag = {"id": pointer, "start": pos, "anchor": pos, "axis": None,
                     "time": time.monotonic()}
        return []

    def move(self, pointer, pos):
        drag = self.drag
        if not drag or drag["id"] != pointer:
            return []
        drag["time"] = time.monotonic()
        dx, dy = pos[0] - drag["start"][0], pos[1] - drag["start"][1]
        if drag["axis"] is None:
            if max(abs(dx), abs(dy)) < max(18, 26 * self.scale):
                return []
            drag["axis"] = "x" if abs(dx) >= abs(dy) else "y"
            drag["count"] = 0
        axis = 0 if drag["axis"] == "x" else 1
        step = max(50.0, (110 if axis == 0 else 60) * self.scale)
        out = []
        while abs(pos[axis] - drag["anchor"][axis]) >= step:
            sign = 1 if pos[axis] > drag["anchor"][axis] else -1
            anchor = list(drag["anchor"])
            anchor[axis] += sign * step
            drag["anchor"] = tuple(anchor)
            out.extend(self.swipe(drag, sign))
        return out

    def release(self, pointer, pos):
        drag = self.drag
        if not drag or drag["id"] != pointer:
            return []
        out = self.move(pointer, pos)
        self.drag = None
        if drag["axis"] is None:
            out.extend(self.tap(pos))
        elif drag["count"] == 0:
            # Deslizamiento corto y rapido: cuenta como un paso.
            axis = 0 if drag["axis"] == "x" else 1
            delta = pos[axis] - drag["start"][axis]
            if abs(delta) >= 40 * self.scale:
                out.extend(self.swipe(drag, 1 if delta > 0 else -1))
        if pointer == "mouse" and out:
            # Mantiene visible el cursor en PC despues de las teclas simuladas.
            out.append(pygame.event.Event(
                pygame.MOUSEMOTION, pos=(-1, -1), rel=(0, 0), buttons=(0, 0, 0)))
        return out

    def swipe(self, drag, sign):
        """sign: +1 = el dedo va a la derecha / abajo."""
        layer = self.top_layer()
        if layer is None:
            return []
        name, args = layer[0], layer[1]
        horizontal = drag["axis"] == "x"
        forward = sign < 0              # arrastrar a la izquierda = siguiente
        first = drag["count"] == 0
        drag["count"] += 1
        lr = pygame.K_RIGHT if forward else pygame.K_LEFT
        ud = pygame.K_DOWN if forward else pygame.K_UP
        if name == "draw_dashboard" and horizontal:
            return self.focus(args, "carousel") + [self.key(lr)]
        if name == "draw_game_gallery" and horizontal and first:
            return self.keys(ud, 2)     # pagina de 8 = dos filas
        if name == "draw_settings":
            if horizontal:              # el arrastre ajusta como un deslizador
                return [self.key(pygame.K_RIGHT if sign > 0 else pygame.K_LEFT)]
            return [self.key(ud)]
        if name in ("draw_picker", "draw_confirm") and not horizontal:
            return [self.key(ud)]
        if name == "draw_quick_guide":
            presentation = args["guide"].get("page") in self.g["GUIDE_PAGES"]
            if presentation and horizontal and first:
                return [self.key(lr)]
            if not presentation and not horizontal:
                return [self.key(ud)]
        if name == "draw_wifi" and not horizontal:
            return [pygame.event.Event(
                pygame.MOUSEWHEEL, x=0, y=sign, flipped=False, touch=False)]
        return []

    # -- toques ----------------------------------------------------------------
    def tap(self, pos):
        layer = self.top_layer()
        if layer is None:               # intro: cualquier toque la salta
            return [pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=pos, button=1)]
        if self.toggle_rect and self.toggle_rect.inflate(12, 12).collidepoint(pos):
            self.set_controls_hidden(not self.controls_hidden)
            return []
        if self.back_rect and self.back_rect.inflate(12, 12).collidepoint(pos):
            return [self.key(pygame.K_ESCAPE)]
        name, args, captured, cards = layer
        screen = args.get("screen")
        rects = _dedupe([r for surf, r in captured if surf is screen])
        handler = getattr(self, "tap_" + name[5:])
        return handler(pos, args, rects, cards, captured)

    def focus(self, args, area):
        order = ("top", "carousel", "bottom")
        delta = order.index(area) - order.index(args["focus_area"])
        args["focus_area"] = area
        return self.steps(delta, pygame.K_UP, pygame.K_DOWN)

    def tap_dashboard(self, pos, args, rects, cards, captured):
        g, scale = self.g, args["scale"]
        width, height = args["screen"].get_size()
        if self.music_rect and self.music_rect.inflate(12, 12).collidepoint(pos):
            return [self.key(pygame.K_TAB)]
        for item in self.layers:        # aviso "Reproduciendo": tocarlo salta
            if item[0] == "draw_music_toast" and item[2] and item[2][0][1].collidepoint(pos):
                return [self.key(pygame.K_TAB)]

        # Barra superior (engranaje, inicio, guia...) y Wi-Fi.
        buttons = []
        cy = int(28 * scale) + int(19 * scale)
        count = len(g["TOP_BUTTONS"])
        for index in range(count):
            cx = width // 2 - int((count - 1) * 25 * scale) + index * int(50 * scale)
            side = int(50 * scale)
            buttons.append(pygame.Rect(cx - side // 2, cy - side // 2, side, side))
        buttons.append(g["hud_wifi_rect"](width, args["fonts"], scale).inflate(8, 16))
        index = _hit(buttons, pos, 0)
        if index is not None:
            delta = index - args["top_index"]
            return (self.focus(args, "top")
                    + self.steps(delta, pygame.K_LEFT, pygame.K_RIGHT)
                    + [self.key(pygame.K_RETURN)])

        bottom_y = int(height * 0.65)
        carousel = [r for r, _ in cards if r.top < bottom_y]
        bottom = [r for r, _ in cards if r.top >= bottom_y]
        index = _hit(carousel, pos, 0)
        if index is not None:
            out = self.focus(args, "carousel")
            if index == 0:              # tarjeta central/seleccionada: abrir
                return out + [self.key(pygame.K_RETURN)]
            return out + self.keys(pygame.K_RIGHT, index)
        index = _hit(bottom, pos, 0)
        if index is not None:           # 1er toque selecciona, 2do abre
            if args["focus_area"] == "bottom" and args["bottom_index"] == index:
                return [self.key(pygame.K_RETURN)]
            delta = index - args["bottom_index"]
            return self.focus(args, "bottom") + self.steps(delta, pygame.K_LEFT, pygame.K_RIGHT)
        return []

    def tap_game_gallery(self, pos, args, rects, cards, captured):
        index = _hit([r for r, _ in cards], pos, 0)
        if index is None:
            return []
        target, current = cards[index][1], args["selected_index"]
        delta = target - current
        if delta == 0:
            return [self.key(pygame.K_RETURN)]
        sign = 1 if delta > 0 else -1
        rows, cols = divmod(abs(delta), 4)
        return (self.keys(pygame.K_DOWN if sign > 0 else pygame.K_UP, rows)
                + self.keys(pygame.K_RIGHT if sign > 0 else pygame.K_LEFT, cols))

    def tap_settings(self, pos, args, rects, cards, captured):
        rows, current = args["rows"], args["selected"]
        areas = rects[1:]
        index = _hit(areas, pos)
        if index is None or index >= len(rows) or rows[index][2] is None:
            return []
        _label, value, action, adjustable = rows[index]
        # Moverse solo cuenta las filas seleccionables (igual que el mando).
        low, high = sorted((current, index))
        moves = sum(1 for i in range(low + 1, high + 1) if rows[i][2] is not None)
        out = self.steps(moves if index > current else -moves, pygame.K_UP, pygame.K_DOWN)
        if adjustable:
            s = args["scale"]
            text_w = args["fonts"]["notice_body"].size(f"<  {value}  >")[0]
            zone = max(text_w + int(40 * s), int(160 * s))
            left = areas[index].right - zone
            if pos[0] >= left:          # "<" disminuye, ">" aumenta
                code = pygame.K_LEFT if pos[0] < left + zone // 2 else pygame.K_RIGHT
                return out + [self.key(code)]
        return out + [self.key(pygame.K_RETURN)]

    def tap_confirm(self, pos, args, rects, cards, captured):
        index = _hit(rects[1:], pos)
        if index is None:
            return []
        args["confirm"]["index"] = index
        return [self.key(pygame.K_RETURN)]

    def tap_notice(self, pos, args, rects, cards, captured):
        return [self.key(pygame.K_RETURN)]

    def tap_picker(self, pos, args, rects, cards, captured):
        index = _hit(rects[1:], pos)
        picker = args["pk"]
        if index is None or picker["scroll"] + index >= len(picker["entries"]):
            return []
        picker["index"] = picker["scroll"] + index
        return [self.key(pygame.K_RETURN)]

    def _key_position(self, index):
        columns = [len(row) for row in self.g["KB_ROWS"]] + [len(self.g["KB_SPECIAL"])]
        for row, count in enumerate(columns):
            if index < count:
                return row, index
            index -= count
        return None

    def tap_textinput(self, pos, args, rects, cards, captured):
        index = _hit(rects[2:], pos)
        place = None if index is None else self._key_position(index)
        if place is None:
            return []
        args["ti"]["row"], args["ti"]["col"] = place
        return self.pad_a()

    def tap_onboarding(self, pos, args, rects, cards, captured):
        state = args["state"]
        index = _hit(rects[1:], pos)
        if index is None:
            return []
        area = rects[1 + index]
        if index < 3:
            state["focus"] = ("name", "avatar", "accent")[index]
            if index == 0:              # tocar Gamertag abre el teclado virtual
                state["focus"] = "keyboard"
                return []
            code = pygame.K_LEFT if pos[0] < area.centerx else pygame.K_RIGHT
            return [self.key(code)]
        total = sum(len(r) for r in self.g["KB_ROWS"]) + len(self.g["KB_SPECIAL"])
        if index < 3 + total:
            state["focus"] = "keyboard"
            state["key_row"], state["key_col"] = self._key_position(index - 3)
            return self.pad_a()
        state["focus"] = "confirm"
        return self.pad_a()

    def tap_quick_guide(self, pos, args, rects, cards, captured):
        g, guide, s = self.g, args["guide"], args["scale"]
        screen = args["screen"]
        width, height = screen.get_size()
        page = guide.get("page")
        panel = [(surf, r) for surf, r in captured if surf is not screen]
        if page in g["GUIDE_PAGES"]:
            panel_w = min(int(960 * s), width - int(48 * s))
            panel_h = height - int(32 * s)
            local = (pos[0] - (width - panel_w) // 2, pos[1] - (height - panel_h) // 2)
            if not (0 <= local[0] < panel_w and 0 <= local[1] < panel_h):
                return []
            tabs = _dedupe([r for _, r in panel if r.top == int(68 * s)])
            index = _hit(tabs, local, 8)
            if index is not None:
                guide["page"] = g["GUIDE_PAGES"][index]
                return []
            return [self.key(pygame.K_RETURN)]      # tocar = siguiente
        if page != "main":
            return []
        panel_w = min(int(470 * s), width - int(28 * s))
        pad = int(24 * s)
        local = (pos[0] - int(14 * s), pos[1] - int(16 * s))
        rows = _dedupe([r for _, r in panel
                        if r.left == pad and r.width == panel_w - pad * 2])
        if not rows:
            return []
        index = _hit(rows, local, 2)
        if index is None:
            # Linea con la nota musical y el titulo: saltar de cancion.
            line = pygame.Rect(pad, rows[0].top - int(40 * s), panel_w - pad * 2, int(26 * s))
            if line.collidepoint(local):
                guide["index"] = 4
                return [self.key(pygame.K_RETURN)]
            return []
        guide["index"] = index
        third = (local[0] - rows[index].left) / max(1, rows[index].width)
        if index == 1 and (third < 0.34 or third > 0.66):       # volumen maestro
            return [self.key(pygame.K_LEFT if third < 0.5 else pygame.K_RIGHT)]
        if index == 5:                                          # volumen musica
            return [self.key(pygame.K_LEFT if third < 0.5 else pygame.K_RIGHT)]
        return [self.key(pygame.K_RETURN)]

    def tap_wifi(self, pos, args, rects, cards, captured):
        # Tu modal Wi-Fi ya entiende clics: solo se entregan las coordenadas.
        return [pygame.event.Event(pygame.MOUSEBUTTONDOWN, pos=pos, button=1)]


# ==========================================================================
# COMPATIBILIDAD FUERA DE WINDOWS (Android / Termux)
# ==========================================================================
def open_url(url):
    """v1.2: abre una URL en el navegador del telefono (pyjnius en Android)."""
    try:
        import tutor_store
        return tutor_store.open_url(url)
    except ImportError:
        pass
    if ANDROID:
        try:                                    # Buildozer / python-for-android
            from jnius import autoclass
            intent_class = autoclass("android.content.Intent")
            uri = autoclass("android.net.Uri").parse(url)
            intent = intent_class(intent_class.ACTION_VIEW, uri)
            intent.addFlags(intent_class.FLAG_ACTIVITY_NEW_TASK)
            autoclass("org.kivy.android.PythonActivity").mActivity.startActivity(intent)
            return None
        except Exception:
            pass
        for command in (["termux-open-url", url],
                        ["am", "start", "-a", "android.intent.action.VIEW", "-d", url]):
            try:
                done = subprocess.run(command, stdout=subprocess.DEVNULL,
                                      stderr=subprocess.DEVNULL, timeout=8)
                if done.returncode == 0:
                    return None
            except Exception:
                pass
    import webbrowser
    if webbrowser.open(url, new=1):
        return None
    raise RuntimeError("No se pudo abrir la URL: " + url)


def patch_platform(g):
    if WINDOWS:
        return                      # en Windows se usa tu codigo sin cambios

    # Accesos web: navegador del sistema.
    g["_launch_browser_app"] = lambda url, profile_dir: open_url(url)

    # Juegos / apps sin ejecutables de Windows: .url (enlace) y .sh (script).
    g["GAME_EXTENSIONS"].update({".url", ".sh"})
    original_factory = g["make_launch_factory"]

    def make_launch_factory(item):
        if item.kind != "native_game":
            return original_factory(item)

        def launch_native():
            path = item.target
            suffix = path.suffix.lower()
            if suffix == ".url":
                for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
                    line = line.strip()
                    if line.upper().startswith("URL="):
                        line = line[4:]
                    if "://" in line:
                        return open_url(line)
                raise RuntimeError("El archivo .url no contiene un enlace")
            if suffix == ".sh":
                return subprocess.Popen(["sh", str(path)], cwd=str(path.parent))
            raise RuntimeError("Este formato solo se puede abrir en Windows")

        return launch_native, "native"

    g["make_launch_factory"] = make_launch_factory

    original_preflight = g["preflight"]

    def preflight(item):
        if item.kind in ("xenia_dashboard", "xenia_game"):
            return ("Solo disponible en Windows",
                    ["Xenia no se puede ejecutar en este dispositivo."])
        return original_preflight(item)

    g["preflight"] = preflight
    g["startup_notice"] = lambda: None

    # Sin PID que seguir: el menu vuelve solo despues del aviso de carga.
    base = g["LaunchController"]

    class PortableLauncher(base):
        def _launch_worker(self, process_factory, label, group):
            try:
                process_factory()
                time.sleep(g["TOAST_SECONDS"])
            except Exception as exc:
                with self.lock:
                    self.state["error"] = str(exc)
            with self.lock:
                self.state["restore_requested"] = True

        def minimize_window(self):
            pass

        def _restore_window(self):
            pass

    g["LaunchController"] = PortableLauncher

    # Simbolos que las fuentes de Android no tienen (salen como rectangulos).
    replacements = str.maketrans({
        "◉": "", "♫": "", "✓": "OK",
        "←": "<", "→": ">",
    })
    original_text = g["cached_text"]

    def cached_text(font, text, color):
        return original_text(font, str(text).translate(replacements).lstrip(), color)

    g["cached_text"] = cached_text


_INSTALLED = None


def install(module_globals):
    """Conecta el soporte tactil. Llamar una sola vez, antes de main()."""
    global _INSTALLED
    if _INSTALLED is not None:
        return _INSTALLED
    if ANDROID:
        os.environ.setdefault("SDL_IOS_ORIENTATIONS", "LandscapeLeft LandscapeRight")
    overlay = TouchOverlay(module_globals)
    module_globals["TOUCH_OVERLAY"] = overlay      # v1.7: lo usa torbox_emulators_mobile
    patch_platform(module_globals)
    try:                                  # v1.2: TutorStore, escala 200 % y scroll
        import tutor_store
        tutor_store.install(module_globals, overlay, TouchOverlay)
    except Exception as exc:              # nunca debe impedir que arranque el launcher
        print("[TutorStore] no disponible:", exc)
    overlay.patch_drawing()
    overlay.patch_display()
    _INSTALLED = overlay
    return overlay
