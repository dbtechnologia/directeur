"""Painel de ângulos da multicâmera: uma miniatura por ângulo no tempo da agulha.

Clicar (ou teclar 1 a 9) corta a V1 na agulha e troca o pedaço da direita para aquele ângulo.
O ângulo ativo fica com borda na cor de destaque. Recurso vindo da linha 0.5.0 de 07/12."""
import os
import tempfile
import threading

from ..qt.QtCore import Qt, QSize, QTimer, pyqtSignal, QObject
from ..qt.QtGui import QPixmap, QIcon, QColor
from ..qt.QtWidgets import QWidget, QGridLayout, QToolButton, QLabel, QVBoxLayout, QScrollArea, QFrame
from .tokens import T
from .. import model
from .. import media as mediamod


class _Sig(QObject):
    thumb = pyqtSignal(int, int, str)     # série, ângulo, caminho


class AnglesPanel(QWidget):
    angleClicked = pyqtSignal(int)

    def __init__(self, win):
        super().__init__()
        self.win = win
        self._sig = _Sig()
        self._sig.thumb.connect(self._thumb)
        self._serial = 0
        self._btns = []
        self._key = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(4, 4, 4, 4)
        self.info = QLabel()
        self.info.setWordWrap(True)
        outer.addWidget(self.info)
        sc = QScrollArea()
        sc.setWidgetResizable(True)
        sc.setFrameShape(QFrame.NoFrame)
        inner = QWidget()
        self.grid = QGridLayout(inner)
        self.grid.setContentsMargins(0, 0, 0, 0)
        sc.setWidget(inner)
        outer.addWidget(sc, 1)
        self.timer = QTimer(self, singleShot=True, interval=300)
        self.timer.timeout.connect(self._thumbs)

    def _hit(self):
        t = self.win.tl.playhead
        for c, s in self.win.project.storyline_layout():
            if s - 1e-6 <= t < s + c.duration and c.mc_group:
                return c, s
        return next(((c, s) for c, s in self.win.project.storyline_layout() if c.mc_group), None)

    def refresh(self):
        hit = self._hit()
        key = None
        if hit is not None:
            c, s = hit
            key = (c.mc_group, tuple(a["media_id"] for a in model.mc_angles(self.win.project, c)))
        if key != self._key:
            self._rebuild(hit)
            self._key = key
        if hit is None:
            return
        c, s = hit
        for k, b in enumerate(self._btns):
            b.setStyleSheet("QToolButton { border: 2px solid #3B47C4; border-radius: 6px; }"
                            if k == c.mc_angle else "")
        if not self.win.viewer.playing and self.isVisible():
            self.timer.start()

    def _rebuild(self, hit):
        for b in self._btns:
            self.grid.removeWidget(b)
            b.deleteLater()
        self._btns = []
        if hit is None:
            self.info.setText("Nenhum clipe multicâmera na V1. Selecione dois ou mais vídeos na biblioteca e use "
                              "Mídia → Criar clipe multicâmera.")
            return
        c, s = hit
        g = self.win.project.multicam.get(c.mc_group, {})
        angs = model.mc_angles(self.win.project, c)
        self.info.setText(f"<b>{g.get('name', 'Multicâmera')}</b>: {len(angs)} ângulos. Clique ou tecle 1 a "
                          f"{min(9, len(angs))} durante a reprodução para cortar na agulha.")
        cols = 1 if self.width() < 260 else (2 if len(angs) <= 4 or self.width() < 520 else 3)
        iw = max(80, min(320, (self.width() - 24) // cols - 28))
        for k, a in enumerate(angs):
            m = self.win.project.media.get(a["media_id"])
            b = QToolButton()
            b.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
            b.setIconSize(QSize(iw, iw * 9 // 16))
            b.setText(f"{k + 1}  {m.name if m else '?'}")
            b.setToolTip(f"Cortar na agulha e trocar para o ângulo {k + 1} (tecla {k + 1})")
            b.clicked.connect(lambda _=False, k=k: self.angleClicked.emit(k))
            self.grid.addWidget(b, k // cols, k % cols)
            self._btns.append(b)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._key = None
        self.refresh()

    def _thumbs(self):
        hit = self._hit()
        if hit is None:
            return
        c, s = hit
        angs = model.mc_angles(self.win.project, c)
        self._serial += 1
        serial = self._serial
        g_t = c.src_in + (self.win.tl.playhead - s) * c.speed + angs[c.mc_angle]["shift"]
        jobs = []
        for k, a in enumerate(angs):
            m = self.win.project.media.get(a["media_id"])
            if m is not None:
                jobs.append((k, m, g_t - a["shift"]))

        def work():
            for k, m, t in jobs:
                out = os.path.join(tempfile.gettempdir(), f"directeur-angulo-{os.getpid()}-{k}-{serial % 2}.png")
                ok = 0 <= t <= m.duration and grab_still(m, t, out, 320)
                self._sig.thumb.emit(serial, k, out if ok else "")
        threading.Thread(target=work, daemon=True).start()

    def _thumb(self, serial, k, path):
        if serial != self._serial or k >= len(self._btns):
            return
        b = self._btns[k]
        sz = b.iconSize()
        pm = QPixmap(path) if path else QPixmap(sz)
        if not path:
            pm.fill(QColor(0, 0, 0))
        b.setIcon(QIcon(pm.scaled(sz, Qt.KeepAspectRatio, Qt.SmoothTransformation)))


def grab_still(m, t, out, width=None):
    """Quadro da mídia no tempo t da fonte (sequências, HDR, entrelaçado e anamórfico incluídos)."""
    import subprocess
    vf = mediamod.compat_filters(m) + ([f"scale={width}:-2"] if width else [])
    cmd = [mediamod.ffmpeg_bin(), "-v", "error", "-y"] + mediamod.input_args(m, t if m.kind != "image" else None) + \
        ["-frames:v", "1", "-update", "1"] + (["-vf", ",".join(vf)] if vf else []) + [out]
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=120)
    except Exception:
        return False
    return r.returncode == 0 and os.path.exists(out)
