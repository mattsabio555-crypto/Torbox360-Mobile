# -*- coding: utf-8 -*-
"""Punto de entrada de Torbox360 Mobile (Android y PC).

En el APK, python-for-android convierte cada .py en .pyc y NO incluye el .py
original. Por eso el launcher se carga con `import`, nunca abriendo el archivo.
"""
import os
import sys
import traceback

APP_DIR = os.environ.get("ANDROID_ARGUMENT") or os.path.dirname(os.path.abspath(__file__))
FOLDERS = ("Assets", "Avatares", "Covers", "Dashboard", "Icons", "Juegos",
           "Musica", "Sounds")

# Deben definirse antes de iniciar pygame.
os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
# Evita que el acelerometro actue como joystick y mueva el menu solo.
os.environ.setdefault("SDL_ACCELEROMETER_AS_JOYSTICK", "0")
# El boton Atras llega a la app como tecla en vez de cerrarla.
os.environ.setdefault("SDL_ANDROID_TRAP_BACK_BUTTON", "1")

# Funciones originales de pygame (touch_overlay las reemplaza despues).
_ORIGINAL = {}


def prepare_folders():
    os.chdir(APP_DIR)
    if APP_DIR not in sys.path:
        sys.path.insert(0, APP_DIR)
    for name in FOLDERS:
        try:
            os.makedirs(os.path.join(APP_DIR, name), exist_ok=True)
        except OSError as exc:
            print("No se pudo crear la carpeta", name, exc)


def run():
    prepare_folders()

    import pygame
    _ORIGINAL.update(set_mode=pygame.display.set_mode,
                     flip=pygame.display.flip,
                     get=pygame.event.get)

    import torbox360_mobile
    import touch_overlay

    touch_overlay.install(vars(torbox360_mobile))
    torbox360_mobile.main()


def wrap_line(font, line, max_width):
    parts, current = [], ""
    for char in line:
        if current and font.size(current + char)[0] > max_width:
            parts.append(current)
            current = "    " + char
        else:
            current += char
    parts.append(current)
    return parts


def show_error(details):
    """Muestra el traceback completo. Arrastrar = desplazar, Atras = salir."""
    import pygame

    set_mode = _ORIGINAL.get("set_mode", pygame.display.set_mode)
    flip = _ORIGINAL.get("flip", pygame.display.flip)
    get_events = _ORIGINAL.get("get", pygame.event.get)

    pygame.display.init()
    pygame.font.init()
    try:
        pygame.mixer.quit()
    except Exception:
        pass
    screen = set_mode((0, 0), pygame.FULLSCREEN)
    width, height = screen.get_size()
    font = pygame.font.Font(None, max(22, height // 24))
    step = font.get_linesize()
    text = ("TORBOX360 - ERROR (arrastra para leer, Atras para salir)\n"
            "Carpeta: " + APP_DIR + "\n\n" + details)
    lines = []
    for line in text.expandtabs(4).splitlines():
        lines.extend(wrap_line(font, line, width - 40))

    # Empieza mostrando el final, donde esta el mensaje del error.
    lowest = max(0, len(lines) * step + 40 - height)
    offset = lowest
    clock = pygame.time.Clock()
    while True:
        for event in get_events():
            if event.type == pygame.QUIT:
                return
            if event.type == pygame.KEYDOWN:
                if event.key in (pygame.K_ESCAPE, getattr(pygame, "K_AC_BACK", -1)):
                    return
                if event.key == pygame.K_UP:
                    offset -= step * 3
                elif event.key == pygame.K_DOWN:
                    offset += step * 3
            elif event.type == pygame.FINGERMOTION:
                offset -= int(event.dy * height)
            elif event.type == pygame.MOUSEWHEEL:
                offset -= event.y * step * 3
        offset = max(0, min(offset, lowest))
        screen.fill((20, 0, 0))
        y = 20 - offset
        for line in lines:
            if -step < y < height:
                screen.blit(font.render(line, True, (255, 220, 220)), (20, y))
            y += step
        flip()
        clock.tick(30)


def main():
    try:
        run()
    except Exception:
        details = traceback.format_exc()
        print("TORBOX360_ERROR:\n" + details)
        try:
            with open(os.path.join(APP_DIR, "torbox_error.log"), "w", encoding="utf-8") as log:
                log.write(details)
        except OSError:
            pass
        try:
            show_error(details)
        except Exception:
            traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    main()
