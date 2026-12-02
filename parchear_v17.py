# -*- coding: utf-8 -*-
"""parchear_v17.py - Parche quirurgico v1.7 para torbox360_mobile.py (Torbox360 Mobile).

Uso (MSYS2 / CMD, dentro de C:\\Torbox360_Mobile):

    python parchear_v17.py              # aplica el parche
    python parchear_v17.py --dry-run    # solo verifica, no escribe nada
    python parchear_v17.py --restore    # vuelve al respaldo .bak

Garantias:
  * NUNCA abre ni modifica main.py.
  * Hace un respaldo torbox360_mobile.py.bak (si ya existe, usa .bak.1, .bak.2...).
  * Verifica CADA reemplazo (cuantas veces aparece el ancla) antes de tocar el disco.
    Si una sola ancla no coincide, aborta y no escribe nada.
  * Idempotente: si un reemplazo ya esta aplicado lo salta.
  * Comprueba que el resultado compila (ast.parse) antes de guardar y escribe de forma
    atomica (archivo temporal + replace). Respeta CRLF / LF del original.
  * buildozer.spec: solo sube 'version' a 1.7 (con su propio .bak).
"""
from __future__ import annotations

import argparse
import ast
import shutil
import sys
from pathlib import Path

TARGET = "torbox360_mobile.py"
SPEC = "buildozer.spec"
NEW_VERSION = "1.7"

# Cada parche: (nombre, texto_viejo, texto_nuevo, apariciones_esperadas)
PATCHES = [
    (
        "P1 APP_VERSION 1.7",
        'APP_VERSION = "1.1"\n',
        'APP_VERSION = "1.7"\n',
        1,
    ),
    (
        "P2 load_settings conserva custom_items / custom_emulators",
        '            and Path(filename).suffix.lower() in COVER_EXTENSIONS\n'
        '        }\n'
        '    return data\n',
        '            and Path(filename).suffix.lower() in COVER_EXTENSIONS\n'
        '        }\n'
        '    # --- TORBOX v1.7: elementos agregados con la tarjeta "+" ---\n'
        '    for _tbx_key, _tbx_type in (("custom_items", list), ("custom_emulators", dict)):\n'
        '        _tbx_value = raw.get(_tbx_key)\n'
        '        if isinstance(_tbx_value, _tbx_type):\n'
        '            data[_tbx_key] = _tbx_value\n'
        '    return data\n',
        1,
    ),
    (
        "P3 constructor de tarjetas: agrega los elementos personalizados",
        '    return items\n\n\ndef index_covers() -> dict[str, Path]:\n',
        '    # --- TORBOX v1.7 ---\n'
        '    return globals().get("_tbx_emu_extend", lambda _items: _items)(items)\n'
        '\n\ndef index_covers() -> dict[str, Path]:\n',
        1,
    ),
    (
        "P4a tarjeta '+' en el constructor (rescaneo)",
        '        MenuItem("TutorStore", "tutor_store", cover_key="tienda"),\n'
        '    ]\n'
        '    game_files = _walk_game_files(GAMES_DIR)\n',
        '        MenuItem("TutorStore", "tutor_store", cover_key="tienda"),\n'
        '        MenuItem("Agregar", "tbx_add", cover_key="tbx_add"),  # TORBOX v1.7\n'
        '    ]\n'
        '    game_files = _walk_game_files(GAMES_DIR)\n',
        1,
    ),
    (
        "P4b tarjeta '+' en la lista inicial de main()",
        '        MenuItem("TutorStore", "tutor_store", cover_key="tienda"),\n'
        '    ]\n'
        '    cover_paths = {}\n',
        '        MenuItem("TutorStore", "tutor_store", cover_key="tienda"),\n'
        '        MenuItem("Agregar", "tbx_add", cover_key="tbx_add"),  # TORBOX v1.7\n'
        '    ]\n'
        '    items = globals().get("_tbx_emu_extend", lambda _items: _items)(items)  # TORBOX v1.7\n'
        '    cover_paths = {}\n',
        1,
    ),
    (
        "P5 main(): comparte 'settings' con el modulo de emuladores",
        '    settings = load_settings()\n'
        '    apply_theme(settings["theme"])\n',
        '    settings = load_settings()\n'
        '    globals().get("_tbx_emu_bind", lambda *_a: None)(settings, save_settings)  # TORBOX v1.7\n'
        '    apply_theme(settings["theme"])\n',
        1,
    ),
    (
        "P6 arranque: instala torbox_emulators_mobile ANTES de touch_overlay",
        '        import touch_overlay\n'
        '        touch_overlay.install(globals())\n',
        '        try:  # TORBOX v1.7: tarjeta "+" (nunca debe impedir el arranque)\n'
        '            import torbox_emulators_mobile\n'
        '            torbox_emulators_mobile.install(globals())\n'
        '        except Exception as _tbx_exc:\n'
        '            print("[Torbox v1.7] tarjeta + no disponible:", _tbx_exc)\n'
        '        import touch_overlay\n'
        '        touch_overlay.install(globals())\n',
        1,
    ),
]


def fail(message: str) -> "None":
    print("\n[ABORTADO] " + message)
    print("No se escribio nada. Tus archivos siguen exactamente como estaban.")
    sys.exit(1)


def next_backup(path: Path) -> Path:
    backup = path.with_name(path.name + ".bak")
    number = 0
    while backup.exists():
        number += 1
        backup = path.with_name("%s.bak.%d" % (path.name, number))
    return backup


def read_text(path: Path):
    raw = path.read_bytes()
    text = raw.decode("utf-8")                     # falla si no es UTF-8: mejor abortar
    crlf = "\r\n" in text
    return text.replace("\r\n", "\n"), crlf


def write_atomic(path: Path, text: str, crlf: bool) -> None:
    data = text.replace("\n", "\r\n") if crlf else text
    tmp = path.with_name(path.name + ".tmp_v17")
    tmp.write_bytes(data.encode("utf-8"))
    tmp.replace(path)


def restore(folder: Path) -> None:
    path = folder / TARGET
    backups = sorted(folder.glob(TARGET + ".bak*"))
    if not backups:
        fail("No hay respaldo %s.bak para restaurar." % TARGET)
    source = backups[0]                            # el .bak mas antiguo = el original
    shutil.copy2(source, path)
    print("Restaurado %s desde %s" % (TARGET, source.name))
    spec_bak = folder / (SPEC + ".bak")
    if spec_bak.exists():
        shutil.copy2(spec_bak, folder / SPEC)
        print("Restaurado %s desde %s" % (SPEC, spec_bak.name))


def patch_spec(folder: Path, dry: bool) -> None:
    path = folder / SPEC
    if not path.exists():
        print("[spec] %s no encontrado: se omite." % SPEC)
        return
    text, crlf = read_text(path)
    lines = text.split("\n")
    index = [i for i, ln in enumerate(lines) if ln.strip().startswith("version") and "=" in ln
             and ln.split("=")[0].strip() == "version"]
    if len(index) != 1:
        print("[spec] No hay exactamente una linea 'version =' (%d). Se omite." % len(index))
        return
    current = lines[index[0]].split("=", 1)[1].strip()
    if current == NEW_VERSION:
        print("[spec] version ya es %s." % NEW_VERSION)
        return
    print("[spec] version %s -> %s" % (current, NEW_VERSION))
    if dry:
        return
    shutil.copy2(path, next_backup(path))
    lines[index[0]] = "version = " + NEW_VERSION
    write_atomic(path, "\n".join(lines), crlf)


def main() -> None:
    parser = argparse.ArgumentParser(description="Parche quirurgico v1.7 de Torbox360 Mobile")
    parser.add_argument("--dir", default=".", help="carpeta del proyecto (por defecto: la actual)")
    parser.add_argument("--dry-run", action="store_true", help="solo verificar, no escribir")
    parser.add_argument("--restore", action="store_true", help="restaurar desde el respaldo .bak")
    args = parser.parse_args()
    folder = Path(args.dir).resolve()

    if args.restore:
        restore(folder)
        return

    path = folder / TARGET
    if not path.is_file():
        fail("No encuentro %s en %s" % (TARGET, folder))
    for companion, marker in (("torbox_emulators_mobile.py", "def install(g)"),
                              ("touch_overlay.py", "COMBOS_MANDO")):
        comp = folder / companion
        if not comp.is_file():
            print("[aviso] Falta %s: copialo a esta carpeta antes de compilar." % companion)
        elif marker not in comp.read_text(encoding="utf-8", errors="replace"):
            print("[aviso] %s no parece la version v1.7 (falta '%s')." % (companion, marker))

    try:
        text, crlf = read_text(path)
    except UnicodeDecodeError:
        fail("%s no es UTF-8; no lo toco." % TARGET)

    print("Archivo: %s  (%d lineas, finales %s)" % (path, text.count("\n"), "CRLF" if crlf else "LF"))
    result = text
    applied = skipped = 0
    for name, old, new, expected in PATCHES:
        count_old = result.count(old)
        count_new = result.count(new)
        if count_new >= expected:                  # primero: ¿ya esta aplicado?
            print("  [YA ESTABA] %s" % name)
            skipped += 1
        elif count_old == expected:
            result = result.replace(old, new)
            print("  [OK]       %s" % name)
            applied += 1
        else:
            fail("%s: el ancla aparece %d veces (se esperaba %d). "
                 "El archivo cambio desde que me pasaste los fragmentos." % (name, count_old, expected))

    try:
        ast.parse(result)
    except SyntaxError as exc:
        fail("El resultado no compila (linea %s): %s" % (exc.lineno, exc.msg))

    if applied == 0:
        print("\nNada que cambiar en %s (todo ya aplicado)." % TARGET)
    elif args.dry_run:
        print("\n[dry-run] %d reemplazos verificados, no se escribio nada." % applied)
    else:
        backup = next_backup(path)
        shutil.copy2(path, backup)
        write_atomic(path, result, crlf)
        print("\nRespaldo: %s" % backup.name)
        print("Guardado: %s (%d reemplazos aplicados, %d ya estaban)" % (TARGET, applied, skipped))
    patch_spec(folder, args.dry_run)
    print("\nListo. main.py no fue tocado.")


if __name__ == "__main__":
    main()
