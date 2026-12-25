"""Diálogo de exportação: predefinições, vídeo, áudio e imagem, com estimativa de tamanho."""
import json

from ..qt.QtCore import Qt, QSettings
from ..qt.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QTabWidget, QWidget, QComboBox,
                            QDoubleSpinBox, QSpinBox, QCheckBox, QLabel, QDialogButtonBox, QRadioButton,
                            QButtonGroup, QGroupBox)
from .. import formats as F
from .. import model
from .paramform import responsive_form

SR_CHOICES = [(0, "Como o projeto"), (44100, "44,1 kHz"), (48000, "48 kHz"), (96000, "96 kHz")]
LOUD_CHOICES = [("proj", "Como o projeto"), (None, "Desligado"), (-14.0, "−14 LUFS (YouTube, Spotify, redes)"),
                (-16.0, "−16 LUFS (podcasts, Apple)"), (-23.0, "−23 LUFS (TV, EBU R128)"),
                (-24.0, "−24 LUFS (TV, ATSC A/85)")]


def _combo(items, minlen=10):
    cb = QComboBox()
    for data, label in items:
        cb.addItem(label, data)
    cb.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    cb.setMinimumContentsLength(minlen)
    return cb


def _header(cb, text):
    cb.addItem("— " + text + " —", None)
    it = cb.model().item(cb.count() - 1)
    if it is not None:
        it.setEnabled(False)


def _select(cb, data):
    for i in range(cb.count()):
        if cb.itemData(i) == data:
            cb.setCurrentIndex(i)
            return True
    return False


class ExportDialog(QDialog):
    def __init__(self, parent, project, playhead=0.0):
        super().__init__(parent)
        self.project = project
        self.playhead = playhead
        self.setWindowTitle("Exportar")
        self.setMinimumWidth(420)
        lay = QVBoxLayout(self)
        top = QFormLayout()
        self.preset = QComboBox()
        self.preset.addItem("Personalizado", None)
        for name, spec in F.PRESETS:
            self.preset.addItem(name, spec)
        self.preset.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.preset.setMinimumContentsLength(14)
        top.addRow("Predefinição:", self.preset)
        lay.addLayout(top)
        self.tabs = QTabWidget()
        lay.addWidget(self.tabs, 1)
        self._build_video()
        self._build_audio()
        self._build_image()
        bottom = QFormLayout()
        self.only_range = QCheckBox("Só o intervalo marcado (I → O)")
        has_range = project.range_in is not None or project.range_out is not None
        self.only_range.setEnabled(has_range)
        self.only_range.setChecked(has_range)
        self.estimate = QLabel()
        self.estimate.setWordWrap(True)
        bottom.addRow("", self.only_range)
        bottom.addRow("Resultado:", self.estimate)
        lay.addLayout(bottom)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Exportar…")
        bb.button(QDialogButtonBox.Cancel).setText("Cancelar")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        for w in self.findChildren(QComboBox):
            w.currentIndexChanged.connect(self._update)
        for w in self.findChildren(QDoubleSpinBox) + self.findChildren(QSpinBox):
            w.valueChanged.connect(self._update)
        for w in self.findChildren(QCheckBox) + self.findChildren(QRadioButton):
            w.toggled.connect(self._update)
        self.tabs.currentChanged.connect(self._update)
        self.preset.activated.connect(self._apply_preset)
        self.v_fmt.currentIndexChanged.connect(self._fmt_changed)
        self.a_fmt.currentIndexChanged.connect(self._afmt_changed)
        self._restore()
        self._fmt_changed()
        self._afmt_changed()
        self._update()

    # ---------- construção ----------
    def _build_video(self):
        w = QWidget()
        f = QFormLayout(w)
        self.v_fmt = QComboBox()
        for g, items in F.video_formats():
            _header(self.v_fmt, g)
            for fid, label in items:
                self.v_fmt.addItem(label, fid)
        self.v_fmt.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.v_fmt.setMinimumContentsLength(14)
        self.v_cont = _combo([])
        self.v_prof = _combo([])
        self.r_prof = QLabel("Perfil:")
        self.v_q = _combo(F.QUALITIES)
        self.v_mbps = QDoubleSpinBox()
        self.v_mbps.setRange(0.2, 800)
        self.v_mbps.setValue(12)
        self.v_mbps.setSuffix(" Mb/s")
        self.r_mbps = QLabel("Taxa de vídeo:")
        self.v_speed = _combo(F.SPEEDS)
        self.r_speed = QLabel("Codificação:")
        self.v_size = QComboBox()
        self.v_size.addItem(f"Como o projeto ({self.project.width}×{self.project.height})", None)
        last = None
        for g, name, ww, hh in model.CANVAS_PRESETS:
            if g != last:
                _header(self.v_size, g)
                last = g
            self.v_size.addItem("   " + name, (ww, hh))
        _header(self.v_size, "Mesma proporção do projeto")
        for k in (2560, 1280, 960, 640, 480):
            self.v_size.addItem(f"   {k} px de largura", (k, None))
        self.v_size.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.v_size.setMinimumContentsLength(12)
        self.v_fit = _combo([("", "Como o projeto")] + list(model.FIT_MODES))
        self.r_fit = QLabel("Enquadrar:")
        self.v_fps = _combo([(0, "Como o projeto")] + [(v, f"{v:g} q/s") for v in model.FPS_PRESETS])
        self.v_ac = _combo([])
        self.r_ac = QLabel("Áudio:")
        self.v_abr = _combo([(k, f"{k} kb/s") for k in (96, 128, 160, 192, 256, 320, 384, 448)])
        self.r_abr = QLabel("Taxa de áudio:")
        self.v_sr = _combo(SR_CHOICES)
        self.v_ch = _combo([(2, "Estéreo"), (1, "Mono")])
        self.v_loud = _combo(LOUD_CHOICES)
        f.addRow("Formato:", self.v_fmt)
        f.addRow("Contêiner:", self.v_cont)
        f.addRow(self.r_prof, self.v_prof)
        f.addRow("Qualidade:", self.v_q)
        f.addRow(self.r_mbps, self.v_mbps)
        f.addRow(self.r_speed, self.v_speed)
        f.addRow("Tamanho:", self.v_size)
        f.addRow(self.r_fit, self.v_fit)
        f.addRow("Quadros/s:", self.v_fps)
        f.addRow(self.r_ac, self.v_ac)
        f.addRow(self.r_abr, self.v_abr)
        f.addRow("Amostragem:", self.v_sr)
        f.addRow("Canais:", self.v_ch)
        f.addRow("Loudness:", self.v_loud)
        self.vform = f
        self.tabs.addTab(w, "Vídeo")

    def _build_audio(self):
        w = QWidget()
        f = QFormLayout(w)
        self.a_fmt = _combo([(x[0], x[1]) for x in F.audio_formats()])
        self.a_codec = _combo([])
        self.r_acodec = QLabel("Precisão:")
        self.a_abr = _combo([(k, f"{k} kb/s") for k in (64, 96, 128, 160, 192, 256, 320)])
        self.r_aabr = QLabel("Taxa:")
        self.a_sr = _combo(SR_CHOICES)
        self.a_ch = _combo([(2, "Estéreo"), (1, "Mono")])
        self.a_loud = _combo(LOUD_CHOICES)
        self.a_stems = QCheckBox("Um arquivo por trilha (stems)")
        self.a_stems.setToolTip("Exporta cada trilha com som separadamente, para mixar em outro programa.")
        f.addRow("Formato:", self.a_fmt)
        f.addRow(self.r_acodec, self.a_codec)
        f.addRow(self.r_aabr, self.a_abr)
        f.addRow("Amostragem:", self.a_sr)
        f.addRow("Canais:", self.a_ch)
        f.addRow("Loudness:", self.a_loud)
        f.addRow("", self.a_stems)
        self.aform = f
        self.tabs.addTab(w, "Áudio")

    def _build_image(self):
        w = QWidget()
        v = QVBoxLayout(w)
        self.i_mode = QButtonGroup(self)
        self.i_still = QRadioButton("Quadro na agulha")
        self.i_seq = QRadioButton("Sequência de imagens (um arquivo por quadro)")
        self.i_contact = QRadioButton("Folha de contato (miniaturas do projeto)")
        for k, b in enumerate((self.i_still, self.i_seq, self.i_contact)):
            self.i_mode.addButton(b, k)
            v.addWidget(b)
        self.i_still.setChecked(True)
        f = QFormLayout()
        self.i_fmt = _combo([(x[0], x[1]) for x in F.image_formats()])
        self.i_size = QComboBox()
        self.i_size.addItem(f"Como o projeto ({self.project.width}×{self.project.height})", None)
        for k in (3840, 1920, 1280, 640):
            self.i_size.addItem(f"{k} px de largura", (k, None))
        self.i_cols = QSpinBox()
        self.i_cols.setRange(1, 12)
        self.i_cols.setValue(4)
        self.i_rows = QSpinBox()
        self.i_rows.setRange(1, 20)
        self.i_rows.setValue(4)
        self.r_grid = QLabel("Grade:")
        gh = QHBoxLayout()
        gh.addWidget(self.i_cols)
        gh.addWidget(QLabel("×"))
        gh.addWidget(self.i_rows)
        gh.addStretch(1)
        f.addRow("Formato:", self.i_fmt)
        f.addRow("Tamanho:", self.i_size)
        f.addRow(self.r_grid, gh)
        v.addLayout(f)
        v.addStretch(1)
        self.iform = f
        self.tabs.addTab(w, "Imagem")

    # ---------- reações ----------
    def _fmt_changed(self, *_):
        fid = self.v_fmt.currentData()
        if fid is None:
            return
        vf = F.vformat(fid)
        cur = self.v_cont.currentData()
        self.v_cont.blockSignals(True)
        self.v_cont.clear()
        for ext in vf[4]:
            self.v_cont.addItem(F.CONTAINERS.get(ext, (ext.upper(),))[0] if ext in F.CONTAINERS else ext.upper(),
                                ext)
        _select(self.v_cont, cur)
        self.v_cont.blockSignals(False)
        prof = vf[6]
        self.v_prof.blockSignals(True)
        self.v_prof.clear()
        for k, label in prof or []:
            self.v_prof.addItem(label, k)
        if prof:
            _select(self.v_prof, "3" if fid == "prores" else "dnxhr_hq")
        self.v_prof.blockSignals(False)
        self._update()

    def _afmt_changed(self, *_):
        afid = self.a_fmt.currentData()
        af = next((x for x in F.AUDIO_FORMATS if x[0] == afid), None)
        self.a_codec.blockSignals(True)
        self.a_codec.clear()
        for c in (af[3] if af else []):
            self.a_codec.addItem(F.AUDIO_CODECS[c][0], c)
        self.a_codec.blockSignals(False)
        self._update()

    def _update(self, *_):
        if not hasattr(self, "i_rows"):
            return
        fid = self.v_fmt.currentData() or "h264"
        vf = F.vformat(fid)
        anim = vf[2] == "Animação (sem som)"
        lossless = fid in ("prores", "dnxhr", "ffv1", "utvideo")
        self.r_prof.setVisible(bool(vf[6]))
        self.v_prof.setVisible(bool(vf[6]))
        self.v_q.setEnabled(not lossless)
        br = self.v_q.currentData() == "bitrate" and not lossless and not anim
        self.r_mbps.setVisible(br)
        self.v_mbps.setVisible(br)
        sp = fid in ("h264", "hevc", "av1", "vp9") or fid.endswith("_nvenc")
        self.r_speed.setVisible(sp)
        self.v_speed.setVisible(sp)
        size = self._size()
        diff = abs(size[0] / size[1] - self.project.width / self.project.height) > 0.01
        self.r_fit.setVisible(diff)
        self.v_fit.setVisible(diff)
        ext = self.v_cont.currentData() or vf[4][0]
        okc = F.CONTAINERS.get(ext, ("", [], []))[1]
        cur = self.v_ac.currentData()
        self.v_ac.blockSignals(True)
        self.v_ac.clear()
        for c in okc:
            self.v_ac.addItem(F.AUDIO_CODECS[c][0], c)
        if not _select(self.v_ac, cur) and okc and lossless and any(c.startswith("pcm") for c in okc):
            _select(self.v_ac, next(c for c in okc if c.startswith("pcm")))
        self.v_ac.blockSignals(False)
        for w in (self.r_ac, self.v_ac):
            w.setVisible(not anim)
        lossy_a = bool(self.v_ac.currentData()) and F.AUDIO_CODECS[self.v_ac.currentData()][2] is not None
        self.r_abr.setVisible(lossy_a and not anim)
        self.v_abr.setVisible(lossy_a and not anim)
        afid = self.a_fmt.currentData()
        ac = self.a_codec.currentData()
        self.r_acodec.setVisible(self.a_codec.count() > 1)
        self.a_codec.setVisible(self.a_codec.count() > 1)
        alossy = bool(ac) and F.AUDIO_CODECS[ac][2] is not None
        self.r_aabr.setVisible(alossy)
        self.a_abr.setVisible(alossy)
        contact = self.i_contact.isChecked()
        self.r_grid.setVisible(contact)
        self.i_cols.setVisible(contact)
        self.i_rows.setVisible(contact)
        self.only_range.setVisible(not self.i_still.isChecked() or self.tabs.currentIndex() != 2)
        self.estimate.setText(self._estimate())
        for form in (self.vform, self.aform, self.iform):
            responsive_form(form, self.width() - 40)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._update()

    def _size(self):
        p = self.project
        d = self.v_size.currentData()
        if not d:
            return p.width, p.height
        w, h = d
        if not h:
            h = int(w * p.height / p.width) // 2 * 2
        return w, h

    def _duration(self):
        p = self.project
        if self.only_range.isChecked() and self.only_range.isEnabled():
            a = p.range_in or 0.0
            b = p.range_out if p.range_out is not None else p.duration()
            return max(0.0, b - a)
        return p.duration()

    def _estimate(self):
        dur = self._duration()
        tab = self.tabs.currentIndex()
        p = self.project
        if tab == 0:
            fid = self.v_fmt.currentData() or "h264"
            size = self._size()
            fps = self.v_fps.currentData() or p.fps
            if fid == "gif":
                fps = min(float(fps), 15)
            mb = F.estimate_mbps(fid, self.v_q.currentData(), size[0], size[1], fps, self.v_mbps.value(),
                                 self.v_prof.currentData())
            ac = self.v_ac.currentData()
            akb = (F.AUDIO_CODECS[ac][2] and (self.v_abr.currentData() or 192)) if ac else 0
            if ac and not F.AUDIO_CODECS[ac][2]:
                akb = (self.v_sr.currentData() or p.sample_rate) * 2 * 24 / 1000 * 0.75
            total = (mb * 1000 + (akb or 0)) * dur / 8 / 1000
            approx = "≈ " if self.v_q.currentData() != "bitrate" else ""
            warn = ""
            if fid == "dnxhr" and (size[0] < 256 or size[1] < 120):
                warn = " · ⚠ o DNxHR exige no mínimo 256×120"
            if fid.startswith(("h264", "hevc")) and (size[0] > 4096 or size[1] > 4096) and fid != "hevc":
                warn = " · ⚠ acima de 4096 px alguns aparelhos não tocam H.264"
            return (f"{size[0]}×{size[1]} · {fps:g} q/s · {self._fmt_t(dur)} · "
                    f"{approx}{self._fmt_mb(total)}{warn}")
        if tab == 1:
            ac = self.a_codec.currentData()
            if not ac:
                return ""
            sr = self.a_sr.currentData() or p.sample_rate
            ch = self.a_ch.currentData()
            kb = F.AUDIO_CODECS[ac][2] and (self.a_abr.currentData() or 192)
            if not kb:
                bits = {"pcm24": 24, "pcm24be": 24, "pcm32f": 32}.get(ac, 16)
                kb = sr * ch * bits / 1000 * (0.6 if ac in ("flac", "alac") else 1.0)
            n = 1
            if self.a_stems.isChecked():
                f = getattr(self.parent(), "_tracks_with_sound", None)
                n = len(f()) if f else len([x for x in p.track_names() if x != "T"])
            return f"{sr / 1000:g} kHz · {'estéreo' if ch == 2 else 'mono'} · {self._fmt_t(dur)} · " \
                   f"≈ {self._fmt_mb(kb * dur / 8 / 1000 * n)}" + (f" em {n} arquivos" if n > 1 else "")
        if self.i_seq.isChecked():
            n = int(dur * float(p.fps))
            return f"{n} imagens numeradas numa pasta"
        if self.i_contact.isChecked():
            return f"{self.i_cols.value() * self.i_rows.value()} miniaturas numa imagem"
        return "Uma imagem do quadro sob a agulha"

    @staticmethod
    def _fmt_t(s):
        s = int(round(s))
        return f"{s // 60}:{s % 60:02d}" if s < 3600 else f"{s // 3600}:{(s // 60) % 60:02d}:{s % 60:02d}"

    @staticmethod
    def _fmt_mb(mb):
        return f"{mb * 1000:.0f} KB" if mb < 1 else (f"{mb:.1f} MB" if mb < 1000 else f"{mb / 1000:.2f} GB")

    # ---------- predefinições ----------
    def _apply_preset(self, i):
        spec = self.preset.itemData(i)
        if not spec:
            return
        self.preset.blockSignals(True)
        if spec.get("kind") == "audio":
            self.tabs.setCurrentIndex(1)
            _select(self.a_fmt, spec.get("afmt", "mp3"))
            self._afmt_changed()
            if spec.get("acodec"):
                _select(self.a_codec, spec["acodec"])
            if spec.get("abr"):
                _select(self.a_abr, spec["abr"])
            _select(self.a_sr, spec.get("sr", 0))
            _select(self.a_ch, spec.get("channels", 2))
            _select(self.a_loud, spec["loudness"] if "loudness" in spec else "proj")
        else:
            self.tabs.setCurrentIndex(0)
            _select(self.v_fmt, spec.get("vfmt", "h264"))
            self._fmt_changed()
            _select(self.v_cont, spec.get("ext"))
            if spec.get("profile"):
                _select(self.v_prof, spec["profile"])
            _select(self.v_q, spec.get("quality", "high"))
            size = spec.get("size")
            if size:
                if not _select(self.v_size, tuple(size)):
                    self.v_size.addItem(f"   {size[0]}×{size[1]}" if size[1] else f"   {size[0]} px de largura",
                                        tuple(size))
                    _select(self.v_size, tuple(size))
            else:
                self.v_size.setCurrentIndex(0)
            _select(self.v_fit, spec.get("fit", ""))
            _select(self.v_fps, spec.get("fps", 0))
            self._update()
            if spec.get("acodec"):
                _select(self.v_ac, spec["acodec"])
            if spec.get("abr"):
                _select(self.v_abr, spec["abr"])
            _select(self.v_loud, spec["loudness"] if "loudness" in spec else "proj")
        self.preset.blockSignals(False)
        self._update()

    # ---------- resultado ----------
    def spec(self):
        """Escolhas como dicionário para render.build_export_command (+ 'stems', 'ext')."""
        p = self.project
        s = {}
        if self.only_range.isChecked() and self.only_range.isEnabled():
            s["start"] = p.range_in or 0.0
            s["end"] = p.range_out
        tab = self.tabs.currentIndex()
        if tab == 0:
            fid = self.v_fmt.currentData() or "h264"
            s.update(kind="video", vfmt=fid, ext=self.v_cont.currentData() or F.vformat(fid)[4][0],
                     quality=self.v_q.currentData(), mbps=self.v_mbps.value(), speed=self.v_speed.currentData(),
                     profile=self.v_prof.currentData(), acodec=self.v_ac.currentData(),
                     abr=self.v_abr.currentData(), channels=self.v_ch.currentData())
            if self.v_size.currentData():
                s["size"] = tuple(self.v_size.currentData())
                if self.v_fit.currentData():
                    s["fit"] = self.v_fit.currentData()
            if self.v_fps.currentData():
                s["fps"] = self.v_fps.currentData()
            if self.v_sr.currentData():
                s["sr"] = self.v_sr.currentData()
            if self.v_loud.currentData() != "proj":
                s["loudness"] = self.v_loud.currentData()
        elif tab == 1:
            afid = self.a_fmt.currentData()
            af = next(x for x in F.AUDIO_FORMATS if x[0] == afid)
            s.update(kind="audio", afmt=afid, ext=af[2], acodec=self.a_codec.currentData(),
                     abr=self.a_abr.currentData(), channels=self.a_ch.currentData(),
                     stems=self.a_stems.isChecked())
            if self.a_sr.currentData():
                s["sr"] = self.a_sr.currentData()
            if self.a_loud.currentData() != "proj":
                s["loudness"] = self.a_loud.currentData()
        else:
            f = F.iformat(self.i_fmt.currentData())
            mode = ("still", "sequence", "contact")[self.i_mode.checkedId()]
            s.update(kind="image" if mode == "still" else mode, ifmt=f[0], ext=f[2],
                     cols=self.i_cols.value(), rows=self.i_rows.value())
            if self.i_size.currentData():
                s["size"] = self.i_size.currentData()
            s.pop("start", None) if mode == "still" else None
            s.pop("end", None) if mode == "still" else None
        return s

    def accept(self):
        st = QSettings("Pou", "Directeur")
        st.setValue("export/last", json.dumps(dict(tab=self.tabs.currentIndex(), vfmt=self.v_fmt.currentData(),
                                                   ext=self.v_cont.currentData(), q=self.v_q.currentData(),
                                                   speed=self.v_speed.currentData(), afmt=self.a_fmt.currentData(),
                                                   ifmt=self.i_fmt.currentData())))
        super().accept()

    def _restore(self):
        try:
            d = json.loads(QSettings("Pou", "Directeur").value("export/last", "") or "{}")
        except Exception:
            d = {}
        if not _select(self.v_fmt, d.get("vfmt", "h264")):
            _select(self.v_fmt, "h264")
        self._fmt_changed()
        _select(self.v_cont, d.get("ext"))
        _select(self.v_q, d.get("q", "high"))
        _select(self.v_speed, d.get("speed", "medium"))
        _select(self.a_fmt, d.get("afmt", "mp3"))
        _select(self.i_fmt, d.get("ifmt", "png"))
        self.tabs.setCurrentIndex(int(d.get("tab", 0)))
