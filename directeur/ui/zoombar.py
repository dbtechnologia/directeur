"""Barra de rolagem com zoom (horizontal ou vertical).

O polegar representa o trecho visível. Arrastar o meio rola; arrastar uma ponta estica ou
encolhe o polegar — isso é o zoom — com a ponta oposta ancorada. Duplo clique encaixa tudo.
A mesma barra serve ao tempo (horizontal) e às trilhas (vertical)."""
from ..qt import epos
from ..qt.QtCore import Qt, QRectF, pyqtSignal
from ..qt.QtGui import QPainter, QColor, QPen
from ..qt.QtWidgets import QWidget, QSizePolicy

from .tokens import T
from .. import theme


class ZoomScrollBar(QWidget):
    rangeChanged = pyqtSignal(float, float)     # início, fim visíveis (unidades do conteúdo)
    fitRequested = pyqtSignal()

    def __init__(self, orientation=Qt.Horizontal, parent=None):
        super().__init__(parent)
        self.orient = orientation
        self.total = 1.0
        self.a, self.b = 0.0, 1.0
        self.min_span = 0.01
        self.max_span = None           # None = total
        self._drag = None
        self.minimap = None            # função(painter, rect, total) opcional
        self.setMouseTracking(True)
        self._apply_tokens()
        T.changed.connect(self._apply_tokens)

    def _apply_tokens(self):
        th = max(8, int(T["handle"] * 1.9))
        if self.orient == Qt.Horizontal:
            self.setFixedHeight(th)
            self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        else:
            self.setFixedWidth(th)
            self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        self.update()

    # ---------- estado ----------
    def set_range(self, total, a, b, emit=False):
        self.total = max(1e-9, float(total))
        span = max(1e-9, b - a)
        a = max(0.0, min(a, self.total - min(span, self.total)))
        self.a, self.b = a, min(self.total, a + span) if span < self.total else self.total
        if span >= self.total:
            self.a, self.b = 0.0, self.total
        self.update()
        if emit:
            self.rangeChanged.emit(self.a, self.b)

    def _len(self):
        return self.width() if self.orient == Qt.Horizontal else self.height()

    def _px(self, v):
        return v / self.total * max(1, self._len())

    def _val(self, px):
        return px / max(1, self._len()) * self.total

    def _thumb(self):
        x0, x1 = self._px(self.a), self._px(self.b)
        if x1 - x0 < 14:                       # mínimo visual para agarrar
            c = (x0 + x1) / 2
            x0, x1 = c - 7, c + 7
        if self.orient == Qt.Horizontal:
            return QRectF(x0, 2, x1 - x0, self.height() - 4)
        return QRectF(2, x0, self.width() - 4, x1 - x0)

    # ---------- desenho ----------
    def paintEvent(self, e):
        c = theme.CURRENT
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        rad = min(r.width(), r.height()) / 2
        p.setPen(QPen(Qt.NoPen))
        p.setBrush(QColor(c.get("lane", "#262830")))
        p.drawRoundedRect(r, rad, rad)
        if self.minimap:
            p.save()
            p.setClipRect(r)
            self.minimap(p, r, self.total)
            p.restore()
        th = self._thumb()
        hot = self._drag is not None
        acc = QColor(c.get("accent", "#6C78F0"))
        body = QColor(acc)
        body.setAlpha(150 if hot else 110)
        p.setBrush(body)
        p.setPen(QPen(acc, 1.2))
        p.drawRoundedRect(th, rad - 1, rad - 1)
        # pegadores das pontas (zoom)
        p.setPen(QPen(QColor(255, 255, 255, 220), 1.6))
        g = max(3.0, min(6.0, rad))
        if self.orient == Qt.Horizontal:
            for x in (th.left() + g, th.right() - g):
                p.drawLine(int(x), int(th.top() + 3), int(x), int(th.bottom() - 3))
        else:
            for y in (th.top() + g, th.bottom() - g):
                p.drawLine(int(th.left() + 3), int(y), int(th.right() - 3), int(y))

    # ---------- interação ----------
    def _zone(self, pos):
        th = self._thumb()
        v = pos.x() if self.orient == Qt.Horizontal else pos.y()
        s, e = (th.left(), th.right()) if self.orient == Qt.Horizontal else (th.top(), th.bottom())
        grab = max(6.0, min(12.0, (e - s) / 4))
        if abs(v - s) <= grab:
            return "start"
        if abs(v - e) <= grab:
            return "end"
        if s < v < e:
            return "move"
        return "jump"

    def mousePressEvent(self, ev):
        pos = epos(ev)
        z = self._zone(pos)
        v = self._val(pos.x() if self.orient == Qt.Horizontal else pos.y())
        if z == "jump":                          # clique fora: centraliza ali
            span = self.b - self.a
            self.set_range(self.total, v - span / 2, v + span / 2, emit=True)
            z = "move"
        self._drag = (z, v, self.a, self.b)
        self.update()

    def mouseMoveEvent(self, ev):
        pos = epos(ev)
        if self._drag is None:
            z = self._zone(pos)
            if z in ("start", "end"):
                self.setCursor(Qt.SizeHorCursor if self.orient == Qt.Horizontal else Qt.SizeVerCursor)
            elif z == "move":
                self.setCursor(Qt.OpenHandCursor)
            else:
                self.setCursor(Qt.ArrowCursor)
            return
        z, v0, a0, b0 = self._drag
        v = self._val(pos.x() if self.orient == Qt.Horizontal else pos.y())
        d = v - v0
        maxs = self.max_span or self.total
        if z == "move":
            span = b0 - a0
            a = max(0.0, min(self.total - span, a0 + d))
            self.a, self.b = a, a + span
        elif z == "start":
            a = min(max(0.0, a0 + d), b0 - self.min_span)
            a = max(a, b0 - maxs)
            self.a, self.b = a, b0
        elif z == "end":
            b = max(min(self.total, b0 + d), a0 + self.min_span)
            b = min(b, a0 + maxs)
            self.a, self.b = a0, b
        self.update()
        self.rangeChanged.emit(self.a, self.b)

    def mouseReleaseEvent(self, ev):
        self._drag = None
        self.update()

    def mouseDoubleClickEvent(self, ev):
        self.fitRequested.emit()

    def wheelEvent(self, ev):
        d = ev.angleDelta().y() or ev.angleDelta().x()
        span = self.b - self.a
        step = span * 0.12 * (-1 if d > 0 else 1)
        self.set_range(self.total, self.a + step, self.b + step, emit=True)
