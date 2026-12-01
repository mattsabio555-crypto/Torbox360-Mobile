# -*- coding: utf-8 -*-
"""Aplica los enganches v1.7 a torbox360_mobile.py de forma verificable."""
from __future__ import annotations

import argparse
import ast
import shutil
import sys
from pathlib import Path


REPLACEMENTS = (
    (
        '    items = [\n'
        '        MenuItem("Xbox Cloud Gaming", "cloud", cover_key="xcloud"),\n'
        '        MenuItem("Xenia Dashboard 360", "xenia_dashboard", cover_key="xenia"),\n'
        '        MenuItem("Navegador", "browser", cover_key="browser"),\n'
        '        MenuItem("TutorStore", "tutor_store", cover_key="tienda"),\n'
        '    ]\n'
        '    cover_paths = {}',
        '    items = [\n'
        '        MenuItem("Xbox Cloud Gaming", "cloud", cover_key="xcloud"),\n'
        '        MenuItem("Xenia Dashboard 360", "xenia_dashboard", cover_key="xenia"),\n'
        '        MenuItem("Navegador", "browser", cover_key="browser"),\n'
        '        MenuItem("TutorStore", "tutor_store", cover_key="tienda"),\n'
        '    ]\n'
        '    items = torbox_emulators_mobile.populate_items(items, settings, MenuItem)\n'
        '    torbox_emulators_mobile.install_for_main(settings, items)\n'
        '    cover_paths = {}',
    ),
    (
        '    def activate_current():',
        '    start_launch = torbox_emulators_mobile.wrap_start_launch(start_launch, settings)\n'
        '\n'
        '    def activate_current():',
    ),
    (
        '        touch_overlay.install(globals())\n'
        '        main()',
        '        touch_overlay.install(globals())\n'
        '        import torbox_emulators_mobile\n'
        '        torbox_emulators_mobile.install(globals())\n'
        '        main()',
    ),
)


def patch(target: Path) -> Path:
    if not target.is_file():
        raise FileNotFoundError(f"No existe el archivo objetivo: {target}")
    with target.open("r", encoding="utf-8", newline="") as stream:
        original = stream.read()
    newline = "\r\n" if "\r\n" in original else "\n"
    source = original.replace("\r\n", "\n")
    for index, (anchor, _replacement) in enumerate(REPLACEMENTS, 1):
        count = source.count(anchor)
        if count != 1:
            raise RuntimeError(
                f"Ancla {index}: se esperaba 1 coincidencia exacta y se encontraron {count}. "
                "No se modificó el archivo."
            )
    updated = source
    for anchor, replacement in REPLACEMENTS:
        updated = updated.replace(anchor, replacement, 1)

    try:
        ast.parse(updated, filename=str(target))
    except SyntaxError as exc:
        raise RuntimeError(f"El parche produciría sintaxis inválida: {exc}") from exc

    backup = target.with_suffix(target.suffix + ".bak")
    if backup.exists():
        raise FileExistsError(
            f"El respaldo ya existe y no se sobrescribirá: {backup}"
        )
    shutil.copy2(target, backup)
    temporary = target.with_suffix(target.suffix + ".v17.tmp")
    try:
        with temporary.open("w", encoding="utf-8", newline="") as stream:
            stream.write(updated.replace("\n", newline))
        temporary.replace(target)
        with target.open("r", encoding="utf-8", newline="") as stream:
            written = stream.read()
        ast.parse(written.replace("\r\n", "\n"), filename=str(target))
    except Exception:
        if backup.exists():
            shutil.copy2(backup, target)
        try:
            temporary.unlink()
        except OSError:
            pass
        raise
    return backup


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description="Añade los enganches mínimos de Torbox360 Mobile v1.7."
    )
    parser.add_argument(
        "--target", type=Path, default=Path.cwd() / "torbox360_mobile.py",
        help="Ruta a torbox360_mobile.py (por defecto, el directorio actual).",
    )
    args = parser.parse_args(argv)
    try:
        backup = patch(args.target.resolve())
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    print(f"Parche aplicado y sintaxis validada. Respaldo: {backup}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
