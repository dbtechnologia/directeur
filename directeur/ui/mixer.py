"""Mixer de áudio: um canal por trilha (ganho, pan, mudo, solo e medidor) e a saída geral.

O ganho e o pan de cada trilha ficam em project.tracks[nome]["gain"/"pan"] e entram na
exportação e na prévia fiel. Os medidores são indicativos: vêm dos picos já calculados
para as ondas da linha do tempo (sem decodificar áudio de novo durante a reprodução)."""
import math

from ..qt.QtCore import Qt, QTimer, pyqtSignal, QRectF, QSize
from ..qt.QtGui import QPainter, QColor, QLinearGradient, QPen
from ..qt.QtWidgets import (QWidget, QHBoxLayout, QVBoxLayout, QLabel, QSlider, QDial, QToolButton,
                            QScrollArea, QFrame, QComboBox, QPushButton, QSizePolicy)
from .tokens import T
from .. import model
from .. import theme

DB_MIN, DB_MAX = -60.0, 12.0


def db_to_lin(db):
    return 0.0 if db <= DB_MIN + 0.01 else 10 ** (db / 20.0)


def lin_to_db(v):
    return DB_MIN if v <= 1e-6 else max(DB_MIN, 20 * math.log10(v))


class Meter(QWidget):
    """Medidor vertical estéreo com faixas verde/amarela/vermelha e retenção de pico."""

    def __init__(self):
        super().__init__()
        self.level = DB_MIN
        self.peak = DB_MIN
        self._hold = 0
        self.setMinimumWidth(8)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)

    def sizeHint(self):
        return QSize(max(8, T["icon"] // 2), 120)

    def set_level(self, db):
        db = max(DB_MIN, min(DB_MAX, db))
        # sobe na hora, desce suave (balística de VU simplificada)
        self.level = db if db > self.level else max(db, self.level - 1.5)
        if db >= self.peak:
            self.peak, self._hold = db, 25
        elif self._hold > 0:
            self._hold -= 1
        else:
            self.peak = max(DB_MIN, self.peak - 0.8)
        self.update()

    @staticmethod
    def _y(db, h):
        return h * (1 - (db - DB_MIN) / (DB_MAX - DB_MIN))

    def paintEvent(self, e):
        p = QPainter(self)
        r = self.rect().adjusted(1, 1, -1, -1)
        h = r.height()
        p.fillRect(r, QColor(20, 22, 28))
        g = QLinearGradient(0, r.bottom(), 0, r.top())
        g.setColorAt(0.0, QColor("#2fb36b"))
        g.setColorAt((-12 - DB_MIN) / (DB_MAX - DB_MIN), QColor("#2fb36b"))
        g.setColorAt((-6 - DB_MIN) / (DB_MAX - DB_MIN), QColor("#e0c040"))
        g.setColorAt((0 - DB_MIN) / (DB_MAX - DB_MIN), QColor("#e07a30"))
        g.setColorAt(1.0, QColor("#d94b4b"))
        y = self._y(self.level, h)
        p.fillRect(QRectF(r.left(), r.top() + y, r.width(), h - y), g)
        p.setPen(QPen(QColor(255, 255, 255, 60), 1))
        for db in (0, -6, -12, -24, -48):
            yy = r.top() + self._y(db, h)
            p.drawLine(r.left(), int(yy), r.right(), int(yy))
        if self.peak > DB_MIN + 1:
            yp = r.top() + self._y(self.peak, h)
            p.setPen(QPen(QColor("#ff5050") if self.peak > 0 else QColor(240, 240, 240), 2))
            p.drawLine(r.left(), int(yp), r.right(), int(yp))
        p.end()


class Strip(QFrame):
    """Canal do mixer."""
    edited = pyqtSignal(str, str, object)    # trilha, campo, valor

    def __init__(self, name, title, master=False):
        super().__init__()
        self.name = name
        self.master = master
        self.setFrameShape(QFrame.StyledPanel)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        lay.setSpacing(3)
        self.lbl = QLabel(title)
        self.lbl.setAlignment(Qt.AlignCenter)
        self.lbl.setToolTip(title)
        f = self.lbl.font()
        f.setBold(True)
        self.lbl.setFont(f)
        lay.addWidget(self.lbl)
        self.pan = QDial()
        self.pan.setRange(-100, 100)
        self.pan.setNotchesVisible(True)
        self.pan.setFixedSize(QSize(T["row"] + 6, T["row"] + 6))
        self.pan.setToolTip("Pan (esquerda ↔ direita). Duplo clique no rótulo volta ao centro.\n"
                            "Ouvido na prévia fiel e na exportação.")
        self.pan_lbl = QLabel("C")
        self.pan_lbl.setAlignment(Qt.AlignCenter)
        if not master:
            ph = QHBoxLayout()
            ph.addStretch(1)
            ph.addWidget(self.pan)
            ph.addStretch(1)
            lay.addLayout(ph)
            lay.addWidget(self.pan_lbl)
        mid = QHBoxLayout()
        mid.setSpacing(3)
        self.meter_l = Meter()
        self.meter_r = Meter()
        self.fader = QSlider(Qt.Vertical)
        self.fader.setRange(int(DB_MIN * 10), int(DB_MAX * 10))
        self.fader.setPageStep(30)
        self.fader.setToolTip("Ganho da trilha em dB (duplo clique no valor volta a 0 dB)")
        mid.addStretch(1)
        mid.addWidget(self.meter_l)
        mid.addWidget(self.meter_r)
        mid.addWidget(self.fader)
        mid.addStretch(1)
        lay.addLayout(mid, 1)
        self.db = QLabel("0.0 dB")
        self.db.setAlignment(Qt.AlignCenter)
        lay.addWidget(self.db)
        bh = QHBoxLayout()
        bh.setSpacing(2)
        self.b_mute = QToolButton(text="M")
        self.b_mute.setCheckable(True)
        self.b_mute.setToolTip("Mudo")
        self.b_solo = QToolButton(text="S")
        self.b_solo.setCheckable(True)
        self.b_solo.setToolTip("Solo (só as trilhas em solo tocam)")
        if not master:
            bh.addWidget(self.b_mute)
            bh.addWidget(self.b_solo)
            lay.addLayout(bh)
        self._loading = False
        self.fader.valueChanged.connect(self._fader)
        self.pan.valueChanged.connect(self._pan)
        self.b_mute.toggled.connect(lambda on: self._emit("mute", bool(on)))
        self.b_solo.toggled.connect(lambda on: self._emit("solo", bool(on)))
        self.db.mouseDoubleClickEvent = lambda e: self.fader.setValue(0)
        self.pan_lbl.mouseDoubleClickEvent = lambda e: self.pan.setValue(0)
        self.setMinimumWidth(max(64, T["row"] * 2 + 16))

    def _emit(self, field, value):
        if not self._loading:
            self.edited.emit(self.name, field, value)

    def _fader(self, v):
        db = v / 10.0
        self.db.setText("−∞" if db <= DB_MIN + 0.01 else f"{db:+.1f} dB")
        self._emit("gain", db)

    def _pan(self, v):
        self.pan_lbl.setText("C" if v == 0 else (f"E {-v}" if v < 0 else f"D {v}"))
        self._emit("pan", v / 100.0)

    def load(self, gain, pan=0.0, mute=False, solo=False):
        self._loading = True
        self.fader.setValue(int(round(gain * 10)))
        self._fader(self.fader.value())
        self.pan.setValue(int(round(pan * 100)))
        self._pan(self.pan.value())
        self.b_mute.setChecked(mute)
        self.b_solo.setChecked(solo)
        self._loading = False

    def set_levels(self, l_db, r_db):
        self.meter_l.set_level(l_db)
        self.meter_r.set_level(r_db)


class Mixer(QWidget):
    """Painel do mixer. `win` fornece project, history, tl (ondas) e on_edited()."""

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.strips = {}
        self._sig = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(4, 4, 4, 4)
        top = QHBoxLayout()
        self.info = QLabel("Ganho, pan, mudo e solo por trilha.")
        self.info.setWordWrap(True)
        self.b_measure = QPushButton("Medir mixagem (LUFS)")
        self.b_measure.setToolTip("Calcula a loudness integrada e o pico da mixagem final (EBU R128).")
        self.b_measure.clicked.connect(self.win.measure_mix)
        top.addWidget(self.info, 1)
        top.addWidget(self.b_measure)
        outer.addLayout(top)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        outer.addWidget(self.scroll, 1)
        self.inner = QWidget()
        self.row = QHBoxLayout(self.inner)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(4)
        self.scroll.setWidget(self.inner)
        self.decay = QTimer(self, interval=50)
        self.decay.timeout.connect(self._decay)

    @property
    def project(self):
        return self.win.project

    def _audio_tracks(self):
        p = self.project
        return [n for n in p.track_names() if n != "T"]

    def rebuild(self, force=False):
        names = self._audio_tracks()
        sig = tuple(names) + tuple(p.get("name", "") for p in (self.project.track(n) for n in names))
        if sig == self._sig and not force:
            self.refresh()
            return
        self._sig = sig
        while self.row.count():
            it = self.row.takeAt(0)
            w = it.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        self.strips = {}
        for n in names:
            tr = self.project.track(n)
            st = Strip(n, tr.get("name") or n)
            st.edited.connect(self._edited)
            self.row.addWidget(st)
            self.strips[n] = st
        self.row.addStretch(1)
        sep = QFrame()
        sep.setFrameShape(QFrame.VLine)
        self.row.addWidget(sep)
        m = Strip("__master__", "Saída", master=True)
        m.edited.connect(self._edited)
        self.loud = QComboBox()
        from ..mainwindow import LOUDNESS_TARGETS
        for v, name in LOUDNESS_TARGETS:
            self.loud.addItem("Sem alvo" if v is None else name.split(" (")[0], v)
            self.loud.setItemData(self.loud.count() - 1, name, Qt.ToolTipRole)
        self.loud.setToolTip("Alvo de loudness aplicado na exportação")
        self.loud.activated.connect(lambda i: self._edited("__master__", "loudness", self.loud.itemData(i)))
        m.layout().addWidget(self.loud)
        m.setMinimumWidth(max(96, T["row"] * 4))
        self.row.addWidget(m)
        self.strips["__master__"] = m
        self.refresh()

    def refresh(self):
        p = self.project
        for n, st in self.strips.items():
            if n == "__master__":
                st.load(p.master_gain)
                for i in range(self.loud.count()):
                    if self.loud.itemData(i) == p.loudness:
                        self.loud.setCurrentIndex(i)
                continue
            tr = p.track(n)
            st.load(float(tr.get("gain", 0.0) or 0.0), float(tr.get("pan", 0.0) or 0.0),
                    bool(tr.get("mute")), bool(tr.get("solo")))

    def _edited(self, name, field, value):
        win = self.win
        key = ("mixer", name, field)
        if getattr(self, "_last_key", None) != key:
            win.history.push()
            self._last_key = key
        if name == "__master__":
            setattr(self.project, "master_gain" if field == "gain" else field, value)
        else:
            self.project.track(name)[field] = value
        win.on_edited()
        if field in ("mute", "solo"):
            win.tl.update()

    def forget_edit(self):
        self._last_key = None

    # ---------- medidores ----------
    def update_levels(self, t):
        """Níveis aproximados no tempo t a partir dos picos das ondas."""
        if not self.isVisible():
            return
        p = self.project
        waves = getattr(self.win.tl, "waves", {})
        from ..media import WAVE_RATE
        total = 0.0
        starts = {id(c): s for c, s in p.storyline_layout()}
        for n, st in self.strips.items():
            if n == "__master__":
                continue
            lv = 0.0
            if p.audible(n):
                for c in self._clips_on(n):
                    s = starts.get(id(c), c.start) if n == "V1" else c.start
                    if s is None or not (s <= t < s + c.duration):
                        continue
                    m = p.media.get(c.media_id)
                    if m is None or not m.has_audio:
                        continue
                    w = waves.get(c.media_id)
                    if not w:
                        continue
                    lt = t - s
                    src = (c.src_out - lt * c.speed) if c.reverse else (c.src_in + lt * c.speed)
                    i = int(src * WAVE_RATE)
                    seg = w[max(0, i - 2):i + 3]
                    if not seg:
                        continue
                    v = max(seg) / 255.0 * (c.volume_at(lt) if hasattr(c, "volume_at") else c.volume)
                    lv = max(lv, v * db_to_lin(float(p.track(n).get("gain", 0.0) or 0.0)))
            pan = float(p.track(n).get("pan", 0.0) or 0.0)
            l, r = lv * min(1.0, 1 - pan), lv * min(1.0, 1 + pan)
            st.set_levels(lin_to_db(l), lin_to_db(r))
            total += lv * lv
        m = self.strips.get("__master__")
        if m is not None:
            mv = math.sqrt(total) * db_to_lin(p.master_gain)
            m.set_levels(lin_to_db(mv), lin_to_db(mv))
        self.decay.start()

    def _decay(self):
        if self.win.viewer.playing:
            return
        alive = False
        for st in self.strips.values():
            st.set_levels(DB_MIN, DB_MIN)
            alive = alive or st.meter_l.level > DB_MIN + 0.5 or st.meter_l.peak > DB_MIN + 0.5
        if not alive:
            self.decay.stop()

    def _clips_on(self, name):
        p = self.project
        if name == "V1":
            return p.storyline
        if name.startswith("V"):
            k = int(name[1:]) - 2
            return [c for c in p.overlay if c.lane == k]
        if name.startswith("A"):
            k = int(name[1:]) - 1
            return [c for c in p.audio if c.lane == k]
        return []

