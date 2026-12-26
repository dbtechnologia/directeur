"""Widgets próprios: roda de cor, curvas de cor, quadro para máscaras e rastreamento, código de tempo."""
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


# ---------------------------------------------------------------------------
# Editor visual de curvas de cor (vindo da linha 0.5.0 de 07/12)
# ---------------------------------------------------------------------------

CURVE_COLORS = {"master": QColor(235, 235, 235), "r": QColor(240, 80, 80),
                "g": QColor(90, 210, 110), "b": QColor(90, 140, 250)}


def curve_eval(pts, x):
    """Interpolação monótona (Fritsch-Carlson) pelos pontos; igual em espírito ao filtro curves."""
    pts = sorted(pts)
    if not pts:
        return x
    if x <= pts[0][0]:
        return pts[0][1]
    if x >= pts[-1][0]:
        return pts[-1][1]
    n = len(pts)
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    d = [(ys[i + 1] - ys[i]) / max(1e-9, xs[i + 1] - xs[i]) for i in range(n - 1)]
    m = [d[0]] + [0.0 if d[i - 1] * d[i] <= 0 else (d[i - 1] + d[i]) / 2 for i in range(1, n - 1)] + [d[-1]]
    i = next(k for k in range(n - 1) if xs[k] <= x <= xs[k + 1])
    h = xs[i + 1] - xs[i]
    t = (x - xs[i]) / h
    h00, h10 = 2 * t ** 3 - 3 * t ** 2 + 1, t ** 3 - 2 * t ** 2 + t
    h01, h11 = -2 * t ** 3 + 3 * t ** 2, t ** 3 - t ** 2
    return max(0.0, min(1.0, h00 * ys[i] + h10 * h * m[i] + h01 * ys[i + 1] + h11 * h * m[i + 1]))


class CurveEditor(QWidget):
    """Curvas de cor: clique para criar ponto, arraste para mover, botão direito ou
    duplo clique num ponto para apagar. Canal: geral (luma), vermelho, verde, azul."""
    changed = pyqtSignal(dict)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.curves = {}
        self.channel = "master"
        self._drag = None
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setToolTip("Clique para criar um ponto e arraste-o. Botão direito apaga o ponto.")
        from .ui.tokens import T
        T.changed.connect(lambda *_: self._retoken())
        self._retoken()

    def _retoken(self):
        # quadrado de 5 linhas do token "row": 100 px no micro, 140 no padrão, 190 no ultra
        from .ui.tokens import T
        side = T["row"] * 5
        self.setMinimumSize(side, side)
        self.updateGeometry()

    def sizeHint(self):
        from .qt.QtCore import QSize
        from .ui.tokens import T
        return QSize(T["row"] * 8, T["row"] * 7)

    def set_curves(self, curves):
        self.curves = {k: [list(p) for p in v] for k, v in (curves or {}).items()}
        self.update()

    def set_channel(self, ch):
        self.channel = ch
        self.update()

    def reset_channel(self):
        self.curves.pop(self.channel, None)
        self.update()
        self.changed.emit(self.value())

    def value(self):
        return {k: sorted(v) for k, v in self.curves.items() if v and
                any(abs(x - y) > 1e-3 for x, y in v)}

    def _pts(self):
        return self.curves.setdefault(self.channel, [[0.0, 0.0], [1.0, 1.0]])

    def _box(self):
        s = min(self.width(), self.height()) - 12
        return QRectF((self.width() - s) / 2, 6, s, s)

    def _to_px(self, x, y):
        r = self._box()
        return QPointF(r.left() + x * r.width(), r.bottom() - y * r.height())

    def _from_px(self, pos):
        r = self._box()
        return (max(0.0, min(1.0, (pos.x() - r.left()) / r.width())),
                max(0.0, min(1.0, (r.bottom() - pos.y()) / r.height())))

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = self._box()
        p.fillRect(r, QColor(22, 22, 24))
        p.setPen(QPen(QColor(60, 60, 64), 1))
        for k in range(1, 4):
            p.drawLine(QPointF(r.left() + r.width() * k / 4, r.top()),
                       QPointF(r.left() + r.width() * k / 4, r.bottom()))
            p.drawLine(QPointF(r.left(), r.top() + r.height() * k / 4),
                       QPointF(r.right(), r.top() + r.height() * k / 4))
        p.setPen(QPen(QColor(80, 80, 85), 1, Qt.DashLine))
        p.drawLine(r.bottomLeft(), r.topRight())
        for ch in ("master", "r", "g", "b"):
            pts = self.curves.get(ch)
            if not pts and ch != self.channel:
                continue
            pts = pts or [[0.0, 0.0], [1.0, 1.0]]
            active = ch == self.channel
            col = QColor(CURVE_COLORS[ch])
            if not active:
                col.setAlpha(90)
            p.setPen(QPen(col, 2 if active else 1))
            prev = None
            for k in range(0, 101):
                x = k / 100
                q = self._to_px(x, curve_eval(pts, x))
                if prev is not None:
                    p.drawLine(prev, q)
                prev = q
            if active:
                p.setBrush(QColor(20, 20, 20))
                for x, y in pts:
                    p.drawEllipse(self._to_px(x, y), 4.5, 4.5)
        p.setPen(QColor(150, 150, 155))
        p.drawRect(r)

    def _nearest(self, pos):
        best, bd = None, 10.0
        for i, (x, y) in enumerate(self._pts()):
            q = self._to_px(x, y)
            dd = math.hypot(q.x() - pos.x(), q.y() - pos.y())
            if dd < bd:
                best, bd = i, dd
        return best

    def mousePressEvent(self, e):
        pts = self._pts()
        i = self._nearest(epos(e))
        if e.button() == Qt.RightButton:
            if i is not None and 0 < i < len(pts) - 1:
                pts.pop(i)
                self.update()
                self.changed.emit(self.value())
            return
        if i is None:
            x, y = self._from_px(epos(e))
            pts.append([x, y])
            pts.sort()
            i = pts.index([x, y])
        self._drag = i
        self.update()

    def mouseMoveEvent(self, e):
        if self._drag is None:
            return
        pts = self._pts()
        i = self._drag
        x, y = self._from_px(epos(e))
        lo = pts[i - 1][0] + 0.01 if i > 0 else 0.0
        hi = pts[i + 1][0] - 0.01 if i < len(pts) - 1 else 1.0
        if i == 0:
            hi = min(hi, 0.5)
        if i == len(pts) - 1:
            lo = max(lo, 0.5)
        pts[i] = [round(max(lo, min(hi, x)), 4), round(y, 4)]
        self.update()
        self.changed.emit(self.value())

    def mouseReleaseEvent(self, e):
        if self._drag is not None:
            self._drag = None
            self.changed.emit(self.value())

    def mouseDoubleClickEvent(self, e):
        pts = self._pts()
        i = self._nearest(epos(e))
        if i is not None and 0 < i < len(pts) - 1:
            pts.pop(i)
            self.update()
            self.changed.emit(self.value())


# ---------------------------------------------------------------------------
# Quadro para desenhar máscaras e marcar a região do rastreamento
# ---------------------------------------------------------------------------

class FrameCanvas(QWidget):
    """Mostra um quadro. mode="poly": clique acrescenta pontos (arraste move, botão direito
    apaga). mode="rect": arraste para marcar um retângulo. Coordenadas normalizadas 0..1."""
    changed = pyqtSignal()

    def __init__(self, pixmap, mode="poly", parent=None):
        super().__init__(parent)
        self.pm = pixmap
        self.mode = mode
        self.points = []           # poly
        self.rect = None           # (x0, y0, x1, y1)
        self.path_points = []      # trajetória do rastreamento (só desenho)
        self._drag = None
        self.setMinimumSize(320, 180)
        self.setCursor(Qt.CrossCursor)

    def _img_rect(self):
        if self.pm is None or self.pm.isNull():
            return QRectF(0, 0, self.width(), self.height())
        ar = self.pm.width() / max(1, self.pm.height())
        w, h = self.width(), self.height()
        if w / h > ar:
            iw, ih = h * ar, h
        else:
            iw, ih = w, w / ar
        return QRectF((w - iw) / 2, (h - ih) / 2, iw, ih)

    def _norm(self, pos):
        r = self._img_rect()
        return (max(0.0, min(1.0, (pos.x() - r.left()) / r.width())),
                max(0.0, min(1.0, (pos.y() - r.top()) / r.height())))

    def _px(self, x, y):
        r = self._img_rect()
        return QPointF(r.left() + x * r.width(), r.top() + y * r.height())

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(10, 10, 10))
        r = self._img_rect()
        if self.pm is not None and not self.pm.isNull():
            p.drawPixmap(r, self.pm, QRectF(self.pm.rect()))
        if self.mode == "poly" and self.points:
            from .render import smooth_path
            path = smooth_path(self.points, r.width(), r.height())
            path.translate(r.left(), r.top())
            if len(self.points) >= 3:
                p.setBrush(QColor(255, 196, 64, 60))
            p.setPen(QPen(QColor(255, 196, 64), 2))
            p.drawPath(path)
            p.setBrush(QColor(20, 20, 20))
            for x, y in self.points:
                p.drawEllipse(self._px(x, y), 5, 5)
        if self.mode == "rect" and self.rect:
            x0, y0, x1, y1 = self.rect
            p.setPen(QPen(QColor(255, 196, 64), 2))
            p.setBrush(QColor(255, 196, 64, 40))
            p.drawRect(QRectF(self._px(min(x0, x1), min(y0, y1)), self._px(max(x0, x1), max(y0, y1))))
        if self.path_points:
            p.setPen(QPen(QColor(90, 200, 255), 2))
            prev = None
            for x, y in self.path_points:
                q = self._px(x, y)
                if prev is not None:
                    p.drawLine(prev, q)
                prev = q

    def _nearest(self, pos):
        best, bd = None, 9.0
        for i, (x, y) in enumerate(self.points):
            q = self._px(x, y)
            dd = math.hypot(q.x() - pos.x(), q.y() - pos.y())
            if dd < bd:
                best, bd = i, dd
        return best

    def mousePressEvent(self, e):
        x, y = self._norm(epos(e))
        if self.mode == "rect":
            self.rect = (x, y, x, y)
            self._drag = "rect"
        else:
            i = self._nearest(epos(e))
            if e.button() == Qt.RightButton:
                if i is not None:
                    self.points.pop(i)
            elif i is not None:
                self._drag = i
            else:
                self.points.append([round(x, 4), round(y, 4)])
                self._drag = len(self.points) - 1
        self.update()
        self.changed.emit()

    def mouseMoveEvent(self, e):
        if self._drag is None:
            return
        x, y = self._norm(epos(e))
        if self._drag == "rect":
            self.rect = (self.rect[0], self.rect[1], x, y)
        else:
            self.points[self._drag] = [round(x, 4), round(y, 4)]
        self.update()
        self.changed.emit()

    def mouseReleaseEvent(self, e):
        self._drag = None

    def box(self):
        """(cx, cy, w, h) normalizado do retângulo marcado, ou None."""
        if not self.rect:
            return None
        x0, y0, x1, y1 = self.rect
        w, h = abs(x1 - x0), abs(y1 - y0)
        if w < 0.01 or h < 0.01:
            return None
        return ((x0 + x1) / 2, (y0 + y1) / 2, w, h)
