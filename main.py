import os
import runpy
import sys

# Torbox360 Mobile v1.1: punto de entrada para Buildozer / python-for-android.
_DIR = os.path.dirname(os.path.abspath(__file__))
os.chdir(_DIR)
if _DIR not in sys.path:
    sys.path.insert(0, _DIR)
runpy.run_path(os.path.join(_DIR, "torbox360_mobile.py"), run_name="__main__")
