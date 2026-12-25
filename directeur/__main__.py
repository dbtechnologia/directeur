"""Ponto de entrada: python3 -m directeur [projeto.directeur | arquivos de mídia...]"""
import os
import sys


def _migrate_settings():
    """Traz as preferências de versões anteriores (Ciseaux) na primeira execução."""
    from .qt.QtCore import QSettings
    new = QSettings("Pou", "Directeur")
    if new.allKeys():
        return
    old = QSettings("Pou", "Ciseaux")
    for k in old.allKeys():
        new.setValue(k, old.value(k))


def main():
    try:
        from .qt import API  # noqa: F401  (escolhe PyQt6 ou PyQt5)
    except ImportError:
        sys.stderr.write("Directeur precisa do PyQt6 (ou PyQt5).\n"
                         "  pouOS / FreeBSD: sudo pkg install py311-qt6-pyqt ffmpeg\n"
                         "  Debian/Ubuntu:   sudo apt install python3-pyqt6 python3-pyqt6.qtmultimedia ffmpeg\n")
        return 1
    from .qt.QtWidgets import QApplication
    from .qt.QtGui import QIcon
    from . import APP_NAME, APP_ID
    from .mainwindow import MainWindow
    from .theme import apply_theme

    app = QApplication(sys.argv)
    _migrate_settings()
    app.setApplicationName(APP_NAME)
    app.setOrganizationName("Pou")
    app.setDesktopFileName(APP_ID)
    icon = os.path.join(os.path.dirname(__file__), "directeur.svg")
    if os.path.exists(icon):
        app.setWindowIcon(QIcon(icon))
    apply_theme(app)
    w = MainWindow()
    w.show()
    args = [a for a in sys.argv[1:] if not a.startswith("-")]
    if len(args) == 1 and args[0].endswith((".directeur", ".ciseaux", ".tesoura")):
        w.open_project(os.path.abspath(args[0]), confirmed=True)
    elif args:
        w.import_files([os.path.abspath(a) for a in args])
    else:
        w.offer_recovery()
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
