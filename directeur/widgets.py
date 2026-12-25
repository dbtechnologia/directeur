"""Widgets próprios: roda de cor e painel de escopos."""
import math

from .qt import epos
from .qt.QtCore import Qt, QPointF, QRectF, pyqtSignal
from .qt.QtGui import QPainter, QColor, QConicalGradient, QRadialGradient, QPen, QBrush
from .qt.QtWidgets import QWidget, QSizePolicy, QLineEdit

GAIN = 0.6
SQ3 = math.sqrt(3.0)


def rgb_to_xy(rgb):
    r, g, b = rgb
    return ((r - 0.5 * g - 0.5 * b) * (2.0 / 3.0) / GAIN, (g - b) / SQ3 / GAIN)


def xy_to_rgb(x, y):
    m = min(1.0, math.hypot(x, y))
    a = math.atan2(y, x)
    return [round(m * GAIN * math.cos(a - k * 2 * math.pi / 3), 4) for k in range(3)]


class ColorWheel(QWidget):
    """Roda de cor: arraste o ponto para tingir; duplo clique zera."""
    changed = pyqtSignal(list)

    def __init__(self, label="", parent=None):
        super().__init__(parent)
        self.label = label
        self.x = self.y = 0.0
        self.setMinimumSize(84, 100)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setToolTip("Arraste para tingir · duplo clique para zerar")

    def sizeHint(self):
        from .qt.QtCore import QSize
        return QSize(96, 110)

    def set_rgb(self, rgb):
        self.x, self.y = rgb_to_xy(rgb)
        self.update()

    def rgb(self):
        return xy_to_rgb(self.x, self.y)

    def _geom(self):
        d = min(self.width() - 8, self.height() - 22)
        return QRectF((self.width() - d) / 2, 4, d, d)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self._geom()
        c = r.center()
        g = QConicalGradient(c, 0)
        for i in range(7):
            # ângulo 0 = vermelho; sentido anti-horário igual ao cálculo de xy_to_rgb
            col = QColor.fromHsvF((i / 6.0) % 1.0, 0.75, 0.85)
            g.setColorAt(i / 6.0, col)
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(g))
        p.drawEllipse(r)
        rg = QRadialGradient(c, r.width() / 2)
        rg.setColorAt(0, QColor(128, 128, 128, 255))
        rg.setColorAt(1, QColor(128, 128, 128, 0))
        p.setBrush(QBrush(rg))
        p.drawEllipse(r)
        p.setPen(QPen(QColor(0, 0, 0, 120), 1))
        p.drawLine(QPointF(r.left(), c.y()), QPointF(r.right(), c.y()))
        p.drawLine(QPointF(c.x(), r.top()), QPointF(c.x(), r.bottom()))
        px = c.x() + self.x * r.width() / 2
        py = c.y() - self.y * r.height() / 2
        p.setPen(QPen(QColor(255, 255, 255), 2))
        p.setBrush(QColor(0, 0, 0, 120))
        p.drawEllipse(QPointF(px, py), 5, 5)
        p.setPen(QColor(200, 200, 200))
        p.drawText(QRectF(0, r.bottom() + 2, self.width(), 16), Qt.AlignCenter, self.label)

    def _set_from(self, pos):
        r = self._geom()
        c = r.center()
        x = (pos.x() - c.x()) / (r.width() / 2)
        y = -(pos.y() - c.y()) / (r.height() / 2)
        m = math.hypot(x, y)
        if m > 1:
            x, y = x / m, y / m
        self.x, self.y = x, y
        self.update()
        self.changed.emit(self.rgb())

    def mousePressEvent(self, e):
        self._set_from(epos(e))

    def mouseMoveEvent(self, e):
        if e.buttons() & Qt.LeftButton:
            self._set_from(epos(e))

    def mouseDoubleClickEvent(self, e):
        self.x = self.y = 0.0
        self.update()
        self.changed.emit(self.rgb())


class TimecodeEdit(QLineEdit):
    """Código de tempo clicável: clique, digite (ex.: 1:02:03:04, 10204, +2s, -15) e Enter.
    Esc desiste. Enquanto não está em edição, mostra o tempo atual."""
    entered = pyqtSignal(str)

    def __init__(self, text="00:00:00:00"):
        super().__init__(text)
        self.setAlignment(Qt.AlignCenter)
        self.setFrame(False)
        self.setToolTip("Clique e digite um tempo para ir até ele.\n"
                        "Formatos: 01:02:03:04 · 10204 · 12.5s · +2s · -15 (quadros)")
        self.setStyleSheet("QLineEdit { background: transparent; } QLineEdit:focus { background: palette(base); }")
        self._shown = text
        self.returnPressed.connect(self._enter)

    def show_time(self, tc):
        self._shown = tc
        if not self.hasFocus():
            self.setText(tc)

    def _enter(self):
        self.entered.emit(self.text())
        self.clearFocus()
        self.setText(self._shown)

    def focusInEvent(self, e):
        super().focusInEvent(e)
        self.selectAll()

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        self.setText(self._shown)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.clearFocus()
            self.setText(self._shown)
            return
        super().keyPressEvent(e)
