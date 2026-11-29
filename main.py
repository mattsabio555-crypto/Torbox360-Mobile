import os
import traceback

try:
    arg = os.environ.get("ANDROID_ARGUMENT", "")
    if arg and os.path.isdir(arg):
        os.chdir(arg)

    for carpeta in ["Assets", "Avatares", "Covers", "Dashboard", "Icons", "Juegos", "Musica", "Sounds"]:
        os.makedirs(carpeta, exist_ok=True)

    import touch_overlay
    import torbox360_mobile

    if hasattr(touch_overlay, "install"):
        touch_overlay.install(vars(torbox360_mobile))

    if hasattr(torbox360_mobile, "main"):
        torbox360_mobile.main()
except Exception:
    err = traceback.format_exc()
    print("TORBOX360_ERROR:\n", err)
