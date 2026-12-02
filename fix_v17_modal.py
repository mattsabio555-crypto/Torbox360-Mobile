# -*- coding: utf-8 -*-
"""fix_v17_modal.py - Arreglo corto sobre la v1.7 ya parcheada.

  python fix_v17_modal.py              # aplica (crea .fix.bak de cada archivo)
  python fix_v17_modal.py --dry-run    # solo verifica
  python fix_v17_modal.py --restore    # vuelve a los .fix.bak

1) torbox360_mobile.py -> start_launch(): si la tarjeta es 'tbx_add' abre
   torbox_emulators_mobile.run_modal(globals(), items) DIRECTAMENTE, sin pasar por
   LaunchController (ni el base, ni el de tutor_store). Cubre teclado, mando, tactil
   y la galeria porque todas entran por start_launch. Si el modulo no estaba
   instalado, lo instala ahi mismo y, si falla, muestra el error real en un aviso.
2) torbox_emulators_mobile.py ->
   * dibuja el '+' blanco (sin aro verde) y los iconos tbx_app / tbx_file tambien por
     draw_fallback_art y por el titulo, sin depender de como se llame el kwarg;
   * run_modal(g, items) guarda la lista viva para insertar la tarjeta al agregar;
   * 'instalado' solo se marca al terminar y se imprime una linea de confirmacion.
No toca main.py. Verifica cada ancla antes de escribir; idempotente.
"""
from __future__ import annotations

import argparse
import ast
import shutil
import sys
from pathlib import Path

MAIN_FILE = "torbox360_mobile.py"
EMU_FILE = "torbox_emulators_mobile.py"

MAIN_PATCHES = [(
    "F1 start_launch abre el modal directo",
    '        nonlocal notice, pending_launch\n'
    '        if pending_launch is not None:\n'
    '            return\n',
    '        nonlocal notice, pending_launch\n'
    '        if getattr(target_item, "kind", None) == "tbx_add":  # TORBOX v1.7 modal\n'
    '            try:\n'
    '                import torbox_emulators_mobile as _tbx\n'
    '                if not _tbx._S.get("installed"):\n'
    '                    _tbx.install(globals())\n'
    '                _tbx.bind_settings(settings, save_settings)\n'
    '                _tbx.run_modal(globals(), items)\n'
    '            except Exception as _tbx_exc:\n'
    '                import traceback as _tbx_tb\n'
    '                _tbx_tb.print_exc()\n'
    '                notice = ("Agregar no disponible", [str(_tbx_exc)[:140]])\n'
    '            return\n'
    '        if pending_launch is not None:\n'
    '            return\n',
    1,
)]

EMU_PATCHES = [
    (
        "E1 run_modal recibe la lista viva de tarjetas",
        'def run_modal(g):\n    Modal(g, g.get("TOUCH_OVERLAY")).run()\n',
        'def run_modal(g, items=None):\n'
        '    if isinstance(items, list):\n'
        '        _S["items"] = items\n'
        '    Modal(g, g.get("TOUCH_OVERLAY")).run()\n',
        1,
    ),
    (
        "E2 '+' blanco grande, sin aro verde",
        '        arm, thick = int(base * 0.20), max(6, int(base * 0.075))\n'
        '        pygame.draw.circle(surf, theme[2], (cx, cy), int(base * 0.30), max(3, thick // 2))\n',
        '        arm, thick = int(base * 0.27), max(8, int(base * 0.095))\n',
        1,
    ),
    (
        "E3 ayudantes para reconocer la tarjeta por clave o por titulo",
        'def install(g):\n',
        'def _key_in(args, kwargs):\n'
        '    """Clave tbx_* en cualquier kwarg o argumento posicional (no depende del nombre)."""\n'
        '    for value in list(kwargs.values()) + list(args):\n'
        '        if isinstance(value, str) and value.startswith("tbx_"):\n'
        '            return value\n'
        '    return None\n'
        '\n\n'
        'def _key_for_title(title):\n'
        '    if title == CARD_TITLE:\n'
        '        return PLUS_KEY\n'
        '    for entry in entries():\n'
        '        if entry["name"] == title:\n'
        '            return "tbx_" + entry["id"]\n'
        '    return None\n'
        '\n\n'
        'def install(g):\n',
        1,
    ),
    (
        "E4 draw_cover_card: reconoce la clave y nunca rompe kwargs",
        '    def draw_cover_card(surface, rect, title, image, *args, **kwargs):\n'
        '        key = kwargs.get("icon_key")\n'
        '        if isinstance(key, str) and key.startswith("tbx_"):\n'
        '            if key == PLUS_KEY and not kwargs.get("tag"):\n'
        '                kwargs["tag"] = CARD_TAG\n'
        '            if image is None:\n'
        '                try:\n'
        '                    image = card_art(rect.size, key)\n'
        '                except Exception:\n'
        '                    traceback.print_exc()\n'
        '            kwargs["icon_key"] = None\n'
        '        return original_card(surface, rect, title, image, *args, **kwargs)\n'
        '\n'
        '    g["draw_cover_card"] = draw_cover_card\n',
        '    def draw_cover_card(surface, rect, title, image, *args, **kwargs):\n'
        '        key = _key_in(args, kwargs) or _key_for_title(title)\n'
        '        if key is not None:\n'
        '            if key == PLUS_KEY and not kwargs.get("tag"):\n'
        '                kwargs["tag"] = CARD_TAG\n'
        '            if image is None:\n'
        '                try:\n'
        '                    image = card_art(rect.size, key)\n'
        '                except Exception:\n'
        '                    traceback.print_exc()\n'
        '            for name in ("icon_key", "cover_key"):\n'
        '                if name in kwargs:\n'
        '                    kwargs[name] = None\n'
        '        return original_card(surface, rect, title, image, *args, **kwargs)\n'
        '\n'
        '    g["draw_cover_card"] = draw_cover_card\n'
        '\n'
        '    # Red de seguridad: si draw_cover_card llega al arte por defecto (el aro verde),\n'
        '    # lo reemplazamos aqui por el arte de la tarjeta.\n'
        '    original_fallback = g.get("draw_fallback_art")\n'
        '    if original_fallback is not None:\n'
        '        @functools.wraps(original_fallback)\n'
        '        def draw_fallback_art(surface, rect, title, *args, **kwargs):\n'
        '            key = _key_in(args, kwargs) or _key_for_title(title)\n'
        '            if key is not None:\n'
        '                try:\n'
        '                    surface.blit(card_art(rect.size, key), rect.topleft)\n'
        '                    return None\n'
        '                except Exception:\n'
        '                    traceback.print_exc()\n'
        '            return original_fallback(surface, rect, title, *args, **kwargs)\n'
        '\n'
        '        g["draw_fallback_art"] = draw_fallback_art\n',
        1,
    ),
    (
        "E5 'instalado' solo al terminar",
        '    _S["g"] = g\n    _S["installed"] = True\n\n    # 1) Arte de la tarjeta "+" y de las agregadas',
        '    _S["g"] = g\n\n    # 1) Arte de la tarjeta "+" y de las agregadas',
        1,
    ),
    (
        "E6 confirmacion al terminar install()",
        '    g["BUILTIN_CARDS"] = int(g.get("BUILTIN_CARDS", 4)) + 1      # la tarjeta \'+\' es fija\n',
        '    g["BUILTIN_CARDS"] = int(g.get("BUILTIN_CARDS", 4)) + 1      # la tarjeta \'+\' es fija\n'
        '    _S["installed"] = True\n'
        '    print("[Torbox v1.7] tarjeta + instalada")\n',
        1,
    ),
]


def fail(msg):
    print("\n[ABORTADO] " + msg + "\nNo se escribio nada.")
    sys.exit(1)


def load(path):
    text = path.read_bytes().decode("utf-8")
    return text.replace("\r\n", "\n"), "\r\n" in text


def save(path, text, crlf):
    tmp = path.with_name(path.name + ".tmp_fix")
    tmp.write_bytes((text.replace("\n", "\r\n") if crlf else text).encode("utf-8"))
    tmp.replace(path)


def prepare(path, patches):
    if not path.is_file():
        fail("No encuentro " + path.name)
    text, crlf = load(path)
    applied = 0
    for name, old, new, expected in patches:
        if text.count(new) >= expected:
            print("  [YA ESTABA] " + name)
        elif text.count(old) == expected:
            text = text.replace(old, new)
            print("  [OK]        " + name)
            applied += 1
        else:
            fail("%s en %s: el ancla aparece %d veces (se esperaba %d)."
                 % (name, path.name, text.count(old), expected))
    try:
        ast.parse(text)
    except SyntaxError as exc:
        fail("%s no compilaria (linea %s): %s" % (path.name, exc.lineno, exc.msg))
    return text, crlf, applied


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default=".")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--restore", action="store_true")
    args = ap.parse_args()
    folder = Path(args.dir).resolve()

    if args.restore:
        for name in (MAIN_FILE, EMU_FILE):
            bak = folder / (name + ".fix.bak")
            if bak.exists():
                shutil.copy2(bak, folder / name)
                print("Restaurado " + name)
        return

    print(MAIN_FILE)
    main_text, main_crlf, main_n = prepare(folder / MAIN_FILE, MAIN_PATCHES)
    print(EMU_FILE)
    emu_text, emu_crlf, emu_n = prepare(folder / EMU_FILE, EMU_PATCHES)
    if args.dry_run:
        print("\n[dry-run] verificado, no se escribio nada.")
        return
    for name, text, crlf, n in ((MAIN_FILE, main_text, main_crlf, main_n),
                                (EMU_FILE, emu_text, emu_crlf, emu_n)):
        if n:
            shutil.copy2(folder / name, folder / (name + ".fix.bak"))
            save(folder / name, text, crlf)
            print("Guardado %s (%d reemplazos, respaldo %s.fix.bak)" % (name, n, name))
    print("\nListo. main.py no fue tocado.")


if __name__ == "__main__":
    main()
