"""Reexporta QtMultimediaWidgets da biblioteca Qt escolhida (PyQt6 ou PyQt5)."""
from . import _mod as __mod
__m = __mod("QtMultimediaWidgets")
globals().update({k: getattr(__m, k) for k in dir(__m) if not k.startswith("__")})
