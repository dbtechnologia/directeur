"""Linha do tempo do Directeur.

Trilhas, de cima para baixo: T (títulos), Vn…V2 (sobreposição), V1 (principal, magnética),
A1…An (áudio). Códigos internos de trilha: T = -2, V1 = -1, Vk = -(k+1) (V2 = -3), Ak = k-1.

Zoom nos dois eixos pelas barras de rolagem com zoom (ui/zoombar.py), pelos deslizantes,
por Ctrl+roda (tempo) e Alt+roda (trilhas). Transições são objetos: clique para selecionar,
arraste as bordas para mudar a duração, botão direito para trocar o tipo. Tudo que tem
tamanho vem do sistema de design (ui/tokens.py)."""
import math

from .qt import epos, gpos
from .qt.QtCore import Qt, QRectF, QPointF, pyqtSignal, QPoint, QSize
from .qt.QtGui import QColor, QPainter, QPen, QFont, QPolygonF, QPainterPath, QBrush
from .qt.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QSlider, QLabel, QToolButton,
                           QCheckBox, QSizePolicy, QMenu)

from . import model
from . import theme
from .model import MIN_CLIP, Title
from .media import WAVE_RATE
from .ui.tokens import T
from .ui.zoombar import ZoomScrollBar
from .ui.browser import EFFECT_MIME, TRANSITION_MIME
from .ui.icons import icon

MEDIA_MIME = "application/x-directeur-media"
EDGE_PX = 7
SNAP_PX = 9
GAP = 3

C_VCLIP = QColor(56, 104, 160)
C_ACLIP = QColor(52, 132, 92)
C_IMGCLIP = QColor(140, 96, 160)
C_TITLE = QColor(176, 120, 40)
C_V2CLIP = QColor(40, 140, 150)
C_SEL = QColor(255, 196, 64)
C_PLAYHEAD = QColor(235, 70, 70)
C_MARKER = QColor(90, 170, 255)
LABEL_COLORS = {"": None, "vermelho": "#d9534f", "laranja": "#e8913a", "amarelo": "#d9b520",
                "verde": "#4caf50", "azul": "#3b82f6", "roxo": "#8b5cf6", "cinza": "#7a7f8c"}


def fmt_tc(t, fps=30):
    t = max(0.0, t)
    f = int(round(t * float(fps)))
    fpsi = max(1, int(round(float(fps))))
    fr = f % fpsi
    s = f // fpsi
    return f"{s // 3600:02d}:{(s // 60) % 60:02d}:{s % 60:02d}:{fr:02d}"


def parse_tc(text, fps=30, current=0.0):
    """Interpreta o que o usuário digitou no código de tempo.

    • "01:02:03:04" → hh:mm:ss:qq (partes faltando à esquerda valem 0)
    • "10204" (só dígitos) → preenchido da direita: 00:01:02:04
    • "12.5" ou "12,5s" → segundos
    • "+2s", "-10" (quadros), "+1:00" → relativo ao tempo atual
    Retorna segundos ou None."""
    t = (text or "").strip().lower().replace(" ", "")
    if not t:
        return None
    rel = 0
    if t[0] in "+-":
        rel = 1 if t[0] == "+" else -1
        t = t[1:]
    fpsf = float(fps) or 30.0
    fpsi = max(1, int(round(fpsf)))
    try:
        if t.endswith("s") or "." in t or "," in t:
            v = float(t.rstrip("s").replace(",", "."))
        elif ":" in t or ";" in t:
            parts = [int(x or 0) for x in t.replace(";", ":").split(":")][-4:]
            parts = [0] * (4 - len(parts)) + parts
            h, m, sec, fr = parts
            v = h * 3600 + m * 60 + sec + min(fr, fpsi - 1) / fpsf
        elif t.isdigit():
            if rel:
                v = int(t) / fpsf
            else:
                d = t[-8:].rjust(8, "0")
                h, m, sec, fr = int(d[0:2]), int(d[2:4]), int(d[4:6]), int(d[6:8])
                v = h * 3600 + m * 60 + sec + min(fr, fpsi - 1) / fpsf
        else:
            return None
    except ValueError:
        return None
    return max(0.0, current + rel * v) if rel else max(0.0, v)


def code_of(name):
    if name == "T":
        return -2
    if name == "V1":
        return -1
    if name.startswith("V"):
        return -(int(name[1:]) + 1)
    return int(name[1:]) - 1


def name_of(code):
    if code == -2:
        return "T"
    if code == -1:
        return "V1"
    if code <= -3:
        return f"V{-code - 1}"
    return f"A{code + 1}"


class TimelineView(QWidget):
    playheadMoved = pyqtSignal(float)
    selectionChanged = pyqtSignal(object)   # id do clipe, "tr:<id>" para transição, ou None
    edited = pyqtSignal()
    message = pyqtSignal(str)
    zoomChanged = pyqtSignal()
    contextRequested = pyqtSignal(object, object)    # alvo, QPoint global
    effectDropped = pyqtSignal(str, str)             # id do clipe, id do efeito
    transitionDropped = pyqtSignal(str, str)         # id do clipe (o da direita do corte), tipo

    def __init__(self, project, history, parent=None):
        super().__init__(parent)
        self.project = project
        self.history = history
        self.pps = 60.0
        self.offset = 0.0
        self.voffset = 0.0
        self.vzoom = 1.0
        self.playhead = 0.0
        self.selected = None
        self.extra = set()          # seleção múltipla (Ctrl/Shift+clique)
        self.snap = True
        self.thumbs = {}
        self.waves = {}
        self.cache = None
        self._drag = None
        self._drop_hint = None
        self._hover_cut = None
        self.setMouseTracking(True)
        self.setAcceptDrops(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMinimumHeight(60)
        T.changed.connect(self.update)

    # ---------------------------------------------------------------- geometria
    @property
    def header_w(self):
        return T["header"]

    @property
    def ruler_h(self):
        return T["ruler"]

    def lanes(self):
        return ["T"] + self.project.track_names()

    def lane_height(self, name):
        base = T["track"] * self.vzoom
        default = {"T": 0.5, "V1": 1.15}.get(name, 0.9 if name.startswith("V") else 0.75)
        tr = self.project.tracks.get(name)
        f = tr.get("height", 1.0) if tr else 1.0
        return max(14.0, base * default * f)

    def content_height(self):
        return sum(self.lane_height(n) + GAP for n in self.lanes()) + GAP

    def lane_top(self, name):
        y = self.ruler_h + GAP - self.voffset
        for n in self.lanes():
            if n == name:
                return y
            y += self.lane_height(n) + GAP
        return y

    def lane_rect(self, code):
        name = name_of(code) if isinstance(code, int) else code
        return QRectF(0, self.lane_top(name), self.width(), self.lane_height(name))

    def lane_at(self, y):
        if y < self.ruler_h:
            return None
        yy = self.ruler_h + GAP - self.voffset
        last = None
        for n in self.lanes():
            h = self.lane_height(n)
            if yy - GAP / 2 <= y < yy + h + GAP / 2:
                return code_of(n)
            yy += h + GAP
            last = n
        return code_of(last) if last else None

    def x_of(self, t):
        return self.header_w + (t - self.offset) * self.pps

    def t_of(self, x):
        return max(0.0, (x - self.header_w) / self.pps + self.offset)

    def visible_span(self):
        return max(0.1, (self.width() - self.header_w) / self.pps)

    def clip_rects(self):
        out = []
        p = self.project
        vr = self.lane_rect(-1)
        for c, s in p.storyline_layout():
            out.append((c, QRectF(self.x_of(s), vr.top(), c.duration * self.pps, vr.height()), -1))
        for c in p.overlay:
            r = self.lane_rect(-(c.lane + 3))
            out.append((c, QRectF(self.x_of(c.start), r.top(), c.duration * self.pps, r.height()), -(c.lane + 3)))
        for c in p.audio:
            r = self.lane_rect(c.lane)
            out.append((c, QRectF(self.x_of(c.start), r.top(), c.duration * self.pps, r.height()), c.lane))
        tr = self.lane_rect(-2)
        for c in p.titles:
            out.append((c, QRectF(self.x_of(c.start), tr.top(), c.duration * self.pps, tr.height()), -2))
        return out

    def transition_rects(self):
        out = []
        vr = self.lane_rect(-1)
        for i, (c, s) in enumerate(self.project.storyline_layout()):
            if i and c.transition > 0:
                h = max(10.0, vr.height() * 0.42)
                out.append((c, QRectF(self.x_of(s), vr.center().y() - h / 2 + vr.height() * 0.12,
                                      max(6.0, c.transition * self.pps), h)))
        return out

    def cut_points(self):
        """[(clipe da direita, tempo do corte)] na V1 sem transição."""
        out = []
        for i, (c, s) in enumerate(self.project.storyline_layout()):
            if i and c.transition <= 0:
                out.append((c, s))
        return out

    def hit(self, pos):
        found = None
        for c, r, lane in self.clip_rects():
            if r.adjusted(-EDGE_PX / 2, 0, EDGE_PX / 2, 0).contains(pos):
                edge = None
                if abs(pos.x() - r.left()) <= EDGE_PX:
                    edge = "left"
                elif abs(pos.x() - r.right()) <= EDGE_PX:
                    edge = "right"
                found = (c, r, lane, edge)
                if r.contains(pos):
                    break
        return found

    def hit_transition(self, pos):
        for c, r in self.transition_rects():
            if r.adjusted(-4, -2, 4, 2).contains(pos):
                edge = None
                if abs(pos.x() - r.left()) <= 5:
                    edge = "left"
                elif abs(pos.x() - r.right()) <= 5:
                    edge = "right"
                return c, r, edge
        return None

    def header_hit(self, pos):
        """Botões do cabeçalho de trilha: ('mute'|'solo'|'lock'|'resize'|'name', nome)."""
        if pos.x() > self.header_w or pos.y() < self.ruler_h:
            return None
        code = self.lane_at(pos.y())
        if code is None:
            return None
        name = name_of(code)
        r = self.lane_rect(code)
        if abs(pos.y() - r.bottom()) <= 4 and name != "T":
            return ("resize", name)
        for kind, br in self._header_buttons(name, r):
            if br.contains(pos):
                return (kind, name)
        return ("name", name)

    def _header_buttons(self, name, r):
        if name == "T" or T.tiny:
            return []
        s = min(18.0, max(12.0, r.height() * 0.4))
        y = r.top() + (r.height() - s) / 2 if r.height() < 2.6 * s else r.bottom() - s - 4
        x = self.header_w - 6 - s
        out = []
        kinds = ["lock", "solo", "mute"] if name.startswith("A") or name == "V1" else ["lock", "mute"]
        for k in kinds:
            out.append((k, QRectF(x, y, s, s)))
            x -= s + 3
        return out

    def is_locked(self, code):
        return self.project.tracks.get(name_of(code), {}).get("lock", False)

    # ---------------------------------------------------------------- utilidades
    def set_playhead(self, t, emit=True):
        self.playhead = max(0.0, t)
        self.update()
        if emit:
            self.playheadMoved.emit(self.playhead)

    follow = "page"     # durante a reprodução: page (salta de página), center (rola contínuo), off

    def ensure_visible(self, t, playing=False):
        vis = self.visible_span()
        if playing and self.follow == "off":
            return
        if playing and self.follow == "center":
            off = max(0.0, t - vis * 0.5)
            if abs(off - self.offset) > 1e-4:
                self.offset = off
                self.zoomChanged.emit()
                self.update()
            return
        if t < self.offset or t > self.offset + vis * 0.95:
            self.offset = max(0.0, t - vis * 0.1)
            self.zoomChanged.emit()
            self.update()

    def select(self, cid, add=False):
        if add and cid and self.selected:
            if cid in self.extra:
                self.extra.discard(cid)
            elif cid != self.selected:
                self.extra.add(cid)
            self.update()
            return
        self.extra.clear()
        if cid != self.selected:
            self.selected = cid
            self.selectionChanged.emit(cid)
        self.update()

    def selection(self):
        out = [self.selected] if self.selected else []
        return out + [x for x in self.extra if x != self.selected]

    def set_zoom(self, pps, anchor_t=None):
        pps = max(1.0, min(1200.0, pps))
        if anchor_t is None:
            anchor_t = self.playhead
        ax = self.x_of(anchor_t)
        self.pps = pps
        self.offset = max(0.0, anchor_t - (ax - self.header_w) / pps)
        self.zoomChanged.emit()
        self.update()

    def set_vzoom(self, z, anchor_y=None):
        z = max(0.35, min(5.0, z))
        if anchor_y is None:
            anchor_y = self.height() / 2
        cy = anchor_y + self.voffset - self.ruler_h
        ratio = z / self.vzoom
        self.vzoom = z
        self.voffset = max(0.0, cy * ratio - (anchor_y - self.ruler_h))
        self.clamp_v()
        self.zoomChanged.emit()
        self.update()

    def clamp_v(self):
        view = max(1.0, self.height() - self.ruler_h)
        self.voffset = max(0.0, min(self.voffset, max(0.0, self.content_height() - view)))

    def zoom_to_fit(self):
        d = max(self.project.duration(), 5.0)
        self.offset = 0.0
        self.pps = max(1.0, (self.width() - self.header_w - 20) / d)
        self.zoomChanged.emit()
        self.update()

    def fit_tracks(self):
        view = max(40.0, self.height() - self.ruler_h - GAP * (len(self.lanes()) + 1))
        tot = sum(self.lane_height(n) for n in self.lanes()) / self.vzoom
        self.vzoom = max(0.35, min(5.0, view / max(1.0, tot)))
        self.voffset = 0.0
        self.zoomChanged.emit()
        self.update()

    def snap_points(self, exclude=None):
        pts = [0.0, self.playhead] + list(self.project.markers)
        for c, s in self.project.storyline_layout():
            if c.id != exclude:
                pts += [s, s + c.duration]
        for c in self.project.audio + self.project.titles + self.project.overlay:
            if c.id != exclude:
                pts += [c.start, c.start + c.duration]
        return pts

    def snapped(self, t, exclude=None, extra_len=None):
        if not self.snap:
            return t
        thr = SNAP_PX / self.pps
        best, bd = t, thr
        for p in self.snap_points(exclude):
            if abs(p - t) < bd:
                best, bd = p, abs(p - t)
            if extra_len is not None and abs(p - (t + extra_len)) < bd:
                best, bd = p - extra_len, abs(p - (t + extra_len))
        return best

    # ---------------------------------------------------------------- pintura
    def paintEvent(self, ev):
        c = theme.CURRENT
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.fillRect(self.rect(), QColor(c["timeline"]))
        w = self.width()
        hw = self.header_w
        f = QFont(self.font())
        f.setPixelSize(T.font_px("label"))

        # trilhas
        for name in self.lanes():
            code = code_of(name)
            r = self.lane_rect(code)
            if r.bottom() < self.ruler_h or r.top() > self.height():
                continue
            tr = self.project.tracks.get(name, {})
            lane_col = QColor(c["lane"])
            if tr.get("mute"):
                lane_col = lane_col.darker(130)
            p.fillRect(QRectF(hw, r.top(), w - hw, r.height()), lane_col)
            self._paint_header(p, name, r, tr, f)

        p.save()
        p.setClipRect(QRectF(hw, self.ruler_h, w - hw, self.height() - self.ruler_h))
        sel = set(self.selection())
        for cl, r, lane in self.clip_rects():
            if r.right() < hw or r.left() > w or r.bottom() < self.ruler_h or r.top() > self.height():
                continue
            self._paint_clip(p, cl, r, lane, cl.id in sel, f)
        # transições (objetos)
        for cl, r in self.transition_rects():
            on = self.selected == "tr:" + cl.id
            p.setPen(QPen(C_SEL if on else QColor(255, 255, 255, 210), 2 if on else 1))
            p.setBrush(QColor(25, 26, 32, 225))
            p.drawRoundedRect(r, 4, 4)
            p.setPen(QPen(QColor(255, 255, 255, 120), 1))
            p.drawLine(r.topLeft() + QPointF(3, 3), r.bottomRight() - QPointF(3, 3))
            p.drawLine(r.bottomLeft() + QPointF(3, -3), r.topRight() + QPointF(-3, 3))
            if r.width() > 60:
                from .effects import transition_name
                p.setPen(QColor(255, 255, 255))
                p.setFont(f)
                p.drawText(r.adjusted(4, 0, -4, 0), Qt.AlignCenter, transition_name(cl.transition_type))
        # corte sob o mouse: botão "+" para adicionar transição
        if self._hover_cut is not None:
            cl, s = self._hover_cut
            vr = self.lane_rect(-1)
            x = self.x_of(s)
            rr = QRectF(x - 8, vr.center().y() - 8, 16, 16)
            p.setPen(QPen(QColor(255, 255, 255), 1.4))
            p.setBrush(QColor(c["accent"]))
            p.drawEllipse(rr)
            p.drawLine(QPointF(x - 4, rr.center().y()), QPointF(x + 4, rr.center().y()))
            p.drawLine(QPointF(x, rr.center().y() - 4), QPointF(x, rr.center().y() + 4))
        if self._drop_hint is not None:
            kind, val = self._drop_hint
            p.setPen(QPen(C_SEL, 3))
            vr = self.lane_rect(-1)
            if kind == "story":
                lay = self.project.storyline_layout()
                x = self.x_of(lay[val][1]) if val < len(lay) else self.x_of(self.project.storyline_duration())
                p.drawLine(QPointF(x, vr.top() - 2), QPointF(x, vr.bottom() + 2))
            elif kind == "cut":
                x = self.x_of(val)
                p.setBrush(QColor(255, 196, 64, 80))
                p.drawRoundedRect(QRectF(x - 14, vr.top() + 4, 28, vr.height() - 8), 5, 5)
            elif kind == "clip":
                for cl, r, lane in self.clip_rects():
                    if cl.id == val:
                        p.setBrush(QColor(255, 196, 64, 60))
                        p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 5, 5)
        p.restore()
        self._paint_ruler(p, w, f)
        # agulha
        x = self.x_of(self.playhead)
        if x >= hw:
            p.setPen(QPen(C_PLAYHEAD, 2))
            p.drawLine(QPointF(x, 0), QPointF(x, self.height()))
            p.setBrush(C_PLAYHEAD)
            p.setPen(QPen(Qt.NoPen))
            p.drawPolygon(QPolygonF([QPointF(x - 6, 0), QPointF(x + 6, 0), QPointF(x, 9)]))
        p.fillRect(QRectF(0, 0, hw, self.ruler_h), QColor(c["ruler"]))

    def _paint_header(self, p, name, r, tr, f):
        c = theme.CURRENT
        hw = self.header_w
        top = max(r.top(), self.ruler_h)
        if r.bottom() < self.ruler_h:
            return
        hr = QRectF(0, top, hw, r.bottom() - top)
        p.fillRect(hr, QColor(c["header"]))
        accent = {"T": C_TITLE, "V1": C_VCLIP}.get(name, C_V2CLIP if name.startswith("V") else C_ACLIP)
        p.fillRect(QRectF(0, top, 3, hr.height()), accent)
        p.setPen(QColor(c["text"]))
        fb = QFont(f)
        fb.setBold(True)
        p.setFont(fb)
        label = name if T.tiny or not tr.get("name") else f"{name} · {tr['name']}"
        p.drawText(QRectF(8, r.top(), hw - 12, min(r.height(), T["row"])), Qt.AlignVCenter | Qt.AlignLeft, label)
        for kind, br in self._header_buttons(name, r):
            on = tr.get(kind, False)
            col = {"mute": QColor(220, 80, 80), "solo": QColor(230, 190, 40), "lock": QColor(120, 140, 230)}[kind]
            p.setPen(QPen(col if on else QColor(c["border"]), 1))
            p.setBrush(col if on else QColor(0, 0, 0, 0))
            p.drawRoundedRect(br, 4, 4)
            p.setPen(QColor("#fff") if on else QColor(c["dim"]))
            sf = QFont(f)
            sf.setPixelSize(max(8, int(br.height() * 0.6)))
            p.setFont(sf)
            glyph = {"mute": "M" if (name.startswith("A") or name == "V1") else "◉", "solo": "S", "lock": "⚿"}[kind]
            p.drawText(br, Qt.AlignCenter, glyph)

    def _paint_ruler(self, p, w, f):
        c = theme.CURRENT
        rh = self.ruler_h
        p.fillRect(QRectF(0, 0, w, rh), QColor(c["ruler"]))
        steps = [1 / 30, 0.1, 0.2, 0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 1800, 3600]
        step = next((s for s in steps if s * self.pps >= 70 * T.user_scale), steps[-1])
        sub = step / 5
        t0 = math.floor(self.offset / sub) * sub
        t_end = self.t_of(w)
        p.setFont(f)
        t, n = t0, 0
        while t <= t_end and n < 6000:
            x = self.x_of(t)
            if x >= self.header_w:
                major = abs((t / step) - round(t / step)) < 1e-6
                p.setPen(QPen(QColor(c["dim"]) if major else QColor(c["border"]), 1))
                p.drawLine(QPointF(x, rh - (rh * 0.4 if major else rh * 0.18)), QPointF(x, rh))
                if major:
                    p.setPen(QColor(c["text"]))
                    p.drawText(QPointF(x + 3, rh * 0.55), self._ruler_label(t, step))
            t = round(t + sub, 6)
            n += 1
        pr = self.project
        if pr.range_in is not None or pr.range_out is not None:
            a = pr.range_in or 0.0
            b = pr.range_out if pr.range_out is not None else pr.duration()
            if b > a:
                p.fillRect(QRectF(self.x_of(a), 0, (b - a) * self.pps, rh), QColor(214, 120, 40, 60))
                p.fillRect(QRectF(self.x_of(a), rh - 7, (b - a) * self.pps, 3), QColor(214, 120, 40))
        if self.cache is not None and self.cache.enabled:
            cols = {"ready": QColor(70, 190, 100), "rendering": QColor(230, 180, 50),
                    "pending": QColor(150, 60, 60), "error": QColor(230, 40, 40)}
            for sg in self.cache.segments:
                p.fillRect(QRectF(self.x_of(sg.a), rh - 3, (sg.b - sg.a) * self.pps - 1, 3),
                           cols.get(sg.state, QColor(c["dim"])))
        p.setPen(QPen(Qt.NoPen))
        p.setBrush(C_MARKER)
        for mk in self.project.markers:
            x = self.x_of(mk)
            if x >= self.header_w:
                p.drawPolygon(QPolygonF([QPointF(x - 5, rh - 11), QPointF(x + 5, rh - 11), QPointF(x + 5, rh - 5),
                                         QPointF(x, rh), QPointF(x - 5, rh - 5)]))

    @staticmethod
    def _ruler_label(t, step):
        m, s = divmod(t, 60)
        h, m = divmod(int(m), 60)
        if step < 1:
            return f"{int(m)}:{s:05.2f}" if not h else f"{h}:{int(m):02d}:{s:05.2f}"
        return f"{h}:{int(m):02d}:{int(round(s)):02d}" if h else f"{int(m)}:{int(round(s)):02d}"

    def _paint_clip(self, p, c, r, lane, selected, f):
        body = r.adjusted(1, 1, -1, -1)
        if lane == -2:
            p.setPen(QPen(Qt.NoPen))
            p.setBrush(C_TITLE)
            p.drawRoundedRect(body, 4, 4)
            p.save()
            p.setClipRect(body)
            p.setPen(QColor("#fff"))
            p.setFont(f)
            p.drawText(body.adjusted(6, 0, -4, 0), Qt.AlignVCenter | Qt.AlignLeft,
                       "T  " + (c.text.split("\n")[0] or "(vazio)"))
            p.restore()
            if selected:
                p.setPen(QPen(C_SEL, 2.5))
                p.setBrush(Qt.NoBrush)
                p.drawRoundedRect(body, 4, 4)
            return
        m = self.project.media.get(c.media_id)
        if not m:
            return
        col = C_ACLIP if lane >= 0 else (C_V2CLIP if lane <= -3 else (C_IMGCLIP if m.kind == "image" else C_VCLIP))
        if c.color and LABEL_COLORS.get(c.color):
            col = QColor(LABEL_COLORS[c.color])
        path = QPainterPath()
        rad = min(6.0, T["radius"] * 0.6)
        path.addRoundedRect(body, rad, rad)
        p.setPen(QPen(Qt.NoPen))
        p.setBrush(col.darker(140))
        p.drawPath(path)
        p.save()
        p.setClipPath(path, Qt.IntersectClip)
        head = min(16.0, max(10.0, body.height() * 0.28))
        if lane < 0:
            pm = self.thumbs.get(m.id)
            th = body.height() - head - (14 if m.has_audio and m.id in self.waves and body.height() > 46 else 0)
            if pm is not None and not pm.isNull() and th > 8:
                tw = pm.width() * th / max(1, pm.height())
                x = max(body.left(), self.header_w - ((self.header_w - body.left()) % max(1, tw)) if body.left() < self.header_w else body.left())
                x = body.left()
                while x < body.right() and tw > 4:
                    if x + tw >= self.header_w:
                        p.drawPixmap(QRectF(x, body.top() + head, tw, th), pm, QRectF(pm.rect()))
                    x += tw
            p.fillRect(QRectF(body.left(), body.top(), body.width(), head), col)
            if m.has_audio and m.id in self.waves and body.height() > 46:
                wr = QRectF(body.left(), body.bottom() - 14, body.width(), 14)
                p.fillRect(wr, QColor(0, 0, 0, 120))
                self._paint_wave(p, wr, c, self.waves[m.id], QColor(120, 220, 160, 200), bottom=True)
        else:
            p.fillRect(body, col)
            if m.id in self.waves:
                self._paint_wave(p, body.adjusted(0, head, 0, -2), c, self.waves[m.id], QColor(255, 255, 255, 110))
            p.setPen(QPen(QColor(255, 255, 255, 170), 1.2))
            if c.fade_in > 0:
                p.drawLine(QPointF(body.left(), body.bottom()), QPointF(body.left() + c.fade_in * self.pps, body.top()))
            if c.fade_out > 0:
                p.drawLine(QPointF(body.right() - c.fade_out * self.pps, body.top()), QPointF(body.right(), body.bottom()))
        p.setPen(QColor("#fff"))
        p.setFont(f)
        label = c.label or m.name
        if getattr(c, "mc_group", ""):
            g = self.project.multicam.get(c.mc_group)
            label = f"[{c.mc_angle + 1}] " + (g["name"] + " · " if g and not T.tiny else "") + label
        if getattr(c, "track", None):
            label += "  ◎"
        if abs(c.volume - 1.0) > 0.01:
            label += f"  {int(c.volume * 100)}%"
        if abs(c.speed - 1.0) > 0.001:
            label += f"  {c.speed:g}×"
        if c.effects:
            label += f"  ✦{len(c.effects)}"
        if c.has_motion():
            label += "  ⤢"
        if c.chroma:
            label += "  ▣"
        lx = max(body.left(), self.header_w) + 5
        p.drawText(QRectF(lx, body.top(), body.right() - lx - 3, head), Qt.AlignLeft | Qt.AlignVCenter, label)
        keys = sorted({round(k["t"], 4) for k in (c.keyframes + c.vol_keys)})
        if keys:
            p.setPen(QPen(QColor(0, 0, 0, 160), 1))
            p.setBrush(QColor(255, 230, 120))
            yk = body.bottom() - 6
            for kt in keys:
                xk = body.left() + kt * self.pps
                p.drawPolygon(QPolygonF([QPointF(xk, yk - 5), QPointF(xk + 5, yk), QPointF(xk, yk + 5),
                                         QPointF(xk - 5, yk)]))
        p.restore()
        if selected:
            p.setPen(QPen(C_SEL, 2.5))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(body, rad, rad)
        if self.is_locked(lane):
            p.setPen(QPen(QColor(0, 0, 0, 90), 1))
            p.setBrush(QBrush(QColor(0, 0, 0, 60), Qt.BDiagPattern))
            p.drawRoundedRect(body, rad, rad)

    def _paint_wave(self, p, rect, c, peaks, color, bottom=False):
        p.setPen(QPen(color, 1))
        x0, x1 = max(rect.left(), self.header_w), min(rect.right(), self.width())
        n = len(peaks)
        if n == 0 or x1 <= x0:
            return
        step = 2.0
        spp = c.speed / self.pps
        mid = rect.bottom() if bottom else rect.center().y()
        amp = rect.height() * (1.0 if bottom else 0.5)
        x = x0
        while x < x1:
            ts0 = c.src_in + (x - rect.left()) * spp
            i0 = int(ts0 * WAVE_RATE)
            i1 = max(i0 + 1, int((ts0 + step * spp) * WAVE_RATE))
            if i0 >= n:
                break
            v = max(peaks[max(0, i0):min(n, i1)] or b"\0") / 255.0
            if bottom:
                p.drawLine(QPointF(x, mid), QPointF(x, mid - v * amp))
            else:
                p.drawLine(QPointF(x, mid - v * amp), QPointF(x, mid + v * amp))
            x += step

    # ---------------------------------------------------------------- mouse
    def mousePressEvent(self, e):
        self.setFocus()
        pos = epos(e)
        if e.button() == Qt.RightButton:
            self._context(pos, gpos(e))
            return
        if e.button() != Qt.LeftButton:
            return
        hh = self.header_hit(pos)
        if hh is not None:
            kind, name = hh
            if kind in ("mute", "solo", "lock"):
                self.history.push()
                tr = self.project.track(name)
                tr[kind] = not tr.get(kind, False)
                self.update()
                self.edited.emit()
            elif kind == "resize":
                self._drag = {"mode": "resize_track", "name": name, "y0": pos.y(),
                              "h0": self.project.track(name).get("height", 1.0), "lh": self.lane_height(name)}
            return
        if pos.y() < self.ruler_h:
            self._drag = {"mode": "scrub"}
            self.set_playhead(self.t_of(pos.x()))
            return
        # botão "+" de transição num corte
        if self._hover_cut is not None:
            cl, s = self._hover_cut
            vr = self.lane_rect(-1)
            if abs(pos.x() - self.x_of(s)) <= 9 and abs(pos.y() - vr.center().y()) <= 9:
                self.transitionDropped.emit(cl.id, "")
                return
        ht = self.hit_transition(pos)
        if ht is not None:
            c, r, edge = ht
            self.select("tr:" + c.id)
            if edge and not self.is_locked(-1):
                self.history.push()
                self._drag = {"mode": "tr_edge", "clip": c, "x0": pos.x(), "t0": c.transition, "edge": edge,
                              "changed": False}
            return
        h = self.hit(pos)
        add = bool(e.modifiers() & (Qt.ControlModifier | Qt.ShiftModifier))
        if not h:
            self.select(None)
            self._drag = {"mode": "scrub"}
            self.set_playhead(self.t_of(pos.x()))
            return
        c, r, lane, edge = h
        self.select(c.id, add=add)
        if add or self.is_locked(lane):
            return
        self.history.push()
        self._drag = {"mode": "trim" if edge else "move", "edge": edge, "clip": c, "lane": lane,
                      "x0": pos.x(), "in0": getattr(c, "src_in", 0.0), "out0": getattr(c, "src_out", 0.0),
                      "start0": c.start, "dur0": c.duration, "changed": False}

    def mouseMoveEvent(self, e):
        pos = epos(e)
        d = self._drag
        if not d:
            self._hover(pos)
            return
        if d["mode"] == "scrub":
            self.set_playhead(self.t_of(pos.x()))
            return
        if d["mode"] == "resize_track":
            dh = pos.y() - d["y0"]
            f = max(0.3, min(6.0, d["h0"] * (d["lh"] + dh) / max(1.0, d["lh"])))
            self.project.track(d["name"])["height"] = f
            self.clamp_v()
            self.zoomChanged.emit()
            self.update()
            return
        if d["mode"] == "tr_edge":
            c = d["clip"]
            dt = (pos.x() - d["x0"]) / self.pps
            idx = self.project.storyline.index(c)
            nt = d["t0"] + (dt if d["edge"] == "right" else -dt)
            c.transition = max(0.04, min(nt, self.project.max_transition(idx)))
            d["changed"] = True
            self.update()
            self.edited.emit()
            return
        c = d["clip"]
        dt = (pos.x() - d["x0"]) / self.pps
        if d["mode"] == "trim":
            self._trim(c, d, dt)
            d["changed"] = True
        elif d["mode"] == "move":
            if abs(pos.x() - d["x0"]) < 3 and not d["changed"]:
                return
            d["changed"] = True
            lane = d["lane"]
            if lane in (-2,) or lane <= -3 or lane >= 0:
                c.start = max(0.0, self.snapped(max(0.0, d["start0"] + dt), exclude=c.id, extra_len=c.duration))
                tgt = self.lane_at(pos.y())
                if tgt is not None and not self.is_locked(tgt):
                    if lane >= 0 and tgt >= 0:
                        c.lane = tgt
                    elif lane <= -3 and tgt <= -3:
                        c.lane = -tgt - 3
            else:
                tgt = self.lane_at(pos.y())
                self._drop_hint = None if (tgt is not None and (tgt >= 0 or tgt <= -3)) else \
                    ("story", model.storyline_index_at(self.project, self.t_of(pos.x())))
        self.update()
        self.edited.emit()

    def _hover(self, pos):
        old = self._hover_cut
        self._hover_cut = None
        cur = Qt.ArrowCursor
        hh = self.header_hit(pos)
        if hh is not None:
            cur = Qt.SizeVerCursor if hh[0] == "resize" else (Qt.PointingHandCursor if hh[0] in ("mute", "solo", "lock") else Qt.ArrowCursor)
        elif pos.y() > self.ruler_h:
            ht = self.hit_transition(pos)
            if ht is not None:
                cur = Qt.SizeHorCursor if ht[2] else Qt.PointingHandCursor
            else:
                vr = self.lane_rect(-1)
                if vr.contains(pos):
                    for cl, s in self.cut_points():
                        if abs(pos.x() - self.x_of(s)) <= 10:
                            self._hover_cut = (cl, s)
                            cur = Qt.PointingHandCursor
                            break
                if self._hover_cut is None:
                    h = self.hit(pos)
                    if h and h[3]:
                        cur = Qt.SizeHorCursor
        self.setCursor(cur)
        if (old is None) != (self._hover_cut is None) or (old and self._hover_cut and old[1] != self._hover_cut[1]):
            self.update()

    def leaveEvent(self, e):
        if self._hover_cut is not None:
            self._hover_cut = None
            self.update()

    def _trim(self, c, d, dt):
        absolute = d["lane"] != -1
        if isinstance(c, Title):
            if d["edge"] == "left":
                ns = self.snapped(d["start0"] + dt, exclude=c.id)
                ns = max(0.0, min(ns, d["start0"] + d["dur0"] - MIN_CLIP))
                c.start = ns
                c.duration = d["dur0"] - (ns - d["start0"])
            else:
                end = self.snapped(d["start0"] + d["dur0"] + dt, exclude=c.id)
                c.duration = max(MIN_CLIP, end - c.start)
            return
        lim = self.project.source_limit(c)
        sp = c.speed if lim is not None else 1.0
        if d["edge"] == "left":
            ndt = dt
            if absolute:
                ns = self.snapped(d["start0"] + dt, exclude=c.id)
                ndt = max(ns - d["start0"], -d["start0"])
            if lim is None:
                c.src_in = 0.0
                c.src_out = max(MIN_CLIP, d["out0"] - ndt)
            else:
                ni = max(0.0, min(d["in0"] + ndt * sp, c.src_out - MIN_CLIP * sp))
                ndt = (ni - d["in0"]) / sp
                c.src_in = ni
            if absolute:
                c.start = max(0.0, d["start0"] + ndt)
        else:
            tl_end = (d["start0"] if absolute else 0.0) + (d["out0"] - d["in0"]) / sp + dt
            if absolute:
                tl_end = self.snapped(tl_end, exclude=c.id)
            no = c.src_in + (tl_end - (c.start if absolute else 0.0)) * sp
            no = max(c.src_in + MIN_CLIP * sp, no)
            if lim is not None:
                no = min(no, lim)
            c.src_out = no
        self.project.clamp_transitions()

    def mouseReleaseEvent(self, e):
        d = self._drag
        self._drag = None
        if not d or d["mode"] in ("scrub",):
            return
        if d["mode"] == "resize_track":
            self.edited.emit()
            return
        if d["mode"] == "tr_edge":
            if not d["changed"]:
                self.history.discard_last()
            self.edited.emit()
            return
        c = d["clip"]
        pos = epos(e)
        p = self.project
        if d["mode"] == "move" and d["lane"] == -1 and d["changed"] and self._drop_hint:
            idx = self._drop_hint[1]
            old = p.storyline.index(c)
            p.storyline.remove(c)
            if idx > old:
                idx -= 1
            p.storyline.insert(idx, c)
            if idx == 0:
                c.transition = 0.0
            p.clamp_transitions()
        elif d["mode"] == "move" and d["lane"] == -1 and d["changed"]:
            lane = self.lane_at(pos.y())
            m = p.media[c.media_id]
            if lane is not None and lane <= -3 and m.has_video:
                p.storyline.remove(c)
                c.transition, c.lane = 0.0, -lane - 3
                c.start = self.snapped(self.t_of(pos.x()), exclude=c.id)
                if c.scale >= 1:
                    c.scale, c.x, c.y = 0.4, 0.5, -0.5
                p.overlay.append(c)
                p.clamp_transitions()
                self.message.emit(f"Clipe movido para a {name_of(lane)} (sobreposição).")
            elif lane is not None and lane >= 0 and m.has_audio:
                p.storyline.remove(c)
                c.lane, c.transition = lane, 0.0
                c.start = self.snapped(self.t_of(pos.x()), exclude=c.id)
                p.audio.append(c)
                p.clamp_transitions()
                self.message.emit(f"Clipe movido para a {name_of(lane)} (só o som será usado).")
        self._drop_hint = None
        if not d["changed"]:
            self.history.discard_last()
        self.update()
        self.edited.emit()

    def mouseDoubleClickEvent(self, e):
        pos = epos(e)
        hh = self.header_hit(pos)
        if hh and hh[0] == "resize":
            self.project.track(hh[1])["height"] = 1.0
            self.update()
            return
        h = self.hit(pos)
        if h:
            c, r, lane, edge = h
            if lane == -1:
                self.set_playhead(dict((x.id, s) for x, s in self.project.storyline_layout())[c.id])
            else:
                self.set_playhead(c.start)

    def wheelEvent(self, e):
        dy = e.angleDelta().y() or e.angleDelta().x()
        mods = e.modifiers()
        pos = epos(e)
        if mods & Qt.ControlModifier and mods & Qt.ShiftModifier or mods & Qt.AltModifier:
            self.set_vzoom(self.vzoom * (1.15 if dy > 0 else 1 / 1.15), pos.y())
        elif mods & Qt.ControlModifier:
            self.set_zoom(self.pps * (1.25 if dy > 0 else 0.8), self.t_of(pos.x()))
        elif mods & Qt.ShiftModifier or e.angleDelta().x():
            self.offset = max(0.0, self.offset - dy / 120 * 60 / self.pps)
            self.zoomChanged.emit()
            self.update()
        else:
            self.voffset -= dy / 120 * T["track"] * 0.6
            self.clamp_v()
            self.zoomChanged.emit()
            self.update()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.clamp_v()
        self.zoomChanged.emit()

    # ---------------------------------------------------------------- menu de contexto
    def _context(self, pos, gp):
        hh = self.header_hit(pos)
        if hh is not None:
            self.contextRequested.emit(("track", hh[1]), gp)
            return
        ht = self.hit_transition(pos)
        if ht is not None:
            self.select("tr:" + ht[0].id)
            self.contextRequested.emit(("transition", ht[0].id), gp)
            return
        h = self.hit(pos)
        if h is not None:
            if h[0].id not in self.selection():
                self.select(h[0].id)
            self.contextRequested.emit(("clip", h[0].id), gp)
            return
        lane = self.lane_at(pos.y())
        self.contextRequested.emit(("empty", self.t_of(pos.x()), name_of(lane) if lane is not None else None), gp)

    # ---------------------------------------------------------------- arrastar e soltar
    def dragEnterEvent(self, e):
        md = e.mimeData()
        if md.hasFormat(MEDIA_MIME) or md.hasFormat(EFFECT_MIME) or md.hasFormat(TRANSITION_MIME):
            e.acceptProposedAction()

    def _nearest_cut(self, x):
        best, bd = None, 30.0
        for i, (c, s) in enumerate(self.project.storyline_layout()):
            if i and abs(self.x_of(s) - x) < bd:
                best, bd = (c, s), abs(self.x_of(s) - x)
        return best

    def dragMoveEvent(self, e):
        md = e.mimeData()
        pos = epos(e)
        if md.hasFormat(TRANSITION_MIME):
            cut = self._nearest_cut(pos.x())
            self._drop_hint = ("cut", cut[1]) if cut else None
        elif md.hasFormat(EFFECT_MIME):
            h = self.hit(pos)
            self._drop_hint = ("clip", h[0].id) if h and not isinstance(h[0], Title) else None
        elif md.hasFormat(MEDIA_MIME):
            lane = self.lane_at(pos.y())
            self._drop_hint = ("story", model.storyline_index_at(self.project, self.t_of(pos.x()))) \
                if lane in (-1, -2) else None
        else:
            return
        self.update()
        e.acceptProposedAction()

    def dragLeaveEvent(self, e):
        self._drop_hint = None
        self.update()

    def dropEvent(self, e):
        md = e.mimeData()
        pos = epos(e)
        self._drop_hint = None
        if md.hasFormat(TRANSITION_MIME):
            cut = self._nearest_cut(pos.x())
            if cut:
                self.transitionDropped.emit(cut[0].id, bytes(md.data(TRANSITION_MIME)).decode())
            else:
                self.message.emit("Solte a transição sobre um corte entre dois clipes da V1.")
        elif md.hasFormat(EFFECT_MIME):
            h = self.hit(pos)
            if h and not isinstance(h[0], Title):
                self.effectDropped.emit(h[0].id, bytes(md.data(EFFECT_MIME)).decode())
        elif md.hasFormat(MEDIA_MIME):
            mid = bytes(md.data(MEDIA_MIME)).decode()
            self.add_media_at(mid, self.lane_at(pos.y()), self.t_of(pos.x()))
        self.update()
        e.acceptProposedAction()

    def add_media_at(self, media_id, lane, t):
        m = self.project.media.get(media_id)
        if not m:
            return
        p = self.project
        if isinstance(lane, str):
            lane = code_of(lane)
        if lane is None or lane == -2:
            lane = -1
        if lane == -1 and m.kind == "audio":
            lane = 0
        if lane is not None and self.is_locked(lane):
            self.message.emit(f"A trilha {name_of(lane)} está travada.")
            return
        if lane <= -3:
            if not m.has_video:
                self.message.emit(f"'{m.name}' não tem imagem; coloque-o numa trilha de áudio.")
                return
            self.history.push()
            c = model.make_clip_for_media(m)
            c.lane = -lane - 3
            if c.lane >= p.video_tracks:
                p.video_tracks = c.lane + 1
            c.start = self.snapped(t, extra_len=c.duration)
            c.scale, c.x, c.y = 0.4, 0.5, -0.5
            p.overlay.append(c)
        elif lane >= 0:
            if not m.has_audio:
                self.message.emit(f"'{m.name}' não tem áudio; coloque-o na trilha V1.")
                return
            self.history.push()
            c = model.make_clip_for_media(m)
            c.lane = lane
            if lane >= p.audio_tracks:
                p.audio_tracks = lane + 1
            c.start = self.snapped(t, extra_len=c.duration)
            p.audio.append(c)
        else:
            self.history.push()
            c = model.make_clip_for_media(m)
            p.storyline.insert(model.storyline_index_at(p, t), c)
        self.select(c.id)
        self.update()
        self.edited.emit()

    def append_media(self, media_id):
        m = self.project.media.get(media_id)
        if not m:
            return
        if m.kind == "audio":
            self.add_media_at(media_id, 0, self.playhead)
        else:
            self.add_media_at(media_id, -1, self.project.storyline_duration() + 1e6)


class TimelinePanel(QWidget):
    """Linha do tempo + barra de ferramentas responsiva + barras de rolagem com zoom (H e V)."""

    def __init__(self, project, history, parent=None):
        super().__init__(parent)
        self.view = TimelineView(project, history)
        self.hbar = ZoomScrollBar(Qt.Horizontal)
        self.vbar = ZoomScrollBar(Qt.Vertical)
        self.hbar.minimap = self._minimap
        self.zoom = QSlider(Qt.Horizontal)
        self.zoom.setRange(0, 1000)
        self.zoom.setToolTip("Zoom do tempo (Ctrl+roda, = e −, ou as pontas da barra de baixo)")
        self.vzoom = QSlider(Qt.Horizontal)
        self.vzoom.setRange(0, 1000)
        self.vzoom.setToolTip("Altura das trilhas (Alt+roda, ou as pontas da barra da direita)")
        self.snap = QCheckBox("Ímã")
        self.snap.setChecked(True)
        self.snap.setToolTip("Encaixar nas bordas, na agulha e nos marcadores (N)")
        self.tc = QLabel("00:00:00:00")
        self.blade_btn = QToolButton(text="Cortar")
        self.blade_btn.setToolTip("Cortar na agulha (B)")
        self.trans_btn = QToolButton(text="Transição")
        self.trans_btn.setToolTip("Transição no corte mais próximo (T)")
        self.track_btn = QToolButton(text="Trilha")
        self.track_btn.setToolTip("Adicionar trilha de vídeo ou de áudio")
        self.track_btn.setPopupMode(QToolButton.InstantPopup)
        m = QMenu(self.track_btn)
        m.addAction("Trilha de vídeo (sobreposição)", lambda: self._add_track("video"))
        m.addAction("Trilha de áudio", lambda: self._add_track("audio"))
        self.track_btn.setMenu(m)
        self.fit_btn = QToolButton(text="Ajustar")
        self.fit_btn.setToolTip("Mostrar o projeto inteiro e todas as trilhas (Shift+Z)")
        self.l_zoom = QLabel("Tempo")
        self.l_vzoom = QLabel("Trilhas")

        top = QHBoxLayout()
        self.top = top
        for w in (self.blade_btn, self.trans_btn, self.track_btn, self.snap):
            top.addWidget(w)
        top.addStretch(1)
        top.addWidget(self.tc)
        top.addStretch(1)
        for w in (self.fit_btn, self.l_zoom, self.zoom, self.l_vzoom, self.vzoom):
            top.addWidget(w)
        grid = QHBoxLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(0)
        grid.addWidget(self.view, 1)
        grid.addWidget(self.vbar)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addLayout(top)
        lay.addLayout(grid, 1)
        bottom = QHBoxLayout()
        bottom.setContentsMargins(0, 0, 0, 0)
        self.hpad = QWidget()
        bottom.addWidget(self.hpad)
        bottom.addWidget(self.hbar, 1)
        self.corner = QWidget()
        bottom.addWidget(self.corner)
        lay.addLayout(bottom)

        self.snap.toggled.connect(lambda on: setattr(self.view, "snap", on))
        self.zoom.valueChanged.connect(self._zoom_slider)
        self.vzoom.valueChanged.connect(self._vzoom_slider)
        self.hbar.rangeChanged.connect(self._hrange)
        self.vbar.rangeChanged.connect(self._vrange)
        self.hbar.fitRequested.connect(self.view.zoom_to_fit)
        self.vbar.fitRequested.connect(self.view.fit_tracks)
        self.view.zoomChanged.connect(self.sync_scroll)
        self.view.edited.connect(self.sync_scroll)
        self.fit_btn.clicked.connect(lambda: (self.view.zoom_to_fit(), self.view.fit_tracks()))
        self._syncing = False
        T.changed.connect(self._apply)
        self._apply()
        self.sync_scroll()

    def _add_track(self, kind):
        v = self.view
        v.history.push()
        v.project.add_track(kind)
        v.update()
        v.edited.emit()

    def _apply(self):
        c = theme.CURRENT
        mode = T.mode
        icon_only = mode in ("micro", "compact")
        isz = QSize(T["icon"], T["icon"])
        for b, ic, txt in ((self.blade_btn, "blade", "Cortar"), (self.trans_btn, "transitions", "Transição"),
                           (self.track_btn, "plus", "Trilha"), (self.fit_btn, "fit", "Ajustar")):
            b.setIcon(icon(ic))
            b.setIconSize(isz)
            b.setText("" if icon_only else txt)
            b.setToolButtonStyle(Qt.ToolButtonIconOnly if icon_only else Qt.ToolButtonTextBesideIcon)
        self.snap.setText("" if icon_only else "Ímã")
        for w in (self.l_zoom, self.l_vzoom):
            w.setVisible(mode not in ("micro", "compact"))
        for w in (self.zoom, self.vzoom):
            w.setVisible(mode != "micro")
            w.setFixedWidth({"compact": 70, "standard": 120, "wide": 150, "ultra": 200}.get(mode, 100))
        self.top.setContentsMargins(T["space"], max(1, T["space"] // 2), T["space"], max(1, T["space"] // 2))
        self.top.setSpacing(T["space"])
        f = self.font()
        f.setPixelSize(T.font_px("body"))
        for w in (self.blade_btn, self.trans_btn, self.track_btn, self.fit_btn, self.snap, self.l_zoom, self.l_vzoom):
            w.setFont(f)
        fm = QFont("monospace")
        fm.setStyleHint(QFont.Monospace)
        fm.setPixelSize(T.font_px("title"))
        self.tc.setFont(fm)
        self.tc.setStyleSheet(f"color:{c['text']};")
        self.hpad.setFixedWidth(self.view.header_w)
        self.corner.setFixedWidth(self.vbar.width())
        self.sync_scroll()

    def _minimap(self, p, rect, total):
        """Silhueta dos clipes da V1 dentro da barra horizontal."""
        if total <= 0:
            return
        p.setPen(QPen(Qt.NoPen))
        p.setBrush(QColor(255, 255, 255, 40))
        for c, s in self.view.project.storyline_layout():
            x0 = rect.left() + s / total * rect.width()
            w = max(1.0, c.duration / total * rect.width())
            p.drawRect(QRectF(x0, rect.top() + rect.height() * 0.3, w - 1, rect.height() * 0.4))

    def _zoom_slider(self, v):
        if not self._syncing:
            self.view.set_zoom(1.0 * (1200.0 ** (v / 1000.0)))

    def _vzoom_slider(self, v):
        if not self._syncing:
            self.view.set_vzoom(0.35 * ((5.0 / 0.35) ** (v / 1000.0)))

    def _hrange(self, a, b):
        if self._syncing:
            return
        v = self.view
        span = max(0.05, b - a)
        if abs(span - v.visible_span()) > 1e-3:
            v.pps = max(1.0, min(1200.0, (v.width() - v.header_w) / span))
        v.offset = a
        v.update()
        self.sync_scroll()

    def _vrange(self, a, b):
        if self._syncing:
            return
        v = self.view
        view_h = max(1.0, v.height() - v.ruler_h)
        span = max(10.0, b - a)
        if abs(span - view_h) > 1.0:
            f = view_h / span
            nz = max(0.35, min(5.0, v.vzoom * f))
            f = nz / v.vzoom
            v.vzoom = nz
            v.voffset = a * f
        else:
            v.voffset = a
        v.clamp_v()
        v.update()
        self.sync_scroll()

    def sync_scroll(self):
        if self._syncing:
            return
        self._syncing = True
        v = self.view
        vis = v.visible_span()
        total = max(v.project.duration() + vis * 0.25, vis, 1.0)
        self.hbar.min_span = max(0.05, (v.width() - v.header_w) / 1200.0)
        self.hbar.set_range(total, v.offset, v.offset + vis)
        view_h = max(1.0, v.height() - v.ruler_h)
        ch = max(v.content_height(), view_h)
        self.vbar.min_span = 10.0
        self.vbar.set_range(ch, v.voffset, v.voffset + view_h)
        self.zoom.setValue(int(1000 * math.log(max(1.0, v.pps)) / math.log(1200.0)))
        self.vzoom.setValue(int(1000 * math.log(v.vzoom / 0.35) / math.log(5.0 / 0.35)))
        self.hpad.setFixedWidth(v.header_w)
        self._syncing = False
