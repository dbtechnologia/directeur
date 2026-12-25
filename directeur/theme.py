"""Tema do Directeur na linguagem visual do pouOS: claro e escuro, cantos arredondados,
fonte Inter quando instalada, cor de destaque azul-índigo, animações curtas."""
import os

from .qt import QT6
from .qt.QtCore import Qt, QSettings
from .qt.QtGui import QColor, QPalette, QFont, QFontDatabase
from .qt.QtWidgets import QApplication

ACCENT = "#3B47C4"
ACCENT_DARK = "#6C78F0"

LIGHT = dict(win="#ECEFF6", base="#FFFFFF", alt="#F3F5FA", panel="#F7F8FC", text="#1A1C24",
             dim="#5F6475", border="#D5D9E6", button="#FFFFFF", accent=ACCENT, sel_text="#FFFFFF",
             timeline="#E4E8F1", lane="#F2F4F9", header="#E9ECF4", ruler="#DCE1EC")
DARK = dict(win="#1E2027", base="#16171C", alt="#22242C", panel="#24262E", text="#E6E7EC",
            dim="#9A9FB0", border="#353845", button="#2C2F39", accent=ACCENT_DARK, sel_text="#FFFFFF",
            timeline="#1A1B21", lane="#262830", header="#22242B", ruler="#17181D")

CURRENT = dict(DARK)


def system_prefers_dark():
    app = QApplication.instance()
    if QT6 and app is not None:
        try:
            return app.styleHints().colorScheme() == Qt.ColorScheme.Dark
        except Exception:
            pass
    env = (os.environ.get("GTK_THEME", "") + os.environ.get("QT_STYLE_OVERRIDE", "")).lower()
    return "dark" in env or True   # sem informação: escuro, melhor para edição de vídeo


def mode():
    return QSettings("Pou", "Directeur").value("theme", "auto")


def is_dark():
    m = mode()
    if m == "light":
        return False
    if m == "dark":
        return True
    return system_prefers_dark()


def _font():
    fams = set(QFontDatabase.families() if QT6 else QFontDatabase().families())
    for f in ("Inter", "Inter Variable", "Inter Display", "Noto Sans", "DejaVu Sans"):
        if f in fams:
            return f
    return None


def apply_theme(app, force=None):
    dark = is_dark() if force is None else force == "dark"
    c = DARK if dark else LIGHT
    CURRENT.clear()
    CURRENT.update(c)
    app.setStyle("Fusion")
    fam = _font()
    if fam:
        f = QFont(fam)
        f.setPointSizeF(9.5)
        app.setFont(f)
    p = QPalette()
    col = lambda k: QColor(c[k])
    p.setColor(QPalette.Window, col("win"))
    p.setColor(QPalette.WindowText, col("text"))
    p.setColor(QPalette.Base, col("base"))
    p.setColor(QPalette.AlternateBase, col("alt"))
    p.setColor(QPalette.ToolTipBase, col("panel"))
    p.setColor(QPalette.ToolTipText, col("text"))
    p.setColor(QPalette.Text, col("text"))
    p.setColor(QPalette.Button, col("button"))
    p.setColor(QPalette.ButtonText, col("text"))
    p.setColor(QPalette.Highlight, col("accent"))
    p.setColor(QPalette.HighlightedText, col("sel_text"))
    p.setColor(QPalette.PlaceholderText, col("dim"))
    p.setColor(QPalette.Link, col("accent"))
    for role in (QPalette.Text, QPalette.ButtonText, QPalette.WindowText):
        p.setColor(QPalette.Disabled, role, col("dim"))
    app.setPalette(p)
    app.setStyleSheet(f"""
QToolTip {{ border: 1px solid {c['border']}; border-radius: 8px; padding: 4px 8px; }}
QMenuBar {{ background: {c['win']}; }}
QMenu {{ background: {c['panel']}; border: 1px solid {c['border']}; border-radius: 10px; padding: 6px; }}
QMenu::item {{ padding: 5px 22px 5px 12px; border-radius: 6px; }}
QMenu::item:selected {{ background: {c['accent']}; color: {c['sel_text']}; }}
QMenu::separator {{ height: 1px; background: {c['border']}; margin: 4px 8px; }}
QGroupBox {{ border: 1px solid {c['border']}; border-radius: 12px; margin-top: 14px; padding: 10px 8px 8px 8px;
            background: {c['panel']}; font-weight: 600; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 4px; color: {c['dim']}; }}
QPushButton, QToolButton {{ border: 1px solid {c['border']}; border-radius: 8px; padding: 4px 10px;
                           background: {c['button']}; }}
QPushButton:hover, QToolButton:hover {{ border-color: {c['accent']}; }}
QPushButton:pressed, QToolButton:pressed, QToolButton:checked {{ background: {c['accent']};
                           color: {c['sel_text']}; border-color: {c['accent']}; }}
QPushButton:default {{ background: {c['accent']}; color: {c['sel_text']}; border-color: {c['accent']}; }}
QLineEdit, QPlainTextEdit, QDoubleSpinBox, QSpinBox, QComboBox {{ border: 1px solid {c['border']};
                           border-radius: 8px; padding: 3px 6px; background: {c['base']}; }}
QLineEdit:focus, QPlainTextEdit:focus, QDoubleSpinBox:focus, QComboBox:focus {{ border-color: {c['accent']}; }}
QListWidget, QTreeWidget {{ border: 1px solid {c['border']}; border-radius: 10px; background: {c['base']}; }}
QListWidget::item:selected, QTreeWidget::item:selected {{ background: {c['accent']}; color: {c['sel_text']};
                           border-radius: 6px; }}
QTabWidget::pane {{ border: 1px solid {c['border']}; border-radius: 10px; top: -1px; }}
QTabBar::tab {{ padding: 5px 12px; border-top-left-radius: 8px; border-top-right-radius: 8px; }}
QTabBar::tab:selected {{ background: {c['panel']}; color: {c['accent']}; font-weight: 600; }}
QSplitter::handle {{ background: {c['win']}; }}
QSplitter::handle:hover {{ background: {c['accent']}; }}
QSlider::groove:horizontal {{ height: 4px; background: {c['border']}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {c['accent']}; border-radius: 2px; }}
QSlider::handle:horizontal {{ background: {c['base']}; border: 1px solid {c['border']}; width: 14px;
                             height: 14px; margin: -6px 0; border-radius: 7px; }}
QSlider::handle:horizontal:hover {{ border-color: {c['accent']}; }}
QScrollArea {{ border: none; }}
QDockWidget::title {{ padding: 4px 8px; background: {c['win']}; }}
QStatusBar {{ background: {c['win']}; }}
QProgressBar {{ border: 1px solid {c['border']}; border-radius: 7px; text-align: center; height: 14px; }}
QProgressBar::chunk {{ background: {c['accent']}; border-radius: 6px; }}
""")
    return dark


# compatibilidade com o nome antigo
def apply_dark_theme(app):
    return apply_theme(app, "dark")
