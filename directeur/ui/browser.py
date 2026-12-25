"""Navegadores de efeitos de vídeo, de áudio e de transições, com busca, categorias e
miniaturas de prévia. Arraste um item para um clipe (efeito) ou para um corte (transição),
ou dê duplo clique para aplicar ao que estiver selecionado."""
import hashlib
import os
import subprocess
import threading

from ..qt.QtCore import Qt, QSize, QMimeData, pyqtSignal, QObject
from ..qt.QtGui import QIcon, QPixmap, QPainter, QColor, QFont, QPen
from ..qt.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLineEdit, QComboBox, QListWidget,
                            QListWidgetItem, QAbstractItemView, QLabel, QListView)

from .tokens import T
from .. import effects as fx
from .. import theme
from ..media import cache_dir, ffmpeg_bin, ffmpeg_major, system_cache

EFFECT_MIME = "application/x-directeur-effect"
TRANSITION_MIME = "application/x-directeur-transition"

_GLYPH = {"Equalização": "≋", "Dinâmica": "▤", "Espaço": "◎", "Modulação": "∿", "Voz e limpeza": "☊",
          "Canais": "⇄", "Plugins LADSPA": "⧉", "Plugins LV2": "⧉"}


def _thumb_dir():
    d = os.path.join(cache_dir(), "fx-thumbs")
    os.makedirs(d, exist_ok=True)
    return d


def _samples():
    """Duas imagens de amostra (geradas uma vez) para as miniaturas."""
    d = _thumb_dir()
    a, b = os.path.join(d, "_a.png"), os.path.join(d, "_b.png")
    if not os.path.exists(a):
        subprocess.run([ffmpeg_bin(), "-v", "error", "-y", "-f", "lavfi", "-i",
                        "mandelbrot=s=320x180:end_pts=3,format=rgb24", "-frames:v", "1", a], capture_output=True)
    if not os.path.exists(b):
        subprocess.run([ffmpeg_bin(), "-v", "error", "-y", "-f", "lavfi", "-i",
                        "smptehdbars=s=320x180", "-frames:v", "1", b], capture_output=True)
    return a, b


def thumb_for(kind, ident, build=None):
    """Gera (ou reaproveita) a miniatura de um efeito de vídeo ou de uma transição."""
    key = hashlib.sha1(f"{kind}|{ident}|v2".encode()).hexdigest()[:16]
    out = os.path.join(_thumb_dir(), key + ".png")
    if os.path.exists(out):
        return out
    sysout = system_cache(os.path.join("fx-thumbs", key + ".png"))   # pouOS : miniatures fournies avec le système
    if os.path.exists(sysout):
        return sysout
    a, b = _samples()
    try:
        if kind == "transition":
            fc = (f"[0:v]fps=10,format=yuv420p,trim=duration=1[x];[1:v]fps=10,format=yuv420p,trim=duration=1[y];"
                  f"[x][y]xfade={fx.xfade_args(ident)}:duration=1:offset=0,trim=start=0.5,setpts=PTS-STARTPTS,"
                  f"scale=160:90")
            argv = [ffmpeg_bin(), "-v", "error", "-y", "-loop", "1", "-t", "1", "-i", a, "-loop", "1", "-t", "1",
                    "-i", b, "-filter_complex", fc, "-frames:v", "1", out]
        else:
            argv = [ffmpeg_bin(), "-v", "error", "-y", "-loop", "1", "-t", "0.5", "-i", a, "-vf",
                    f"fps=10,format=yuv420p,{build},scale=160:90", "-frames:v", "1", out]
        subprocess.run(argv, capture_output=True, timeout=30)
    except Exception:
        return None
    return out if os.path.exists(out) else None


class _Bridge(QObject):
    ready = pyqtSignal(str, str)


class _List(QListWidget):
    def __init__(self, mime):
        super().__init__()
        self.mime = mime
        self.setDragEnabled(True)
        self.setDragDropMode(QAbstractItemView.DragOnly)
        self.setSelectionMode(QAbstractItemView.SingleSelection)
        self.setWordWrap(True)
        self.setMovement(QListView.Static)
        self.setResizeMode(QListView.Adjust)
        self.setUniformItemSizes(True)

    def mimeData(self, items):
        md = QMimeData()
        if items:
            md.setData(self.mime, items[0].data(Qt.UserRole).encode())
        return md

    def mimeTypes(self):
        return [self.mime]


class Browser(QWidget):
    """kind: 'video' | 'audio' | 'transition'."""
    activated = pyqtSignal(str, str)        # kind, id

    def __init__(self, kind, parent=None):
        super().__init__(parent)
        self.kind = kind
        lay = QVBoxLayout(self)
        lay.setContentsMargins(T["space"], T["space"], T["space"], T["space"])
        lay.setSpacing(T["space"])
        top = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar…")
        self.search.setClearButtonEnabled(True)
        self.cat = QComboBox()
        self.cat.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.cat.setMinimumContentsLength(8)
        top.addWidget(self.search, 2)
        top.addWidget(self.cat, 1)
        self.top = top
        self.list = _List(TRANSITION_MIME if kind == "transition" else EFFECT_MIME)
        self.hint = QLabel({"transition": "Arraste até um corte da linha do tempo ou dê duplo clique.",
                            "video": "Arraste até um clipe ou dê duplo clique para aplicar ao selecionado.",
                            "audio": "Arraste até um clipe com som ou dê duplo clique."}[kind])
        self.hint.setWordWrap(True)
        lay.addLayout(top)
        lay.addWidget(self.list, 1)
        lay.addWidget(self.hint)
        self._bridge = _Bridge()
        self._bridge.ready.connect(self._thumb_ready)
        self._pending = []
        self._worker = None
        self.search.textChanged.connect(self.refresh)
        self.cat.currentIndexChanged.connect(self.refresh)
        self.list.itemDoubleClicked.connect(lambda it: self.activated.emit(self.kind, it.data(Qt.UserRole)))
        T.changed.connect(self._apply)
        self.reload()
        self._apply()

    def _apply(self):
        micro = T.tiny
        ic = {"micro": 48, "compact": 72, "standard": 96, "wide": 112, "ultra": 150}[T.mode]
        list_mode = micro or self.kind == "audio" or self.width() < 2.2 * ic
        if list_mode:
            self.list.setViewMode(QListView.ListMode)
            self.list.setIconSize(QSize(int(ic * 0.5), int(ic * 0.5 * 9 / 16)) if self.kind != "audio"
                                  else QSize(T["icon"], T["icon"]))
            self.list.setGridSize(QSize())
        else:
            self.list.setViewMode(QListView.IconMode)
            self.list.setIconSize(QSize(ic, int(ic * 9 / 16)))
            self.list.setGridSize(QSize(ic + 18, int(ic * 9 / 16) + 2 * T.font_px("caption") + 16))
        self.hint.setVisible(not micro and self.height() > 220)
        f = self.font()
        f.setPixelSize(T.font_px("caption"))
        self.hint.setFont(f)
        self.hint.setStyleSheet(f"color:{theme.CURRENT.get('dim')};")

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._apply()

    def reload(self):
        """Recarrega o catálogo (depois de descobrir plugins, por exemplo)."""
        self.cat.blockSignals(True)
        cur = self.cat.currentData()
        self.cat.clear()
        self.cat.addItem("Todas as categorias", "")
        if self.kind == "transition":
            self.items = []
            for g, lst in fx.transitions(ffmpeg_major() or 99):
                self.cat.addItem(g, g)
                self.items += [(tid, name, g) for tid, name in lst]
        else:
            cats = fx.CATEGORIES_VIDEO if self.kind == "video" else fx.CATEGORIES_AUDIO
            effs = [e for e in fx.list_effects(self.kind) if not getattr(e, "broken", False)]
            self.items = [(e.id, e.name, e.category) for e in sorted(effs, key=lambda e: (cats.index(e.category)
                                                                                           if e.category in cats else 99,
                                                                                           e.name.lower()))]
            for c in cats:
                if any(i[2] == c for i in self.items):
                    self.cat.addItem(c, c)
        i = self.cat.findData(cur)
        self.cat.setCurrentIndex(max(0, i))
        self.cat.blockSignals(False)
        self.refresh()

    def refresh(self):
        q = self.search.text().strip().lower()
        cat = self.cat.currentData()
        self.list.clear()
        want = []
        for ident, name, c in self.items:
            if cat and c != cat:
                continue
            if q and q not in name.lower() and q not in ident.lower():
                continue
            it = QListWidgetItem(name)
            it.setData(Qt.UserRole, ident)
            spec = fx.get(ident) if self.kind != "transition" else None
            tip = name + (f"\n{spec.desc}" if spec is not None and spec.desc else "") + f"\n{c}"
            it.setToolTip(tip)
            if self.kind == "audio":
                it.setIcon(self._glyph(_GLYPH.get(c, "♪")))
            else:
                p = os.path.join(_thumb_dir(), hashlib.sha1(
                    f"{'transition' if self.kind == 'transition' else 'video'}|{ident}|v2".encode()).hexdigest()[:16] + ".png")
                if os.path.exists(p):
                    it.setIcon(QIcon(p))
                else:
                    it.setIcon(self._glyph("⧖" if self.kind == "transition" else "✦"))
                    want.append(ident)
            self.list.addItem(it)
        if want:
            self._queue(want)

    def _glyph(self, ch):
        s = 64
        pm = QPixmap(s, s)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(QColor(theme.CURRENT.get("accent", "#6C78F0")))
        p.setPen(QPen(Qt.NoPen))
        p.drawRoundedRect(4, 4, s - 8, s - 8, 14, 14)
        p.setPen(QColor("#ffffff"))
        f = QFont()
        f.setPixelSize(30)
        p.setFont(f)
        p.drawText(pm.rect(), Qt.AlignCenter, ch)
        p.end()
        return QIcon(pm)

    def _queue(self, ids):
        self._pending = [i for i in ids if i not in self._pending] + self._pending
        if self._worker is None or not self._worker.is_alive():
            self._worker = threading.Thread(target=self._work, daemon=True)
            self._worker.start()

    def _work(self):
        while self._pending:
            ident = self._pending.pop(0)
            if self.kind == "transition":
                p = thumb_for("transition", ident)
            else:
                spec = fx.get(ident)
                if spec is None:
                    continue
                try:
                    p = thumb_for("video", ident, spec.build({}))
                except Exception:
                    p = None
            if p:
                self._bridge.ready.emit(ident, p)

    def _thumb_ready(self, ident, path):
        for i in range(self.list.count()):
            it = self.list.item(i)
            if it.data(Qt.UserRole) == ident:
                it.setIcon(QIcon(path))
                break
