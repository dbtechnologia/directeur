from PyQt5.QtWidgets import *  # noqa
from PyQt5 import QtWidgets as _w, QtGui as _g
import os as _os


class QApplication(_w.QApplication):
    """Qt5 sous Xfce n'a pas de thème de plateforme : QIcon.fromTheme ne trouverait que « hicolor ». On prend Breeze
    (monochrome, comme l'édition Plasma), avec hicolor en secours."""
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        try:
            if _g.QIcon.themeName() in ("", "hicolor"):
                _g.QIcon.setThemeName(_os.environ.get("POU_THEME_ICONES", "breeze"))
            _g.QIcon.setFallbackThemeName("hicolor")
        except Exception:
            pass
