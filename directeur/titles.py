"""Desenha títulos como PNG transparente (usado na pré-visualização e na exportação)."""
import hashlib
import json
import os

from .qt.QtCore import Qt, QRectF
from .qt.QtGui import QImage, QPainter, QFont, QColor, QFontMetricsF, QPainterPath, QPen, QGuiApplication

from .media import cache_dir

POSITIONS = [("top", "Topo"), ("center", "Centro"), ("lower", "Terço inferior"), ("bottom", "Rodapé")]
ANIMATIONS = [("none", "Nenhuma"), ("slide_up", "Subir suavemente"), ("slide_left", "Entrar pela direita"),
              ("slide_right", "Entrar pela esquerda"), ("roll", "Créditos rolando")]
BACKGROUNDS = [("none", "Nenhum"), ("shadow", "Sombra"), ("outline", "Contorno"),
               ("box", "Caixa"), ("band", "Faixa inteira")]


def _ensure_app():
    if QGuiApplication.instance() is None:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        _ensure_app.app = QGuiApplication([])


def title_png(title, width, height, roll=False):
    """Retorna o caminho de um PNG RGBA com o título: width×height, ou mais alto quando
    `roll` (créditos rolando de baixo para cima)."""
    _ensure_app()
    key = json.dumps([title.text, title.font, title.size, title.color, title.bold, title.italic,
                      title.position, title.background, width, height, roll], ensure_ascii=False)
    path = os.path.join(cache_dir(), "title-" + hashlib.sha1(key.encode()).hexdigest() + ".png")
    if os.path.exists(path):
        return path
    font = QFont(title.font)
    font.setPixelSize(max(8, int(height * title.size)))
    font.setBold(bool(title.bold))
    font.setItalic(bool(title.italic))
    fm = QFontMetricsF(font)
    lines = (title.text or " ").split("\n")
    lh = fm.lineSpacing()
    tw = max(fm.horizontalAdvance(l) for l in lines)
    th = lh * len(lines)
    margin = height * 0.06
    img_h = height
    if roll:
        img_h = int(th + font.pixelSize() * 1.2) // 2 * 2 + 2
    img = QImage(width, img_h, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)
    p.setFont(font)
    if roll:
        y0 = font.pixelSize() * 0.6
    elif title.position == "top":
        y0 = margin
    elif title.position == "lower":
        y0 = height * 0.72 - th / 2
    elif title.position == "bottom":
        y0 = height - margin - th
    else:
        y0 = (height - th) / 2
    pad = font.pixelSize() * 0.35
    if title.background == "band":
        p.fillRect(QRectF(0, y0 - pad, width, th + 2 * pad), QColor(0, 0, 0, 170))
    elif title.background == "box":
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(0, 0, 0, 170))
        p.drawRoundedRect(QRectF((width - tw) / 2 - pad * 1.5, y0 - pad, tw + pad * 3, th + 2 * pad),
                          pad, pad)
    color = QColor(title.color)
    for i, line in enumerate(lines):
        w = fm.horizontalAdvance(line)
        x = (width - w) / 2
        y = y0 + i * lh + fm.ascent()
        if title.background in ("shadow", "outline"):
            tp = QPainterPath()
            tp.addText(x, y, font, line)
            if title.background == "shadow":
                off = max(2.0, font.pixelSize() * 0.06)
                p.fillPath(tp.translated(off, off), QColor(0, 0, 0, 180))
            else:
                p.strokePath(tp, QPen(QColor(0, 0, 0, 230), max(2.0, font.pixelSize() * 0.08),
                                        Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.fillPath(tp, color)
        else:
            p.setPen(color)
            p.drawText(QRectF(x, y - fm.ascent(), w + 2, lh), Qt.AlignLeft, line)
    p.end()
    img.save(path, "PNG")
    return path
