"""Ícones do Directeur desenhados em vetor (traço único, cantos arredondados, no estilo pouOS).
São gerados na hora, na cor do tema, e ficam nítidos de 144p a 4K."""
import math

from ..qt.QtCore import Qt, QPointF, QRectF
from ..qt.QtGui import QIcon, QPixmap, QPainter, QPen, QColor, QPainterPath, QPolygonF
from ..qt.QtWidgets import QApplication

from .. import theme


def _pen(p, s, col):
    pen = QPen(col, max(1.2, s * 0.085))
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.NoBrush)


def _draw(name, p, s, col):
    _pen(p, s, col)
    m = s * 0.16
    r = QRectF(m, m, s - 2 * m, s - 2 * m)
    cx, cy = s / 2, s / 2
    if name == "play":
        p.setBrush(col)
        p.setPen(Qt.NoPen)
        p.drawPolygon(QPolygonF([QPointF(s * .32, s * .2), QPointF(s * .8, s * .5), QPointF(s * .32, s * .8)]))
    elif name == "pause":
        p.setBrush(col)
        p.setPen(Qt.NoPen)
        p.drawRoundedRect(QRectF(s * .28, s * .2, s * .15, s * .6), 2, 2)
        p.drawRoundedRect(QRectF(s * .57, s * .2, s * .15, s * .6), 2, 2)
    elif name in ("prev", "next", "start", "end"):
        p.setBrush(col)
        p.setPen(Qt.NoPen)
        flip = name in ("prev", "start")
        pts = [(.3, .25), (.62, .5), (.3, .75)] if not flip else [(.7, .25), (.38, .5), (.7, .75)]
        p.drawPolygon(QPolygonF([QPointF(x * s, y * s) for x, y in pts]))
        bx = .66 if not flip else .24
        if name in ("start", "end"):
            p.drawRoundedRect(QRectF(bx * s, s * .25, s * .1, s * .5), 1.5, 1.5)
        else:
            pts2 = [(x + (.18 if not flip else -.18), y) for x, y in pts]
            p.drawPolygon(QPolygonF([QPointF(x * s, y * s) for x, y in pts2]))
    elif name == "viewer":
        p.drawRoundedRect(r, s * .12, s * .12)
        p.setBrush(col)
        p.setPen(Qt.NoPen)
        p.drawPolygon(QPolygonF([QPointF(s * .43, s * .36), QPointF(s * .64, s * .5), QPointF(s * .43, s * .64)]))
    elif name == "timeline":
        for i, (x0, x1) in enumerate(((.18, .62), (.34, .82), (.18, .5))):
            y = s * (.3 + i * .2)
            p.drawLine(QPointF(s * x0, y), QPointF(s * x1, y))
    elif name == "library":
        g = (s - 2 * m) / 2 - s * .04
        for i in range(2):
            for j in range(2):
                p.drawRoundedRect(QRectF(m + i * (g + s * .08), m + j * (g + s * .08), g, g), s * .06, s * .06)
    elif name == "effects":
        path = QPainterPath()
        for k in range(8):
            a = math.pi / 4 * k - math.pi / 2
            rr = s * (.36 if k % 2 == 0 else .14)
            pt = QPointF(cx + rr * math.cos(a), cy + rr * math.sin(a))
            path.moveTo(pt) if k == 0 else path.lineTo(pt)
        path.closeSubpath()
        p.drawPath(path)
    elif name == "transitions":
        p.drawRoundedRect(QRectF(s * .14, s * .22, s * .44, s * .44), s * .06, s * .06)
        p.drawRoundedRect(QRectF(s * .42, s * .34, s * .44, s * .44), s * .06, s * .06)
    elif name == "audio":
        for i, h in enumerate((.18, .36, .5, .3, .14)):
            x = s * (.22 + i * .14)
            p.drawLine(QPointF(x, cy - s * h / 2), QPointF(x, cy + s * h / 2))
    elif name == "titles":
        p.drawLine(QPointF(s * .24, s * .26), QPointF(s * .76, s * .26))
        p.drawLine(QPointF(cx, s * .26), QPointF(cx, s * .78))
    elif name == "inspector":
        p.drawEllipse(r)
        p.drawLine(QPointF(cx, s * .45), QPointF(cx, s * .7))
        p.setBrush(col)
        p.drawEllipse(QPointF(cx, s * .32), s * .03, s * .03)
    elif name == "scopes":
        p.drawRoundedRect(r, s * .1, s * .1)
        path = QPainterPath(QPointF(s * .22, s * .6))
        for k in range(1, 9):
            x = s * (.22 + k * .07)
            path.lineTo(QPointF(x, cy + math.sin(k * 1.3) * s * .16))
        p.drawPath(path)
    elif name in ("volume", "mute"):
        p.setBrush(col)
        p.setPen(Qt.NoPen)
        p.drawPolygon(QPolygonF([QPointF(s * .16, s * .4), QPointF(s * .3, s * .4), QPointF(s * .5, s * .22),
                                 QPointF(s * .5, s * .78), QPointF(s * .3, s * .6), QPointF(s * .16, s * .6)]))
        _pen(p, s, col)
        if name == "volume":
            p.drawArc(QRectF(s * .38, s * .34, s * .24, s * .32), -60 * 16, 120 * 16)
            p.drawArc(QRectF(s * .36, s * .22, s * .4, s * .56), -60 * 16, 120 * 16)
        else:
            p.drawLine(QPointF(s * .62, s * .38), QPointF(s * .84, s * .62))
            p.drawLine(QPointF(s * .84, s * .38), QPointF(s * .62, s * .62))
    elif name == "loop":
        p.drawArc(QRectF(s * .2, s * .28, s * .6, s * .44), 30 * 16, 300 * 16)
        p.setBrush(col)
        p.setPen(Qt.NoPen)
        p.drawPolygon(QPolygonF([QPointF(s * .74, s * .18), QPointF(s * .86, s * .36), QPointF(s * .64, s * .38)]))
    elif name == "fullscreen":
        for (x, y, dx, dy) in ((.2, .2, 1, 1), (.8, .2, -1, 1), (.2, .8, 1, -1), (.8, .8, -1, -1)):
            p.drawLine(QPointF(s * x, s * y), QPointF(s * (x + .18 * dx), s * y))
            p.drawLine(QPointF(s * x, s * y), QPointF(s * x, s * (y + .18 * dy)))
    elif name == "angles":
        for (x, y) in ((.16, .2), (.54, .2), (.16, .56), (.54, .56)):
            p.drawRoundedRect(QRectF(s * x, s * y, s * .3, s * .24), s * .03, s * .03)
    elif name == "mixer":
        for k, y in ((.28, .62), (.5, .38), (.72, .54)):
            p.drawLine(QPointF(s * k, s * .2), QPointF(s * k, s * .8))
            p.drawRoundedRect(QRectF(s * (k - .08), s * (y - .06), s * .16, s * .12), s * .03, s * .03)
    elif name == "menu":
        for k in (.32, .5, .68):
            p.drawLine(QPointF(s * .24, s * k), QPointF(s * .76, s * k))
    elif name == "blade":
        p.drawEllipse(QPointF(s * .3, s * .7), s * .1, s * .1)
        p.drawEllipse(QPointF(s * .3, s * .3), s * .1, s * .1)
        p.drawLine(QPointF(s * .38, s * .64), QPointF(s * .8, s * .26))
        p.drawLine(QPointF(s * .38, s * .36), QPointF(s * .8, s * .74))
    elif name == "plus":
        p.drawLine(QPointF(cx, s * .24), QPointF(cx, s * .76))
        p.drawLine(QPointF(s * .24, cy), QPointF(s * .76, cy))
    elif name == "fit":
        p.drawLine(QPointF(s * .2, cy), QPointF(s * .8, cy))
        p.drawPolyline(QPolygonF([QPointF(s * .32, s * .38), QPointF(s * .2, cy), QPointF(s * .32, s * .62)]))
        p.drawPolyline(QPolygonF([QPointF(s * .68, s * .38), QPointF(s * .8, cy), QPointF(s * .68, s * .62)]))
    elif name == "magnet":
        path = QPainterPath(QPointF(s * .26, s * .24))
        path.lineTo(QPointF(s * .26, s * .52))
        path.arcTo(QRectF(s * .26, s * .3, s * .48, s * .46), 180, 180)
        path.lineTo(QPointF(s * .74, s * .24))
        p.drawPath(path)
    elif name == "maximize":
        p.drawPolyline(QPolygonF([QPointF(s * .56, s * .2), QPointF(s * .8, s * .2), QPointF(s * .8, s * .44)]))
        p.drawPolyline(QPolygonF([QPointF(s * .44, s * .8), QPointF(s * .2, s * .8), QPointF(s * .2, s * .56)]))


def icon(name, color=None, size=64):
    col = QColor(color or theme.CURRENT.get("text", "#E6E7EC"))
    app = QApplication.instance()
    dpr = app.devicePixelRatio() if app is not None else 1.0
    px = int(size * max(1.0, dpr))
    pm = QPixmap(px, px)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    _draw(name, p, px, col)
    p.end()
    pm.setDevicePixelRatio(max(1.0, dpr))
    return QIcon(pm)
