"""Janela principal do Directeur."""
import os

import json
import tempfile

from .qt.QtCore import Qt, QSize, QMimeData, QProcess, pyqtSignal, QObject, QSettings, QTimer
from .qt.QtGui import QIcon, QPixmap, QKeySequence, QColor, QPalette, QFont
from .qt.QtWidgets import (QMainWindow, QWidget, QSplitter, QListWidget, QListWidgetItem,
                             QVBoxLayout, QHBoxLayout, QPushButton, QToolButton, QFileDialog,
                             QMessageBox, QAction, QFormLayout, QLabel, QDoubleSpinBox, QSlider,
                             QComboBox, QDialog, QDialogButtonBox, QProgressDialog, QGroupBox,
                             QApplication, QStyle, QAbstractItemView, QScrollArea, QFrame,
                             QCheckBox, QPlainTextEdit, QFontComboBox, QColorDialog, QDockWidget,
                             QProgressBar, QTabWidget, QLineEdit, QListView, QActionGroup, QSizePolicy,
                             QFrame as _QFrame, QMenu, QInputDialog)

from . import APP_NAME, __version__
from . import media as mediamod
from . import model, render
from . import titles as titlesmod
from . import srt as srtmod
from .widgets import ColorWheel, TimecodeEdit, CurveEditor, FrameCanvas
from .previewcache import PreviewCache, PREVIEW_HEIGHTS
from .ui.tokens import T
from .ui.shell import Shell, PRESETS
from .ui.browser import Browser
from .ui.paramform import ParamForm, responsive_form
from . import effects as fx
from . import plugins
from .assistants import detect_scenes, detect_silences, transcribe, whisper_cmd, manifests, call_assistant
from .model import Project, History
from .preview import Viewer, HAVE_MM
from .timeline import TimelinePanel, MEDIA_MIME, fmt_tc

PROJECT_FILTER = "Projeto Directeur (*.directeur *.ciseaux *.tesoura)"
RESOLUTIONS = [(name, w, h) for _g, name, w, h in model.CANVAS_PRESETS]
FPS_LIST = model.FPS_PRESETS
LOUDNESS_TARGETS = [(None, "Desligado"), (-14.0, "−14 LUFS (YouTube, Spotify, redes)"),
                    (-16.0, "−16 LUFS (podcasts, Apple)"), (-23.0, "−23 LUFS (TV, EBU R128)"),
                    (-24.0, "−24 LUFS (TV, ATSC A/85)")]
SAMPLE_RATES = [44100, 48000, 96000]
CHANNEL_MODES = [("stereo", "Estéreo (original)"), ("mono", "Mono (soma L+R)"), ("left", "Só o esquerdo"),
                 ("right", "Só o direito"), ("swap", "Inverter L ↔ R")]
SLOWMO_MODES = [("none", "Repetir quadros"), ("blend", "Suave (mistura de quadros)"),
                ("flow", "Fluida (interpolação de movimento, lenta)")]


def fill_canvas_combo(cb, with_custom=True):
    """Formatos de tela agrupados por orientação; cabeçalhos não selecionáveis."""
    from .qt.QtGui import QStandardItemModel
    cb.clear()
    last = None
    for g, name, w, h in model.CANVAS_PRESETS:
        if g != last:
            cb.addItem("— " + g + " —", None)
            it = cb.model().item(cb.count() - 1)
            if it is not None:
                it.setEnabled(False)
            last = g
        cb.addItem("   " + name, (w, h))
    if with_custom:
        cb.addItem("— Outro —", None)
        it = cb.model().item(cb.count() - 1)
        if it is not None:
            it.setEnabled(False)
        cb.addItem("   Personalizado…", "custom")


class MediaList(QListWidget):
    """Biblioteca de mídia com arrastar para a linha do tempo."""
    filesDropped = pyqtSignal(list)
    activated2 = pyqtSignal(str)

    def __init__(self):
        super().__init__()
        self.setViewMode(QListWidget.IconMode)
        self.setIconSize(QSize(128, 72))
        self.setGridSize(QSize(146, 106))
        self.setResizeMode(QListWidget.Adjust)
        self.setMovement(QListWidget.Static)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDragDropMode(QAbstractItemView.DragDrop)
        self.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.setWordWrap(True)
        self.itemDoubleClicked.connect(lambda it: self.activated2.emit(it.data(Qt.UserRole)))

    def mimeData(self, items):
        md = QMimeData()
        if items:
            md.setData(MEDIA_MIME, items[0].data(Qt.UserRole).encode())
        return md

    def mimeTypes(self):
        return [MEDIA_MIME, "text/uri-list"]

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
        else:
            super().dragEnterEvent(e)

    def dragMoveEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
        else:
            super().dragMoveEvent(e)

    def dropEvent(self, e):
        if e.mimeData().hasUrls():
            self.filesDropped.emit([u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()])
            e.acceptProposedAction()


class _Thumbs(QObject):
    done = pyqtSignal(str, str)
    wave = pyqtSignal(str, bytes)
    proxy = pyqtSignal(str, str, int, int)   # media_id, caminho, feitos, total
    compat = pyqtSignal(int)                 # proxies de compatibilidade prontos


class Inspector(QScrollArea):
    """Propriedades do clipe/título selecionado ou do projeto."""
    changed = pyqtSignal()

    def __init__(self, win):
        super().__init__()
        self.win = win
        self.clip = None
        self._loading = False
        self._last_key = None
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setMinimumWidth(330)
        inner = QWidget()
        self.setWidget(inner)
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(6, 6, 6, 6)
        self.title = QLabel("<b>Projeto</b>")
        lay.addWidget(self.title)

        # --- clipe ---
        self.clip_box = QGroupBox("Clipe")
        f = QFormLayout(self.clip_box)
        self.l_file = QLabel()
        self.l_file.setWordWrap(True)
        self.l_src = QLabel()
        self.l_src.setWordWrap(True)
        self.s_dur = self._spin(0.1, 36000, " s")
        self.s_speed = self._spin(0.25, 4.0, "×")
        self.s_speed.setSingleStep(0.25)
        self.s_vol = QSlider(Qt.Horizontal)
        self.s_vol.setRange(0, 200)
        self.s_vol.setMinimumWidth(90)
        self.l_vol = QLabel("100%")
        vh = QHBoxLayout()
        vh.addWidget(self.s_vol)
        vh.addWidget(self.l_vol)
        self.vk_add = QToolButton(text="◆")
        self.vk_add.setToolTip("Keyframe de volume na agulha (automação de volume)")
        self.vk_clear = QToolButton(text="✕")
        self.vk_clear.setToolTip("Apagar todos os keyframes de volume")
        vh.addWidget(self.vk_add)
        vh.addWidget(self.vk_clear)
        self.c_ttype = QComboBox()
        for g, items in fx.transitions(mediamod.ffmpeg_major() or 99):
            self.c_ttype.addItem(f"— {g} —", None)
            it = self.c_ttype.model().item(self.c_ttype.count() - 1)
            if it is not None:
                it.setEnabled(False)
            for tid, name in items:
                self.c_ttype.addItem(name, tid)
        self.s_trans = self._spin(0, 10, " s")
        self.s_fin = self._spin(0, 60, " s")
        self.s_fout = self._spin(0, 60, " s")
        f.addRow("Arquivo:", self.l_file)
        f.addRow("Origem:", self.l_src)
        f.addRow("Duração:", self.s_dur)
        self.r_speed = QLabel("Velocidade:")
        f.addRow(self.r_speed, self.s_speed)
        f.addRow("Volume:", vh)
        self.r_ttype = QLabel("Transição:")
        f.addRow(self.r_ttype, self.c_ttype)
        self.r_trans = QLabel("Duração da transição:")
        f.addRow(self.r_trans, self.s_trans)
        self.r_fin = QLabel("Fade de entrada:")
        f.addRow(self.r_fin, self.s_fin)
        self.r_fout = QLabel("Fade de saída:")
        f.addRow(self.r_fout, self.s_fout)
        self.c_fit = QComboBox()
        self.c_fit.addItem("Padrão do projeto", "")
        for k, name in model.FIT_MODES:
            self.c_fit.addItem(name, k)
        self.r_fit = QLabel("Enquadramento:")
        f.addRow(self.r_fit, self.c_fit)
        self.c_slow = QComboBox()
        for k, name in SLOWMO_MODES:
            self.c_slow.addItem(name, k)
        self.r_slow = QLabel("Câmera lenta:")
        f.addRow(self.r_slow, self.c_slow)
        self.c_chan = QComboBox()
        for k, name in CHANNEL_MODES:
            self.c_chan.addItem(name, k)
        self.r_chan = QLabel("Canais de áudio:")
        f.addRow(self.r_chan, self.c_chan)
        self.c_astream = QComboBox()
        self.r_astream = QLabel("Faixa de áudio:")
        f.addRow(self.r_astream, self.c_astream)
        self.b_analyze = QPushButton("Analisar e nivelar volume")
        self.b_analyze.setToolTip("Mede o volume do clipe (EBU R128) e ajusta o ganho para −16 LUFS.")
        f.addRow("", self.b_analyze)
        self.l_tech = QLabel()
        self.l_tech.setWordWrap(True)
        self.l_tech.setStyleSheet("color: palette(mid);")
        f.addRow(self.l_tech)
        for cb in (self.c_fit, self.c_slow, self.c_chan, self.c_astream):
            cb.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            cb.setMinimumContentsLength(8)
        lay.addWidget(self.clip_box)

        # --- cor ---
        self.color_box = QGroupBox("Imagem e cor")
        g = QFormLayout(self.color_box)
        self.k_bri = self._slider(-100, 100)
        self.k_con = self._slider(0, 200)
        self.k_sat = self._slider(0, 300)
        self.k_gam = self._slider(10, 300)
        g.addRow("Brilho:", self.k_bri)
        g.addRow("Contraste:", self.k_con)
        g.addRow("Saturação:", self.k_sat)
        g.addRow("Gama:", self.k_gam)
        wl = QHBoxLayout()
        self.w_sh = ColorWheel("Sombras")
        self.w_mi = ColorWheel("Meios-tons")
        self.w_hi = ColorWheel("Luzes")
        for w in (self.w_sh, self.w_mi, self.w_hi):
            wl.addWidget(w)
        g.addRow(wl)
        cvh = QHBoxLayout()
        self.cv_ch = QComboBox()
        for k, name in (("master", "Curva geral"), ("r", "Vermelho"), ("g", "Verde"), ("b", "Azul")):
            self.cv_ch.addItem(name, k)
        self.cv_reset = QPushButton("Zerar curva")
        cvh.addWidget(self.cv_ch, 1)
        cvh.addWidget(self.cv_reset)
        g.addRow(cvh)
        self.cv = CurveEditor()
        g.addRow(self.cv)
        fl = QHBoxLayout()
        self.k_hflip = QCheckBox("Espelhar")
        self.k_vflip = QCheckBox("Inverter")
        b_reset = QPushButton("Restaurar")
        fl.addWidget(self.k_hflip)
        fl.addWidget(self.k_vflip)
        fl.addStretch(1)
        fl.addWidget(b_reset)
        g.addRow(fl)

        lay.addWidget(self.color_box)

        # --- transição selecionada ---
        self.trans_box = QGroupBox("Transição")
        tf = QFormLayout(self.trans_box)
        self.tr_type = QComboBox()
        self.tr_type.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.tr_type.setMinimumContentsLength(8)
        for g, lst in fx.transitions(mediamod.ffmpeg_major() or 99):
            self.tr_type.addItem(f"— {g} —", None)
            self.tr_type.model().item(self.tr_type.count() - 1).setEnabled(False)
            for tid, name in lst:
                self.tr_type.addItem(name, tid)
        self.tr_dur = self._spin(0.04, 10, " s")
        trb = QHBoxLayout()
        self.tr_all = QPushButton("Aplicar a todos os cortes")
        self.tr_del = QPushButton("Remover")
        trb.addWidget(self.tr_all)
        trb.addWidget(self.tr_del)
        self.tr_info = QLabel()
        self.tr_info.setWordWrap(True)
        tf.addRow("Tipo:", self.tr_type)
        tf.addRow("Duração:", self.tr_dur)
        tf.addRow(trb)
        tf.addRow(self.tr_info)
        lay.addWidget(self.trans_box)
        self.trans_clip = None

        # --- pilha de efeitos ---
        self.fx_box = QGroupBox("Efeitos")
        fxl = QVBoxLayout(self.fx_box)
        fxl.setContentsMargins(6, 6, 6, 6)
        self.fx_cards = QVBoxLayout()
        self.fx_cards.setSpacing(6)
        fxl.addLayout(self.fx_cards)
        self.fx_add = QToolButton(text="＋ Adicionar efeito")
        self.fx_add.setPopupMode(QToolButton.InstantPopup)
        self.fx_add.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.fx_add.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        fxl.addWidget(self.fx_add)
        self.fx_empty = QLabel("Nenhum efeito. Arraste do painel Efeitos ou use o botão acima.")
        self.fx_empty.setWordWrap(True)
        fxl.addWidget(self.fx_empty)
        lay.addWidget(self.fx_box)
        self._fx_sig = None

        # --- posição e movimento ---
        self.motion_box = QGroupBox("Posição e movimento")
        mf = QFormLayout(self.motion_box)
        self.m_x = self._spin(-2, 2, "")
        self.m_y = self._spin(-2, 2, "")
        self.m_s = self._spin(0.05, 5, "×")
        for w in (self.m_x, self.m_y, self.m_s):
            w.setSingleStep(0.05)
        kh2 = QHBoxLayout()
        self.kf_add = QToolButton(text="◆ Keyframe")
        self.kf_add.setToolTip("Criar keyframe na agulha com os valores atuais")
        self.kf_del = QToolButton(text="✕")
        self.kf_del.setToolTip("Apagar o keyframe na agulha")
        self.kf_prev = QToolButton(text="◀")
        self.kf_next = QToolButton(text="▶")
        self.kf_prev.setToolTip("Keyframe anterior")
        self.kf_next.setToolTip("Próximo keyframe")
        self.kf_clear = QToolButton(text="Limpar")
        for w in (self.kf_add, self.kf_del, self.kf_prev, self.kf_next, self.kf_clear):
            kh2.addWidget(w)
        kh2.addStretch(1)
        self.kf_ease = QComboBox()
        self.kf_ease.addItem("Suave", "smooth")
        self.kf_ease.addItem("Linear", "linear")
        self.kf_info = QLabel()
        self.kf_info.setStyleSheet("color:#bbb; font-size:11px;")
        self.m_op = self._slider(0, 100)
        self.r_op = QLabel("Opacidade:")
        mf.addRow("Horizontal:", self.m_x)
        mf.addRow("Vertical:", self.m_y)
        mf.addRow("Escala:", self.m_s)
        mf.addRow(self.r_op, self.m_op)
        mf.addRow(kh2)
        mf.addRow("Interpolação:", self.kf_ease)
        mf.addRow(self.kf_info)
        self.m_note = QLabel()
        self.m_note.setWordWrap(True)
        self.m_note.setStyleSheet("color:#999; font-size:11px;")
        mf.addRow(self.m_note)
        lay.addWidget(self.motion_box)

        # --- chroma key ---
        self.key_box = QGroupBox("Chroma key (fundo verde/azul)")
        kf = QFormLayout(self.key_box)
        self.k_on = QCheckBox("Remover cor")
        self.k_color = QPushButton()
        kh = QHBoxLayout()
        kh.addWidget(self.k_on)
        kh.addWidget(self.k_color)
        self.k_simi = self._slider(1, 60)
        self.k_blend = self._slider(0, 50)
        kf.addRow(kh)
        kf.addRow("Tolerância:", self.k_simi)
        kf.addRow("Suavidade:", self.k_blend)
        lay.addWidget(self.key_box)

        # --- máscara (V2) ---
        self.mask_box = QGroupBox("Máscara de forma")
        mk = QFormLayout(self.mask_box)
        self.q_shape = QComboBox()
        for k, name in (("", "Nenhuma"), ("ellipse", "Elipse / círculo"),
                        ("rounded", "Retângulo arredondado"), ("rect", "Retângulo"),
                        ("path", "Desenhada à mão")):
            self.q_shape.addItem(name, k)
        self.q_w = self._slider(5, 100)
        self.q_h = self._slider(5, 100)
        self.q_f = self._slider(0, 40)
        mk.addRow("Forma:", self.q_shape)
        mk.addRow("Largura:", self.q_w)
        mk.addRow("Altura:", self.q_h)
        mk.addRow("Borda suave:", self.q_f)
        self.q_draw = QPushButton("Desenhar a máscara…")
        self.q_inv = QCheckBox("Inverter (mostrar o lado de fora)")
        mk.addRow("", self.q_draw)
        mk.addRow("", self.q_inv)
        self.r_qw, self.r_qh = mk.labelForField(self.q_w), mk.labelForField(self.q_h)
        lay.addWidget(self.mask_box)

        # --- rastreamento de movimento ---
        self.track_box = QGroupBox("Rastreamento de movimento")
        tk = QFormLayout(self.track_box)
        self.tk_info = QLabel()
        self.tk_info.setWordWrap(True)
        self.tk_run = QPushButton("Rastrear objeto…")
        self.tk_fx = QComboBox()
        for k, name in (("", "Só rastrear (outro clipe segue)"), ("blur", "Desfocar a região"),
                        ("pixelate", "Pixelizar a região")):
            self.tk_fx.addItem(name, k)
        self.tk_fx.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.tk_fx.setMinimumContentsLength(8)
        self.tk_amt = self._slider(5, 100)
        self.tk_grow = self._slider(50, 300)
        self._tk_base = {}          # tamanho da região marcada, por clipe (o deslizante é relativo a ele)
        self.tk_clear = QPushButton("Apagar rastreamento")
        self.tk_follow = QPushButton("Seguir o objeto rastreado na V1")
        self.tk_follow.setToolTip("Cria keyframes para este clipe acompanhar o objeto rastreado no clipe da V1 "
                                  "abaixo dele (um nome, uma seta, um selo).")
        tk.addRow(self.tk_info)
        tk.addRow("", self.tk_run)
        tk.addRow("Efeito:", self.tk_fx)
        tk.addRow("Intensidade:", self.tk_amt)
        tk.addRow("Tamanho da região:", self.tk_grow)
        tk.addRow("", self.tk_clear)
        tk.addRow("", self.tk_follow)
        self.r_tkfx, self.r_tkamt, self.r_tkgrow = (tk.labelForField(self.tk_fx), tk.labelForField(self.tk_amt),
                                                   tk.labelForField(self.tk_grow))
        lay.addWidget(self.track_box)

        # --- multicâmera ---
        self.mc_box = QGroupBox("Multicâmera")
        mc = QFormLayout(self.mc_box)
        self.mc_angle = QComboBox()
        self.mc_audio = QComboBox()
        for cb in (self.mc_angle, self.mc_audio):
            cb.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            cb.setMinimumContentsLength(8)
        self.mc_info = QLabel("Durante a reprodução, as teclas 1 a 9 cortam na agulha e trocam de ângulo "
                              "(veja o painel Ângulos).")
        self.mc_info.setWordWrap(True)
        mc.addRow("Ângulo deste trecho:", self.mc_angle)
        mc.addRow("Som:", self.mc_audio)
        mc.addRow(self.mc_info)
        lay.addWidget(self.mc_box)

        # --- efeitos de vídeo ---
        self.vfx_box = QGroupBox("Ajustes rápidos de vídeo")
        ff = QFormLayout(self.vfx_box)
        self.x_temp = self._slider(-100, 100)
        self.x_hue = self._slider(-180, 180)
        self.x_sharp = self._slider(0, 200)
        self.x_blur = self._slider(0, 200)
        ff.addRow("Temperatura:", self.x_temp)
        ff.addRow("Matiz:", self.x_hue)
        ff.addRow("Nitidez:", self.x_sharp)
        ff.addRow("Desfoque:", self.x_blur)
        g1 = QHBoxLayout()
        self.x_stab = QCheckBox("Estabilizar")
        self.x_dn = QCheckBox("Reduzir ruído")
        g1.addWidget(self.x_stab)
        g1.addWidget(self.x_dn)
        ff.addRow(g1)
        g2 = QHBoxLayout()
        self.x_vig = QCheckBox("Vinheta")
        self.x_rev = QCheckBox("De trás para frente")
        g2.addWidget(self.x_vig)
        g2.addWidget(self.x_rev)
        ff.addRow(g2)
        lh = QHBoxLayout()
        self.x_lut = QPushButton("LUT (.cube)…")
        self.x_lut_clear = QToolButton(text="✕")
        self.x_lut_clear.setToolTip("Remover LUT")
        lh.addWidget(self.x_lut, 1)
        lh.addWidget(self.x_lut_clear)
        ff.addRow(lh)
        lay.addWidget(self.vfx_box)

        # --- efeitos de áudio ---
        self.afx_box = QGroupBox("Ajustes rápidos de áudio")
        af = QVBoxLayout(self.afx_box)
        self.y_dn = QCheckBox("Reduzir ruído de fundo")
        self.y_voice = QCheckBox("Realçar voz")
        self.y_comp = QCheckBox("Compressor (nivelar)")
        self.y_norm = QCheckBox("Normalizar volume (−16 LUFS)")
        for w in (self.y_dn, self.y_voice, self.y_comp, self.y_norm):
            af.addWidget(w)
        lay.addWidget(self.afx_box)

        # --- título ---
        self.title_box = QGroupBox("Título")
        t = QFormLayout(self.title_box)
        self.t_text = QPlainTextEdit()
        self.t_text.setFixedHeight(64)
        self.t_font = QFontComboBox()
        self.t_font.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.t_font.setMinimumContentsLength(8)
        self.t_size = self._spin(2, 40, " %")
        self.t_size.setDecimals(1)
        self.t_size.setSingleStep(0.5)
        self.t_color = QPushButton()
        self.t_bold = QCheckBox("Negrito")
        self.t_italic = QCheckBox("Itálico")
        bi = QHBoxLayout()
        bi.addWidget(self.t_bold)
        bi.addWidget(self.t_italic)
        self.t_pos = QComboBox()
        for k, name in titlesmod.POSITIONS:
            self.t_pos.addItem(name, k)
        self.t_bg = QComboBox()
        for k, name in titlesmod.BACKGROUNDS:
            self.t_bg.addItem(name, k)
        self.t_dur = self._spin(0.1, 3600, " s")
        self.t_fade = self._spin(0, 5, " s")
        self.t_anim = QComboBox()
        for k, name in titlesmod.ANIMATIONS:
            self.t_anim.addItem(name, k)
        self.t_anim.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.t_anim.setMinimumContentsLength(8)
        t.addRow("Texto:", self.t_text)
        t.addRow("Fonte:", self.t_font)
        t.addRow("Tamanho:", self.t_size)
        t.addRow("Cor:", self.t_color)
        t.addRow("", bi)
        t.addRow("Posição:", self.t_pos)
        t.addRow("Destaque:", self.t_bg)
        t.addRow("Duração:", self.t_dur)
        t.addRow("Fade:", self.t_fade)
        t.addRow("Animação:", self.t_anim)
        lay.addWidget(self.title_box)

        # --- projeto ---
        self.proj_box = QGroupBox("Projeto")
        g = QFormLayout(self.proj_box)
        self.c_res = QComboBox()
        fill_canvas_combo(self.c_res)
        self.l_canvas = QLabel()
        self.b_rot = QToolButton()
        self.b_rot.setText("⟲ Girar")
        self.b_rot.setToolTip("Troca largura e altura (horizontal ↔ vertical)")
        ch = QHBoxLayout()
        ch.setContentsMargins(0, 0, 0, 0)
        ch.addWidget(self.l_canvas, 1)
        ch.addWidget(self.b_rot)
        self.c_fps = QComboBox()
        for v in FPS_LIST:
            self.c_fps.addItem(f"{v:g} q/s", v)
        self.c_pfit = QComboBox()
        for k, name in model.FIT_MODES:
            self.c_pfit.addItem(name, k)
        self.b_bg = QPushButton()
        self.b_bg.setToolTip("Cor das tarjas e do fundo vazio")
        self.c_sr = QComboBox()
        for v in SAMPLE_RATES:
            self.c_sr.addItem(f"{v / 1000:g} kHz", v)
        self.s_master = self._spin(-30, 12, " dB")
        self.s_master.setSingleStep(0.5)
        self.c_loud = QComboBox()
        for v, name in LOUDNESS_TARGETS:
            self.c_loud.addItem(name, v)
        for cb in (self.c_res, self.c_fps, self.c_ttype, self.t_pos, self.t_bg, self.c_pfit, self.c_sr,
                   self.c_loud):
            cb.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            cb.setMinimumContentsLength(8)
        self.p_fin = self._spin(0, 30, " s")
        self.p_fout = self._spin(0, 30, " s")
        self.l_info = QLabel()
        g.addRow("Formato da tela:", self.c_res)
        g.addRow("", ch)
        g.addRow("Quadros/s:", self.c_fps)
        g.addRow("Enquadrar mídias:", self.c_pfit)
        g.addRow("Cor de fundo:", self.b_bg)
        g.addRow("Áudio:", self.c_sr)
        g.addRow("Volume geral:", self.s_master)
        g.addRow("Loudness final:", self.c_loud)
        g.addRow("Fade do início:", self.p_fin)
        g.addRow("Fade do fim:", self.p_fout)
        self.p_duck = QCheckBox("Abaixar as outras trilhas quando houver fala na V1")
        g.addRow(self.p_duck)
        g.addRow("Duração:", self.l_info)
        lay.addWidget(self.proj_box)
        lay.addStretch(1)

        C = lambda attr, conv=lambda v: v: (lambda v: self._set(attr, conv(v)))
        self.s_dur.valueChanged.connect(self._dur)
        self.s_speed.valueChanged.connect(self._speed)
        self.s_vol.valueChanged.connect(self._vol)
        self.c_ttype.activated.connect(lambda i: self._set("transition_type", self.c_ttype.itemData(i)))
        self.s_trans.valueChanged.connect(C("transition"))
        self.s_fin.valueChanged.connect(lambda v: self._set("fade_in", min(v, self.clip.duration)))
        self.s_fout.valueChanged.connect(lambda v: self._set("fade_out", min(v, self.clip.duration)))
        self.k_bri.valueChanged.connect(C("brightness", lambda v: v / 200.0))
        self.k_con.valueChanged.connect(C("contrast", lambda v: v / 100.0))
        self.k_sat.valueChanged.connect(C("saturation", lambda v: v / 100.0))
        self.k_gam.valueChanged.connect(C("gamma", lambda v: v / 100.0))
        self.k_hflip.toggled.connect(C("hflip"))
        self.k_vflip.toggled.connect(C("vflip"))
        b_reset.clicked.connect(self._reset_color)
        self.t_text.textChanged.connect(lambda: self._set("text", self.t_text.toPlainText()))
        self.t_font.currentFontChanged.connect(lambda f: self._set("font", f.family()))
        self.t_size.valueChanged.connect(C("size", lambda v: v / 100.0))
        self.t_color.clicked.connect(self._pick_color)
        self.t_bold.toggled.connect(C("bold"))
        self.t_italic.toggled.connect(C("italic"))
        self.t_pos.activated.connect(lambda i: self._set("position", self.t_pos.itemData(i)))
        self.t_bg.activated.connect(lambda i: self._set("background", self.t_bg.itemData(i)))
        self.t_dur.valueChanged.connect(C("duration"))
        self.t_fade.valueChanged.connect(C("fade"))
        self.m_x.valueChanged.connect(lambda v: self._motion("x", v))
        self.m_y.valueChanged.connect(lambda v: self._motion("y", v))
        self.m_s.valueChanged.connect(lambda v: self._motion("scale", v))
        self.kf_add.clicked.connect(self._kf_add)
        self.kf_del.clicked.connect(self._kf_del)
        self.kf_prev.clicked.connect(lambda: self._kf_jump(-1))
        self.kf_next.clicked.connect(lambda: self._kf_jump(1))
        self.kf_clear.clicked.connect(self._kf_clear)
        self.kf_ease.activated.connect(lambda i: self._set("ease", self.kf_ease.itemData(i)))
        self.vk_add.clicked.connect(self._vk_add)
        self.vk_clear.clicked.connect(lambda: self._set("vol_keys", []))
        self.w_sh.changed.connect(lambda v: self._set("wheel_shadows", v))
        self.w_mi.changed.connect(lambda v: self._set("wheel_mids", v))
        self.w_hi.changed.connect(lambda v: self._set("wheel_highs", v))
        self.q_shape.activated.connect(self._mask_shape)
        self.q_draw.clicked.connect(lambda: self.win.draw_mask())
        self.q_inv.toggled.connect(lambda on: self._set("mask_invert", bool(on)))
        self.cv_ch.currentIndexChanged.connect(lambda i: self.cv.set_channel(self.cv_ch.itemData(i)))
        self.cv_reset.clicked.connect(self.cv.reset_channel)
        self.cv.changed.connect(lambda v: self._set("curves", v))
        self.tk_run.clicked.connect(lambda: self.win.track_clip())
        self.tk_fx.activated.connect(lambda i: self._set("track_fx", self.tk_fx.itemData(i)))
        self.tk_amt.valueChanged.connect(C("track_amount", lambda v: v / 100.0))
        self.tk_grow.valueChanged.connect(self._track_grow)
        self.tk_clear.clicked.connect(lambda: self._set("track", []))
        self.tk_follow.clicked.connect(lambda: self.win.follow_track())
        self.mc_angle.activated.connect(lambda i: self.win.set_clip_angle(self.mc_angle.itemData(i)))
        self.mc_audio.activated.connect(lambda i: self.win.set_audio_angle(self.mc_audio.itemData(i)))
        self.q_w.valueChanged.connect(C("mask_w", lambda v: v / 100.0))
        self.q_h.valueChanged.connect(C("mask_h", lambda v: v / 100.0))
        self.q_f.valueChanged.connect(C("mask_feather", lambda v: v / 100.0))
        self.m_op.valueChanged.connect(C("opacity", lambda v: v / 100.0))
        self.k_on.toggled.connect(lambda on: self._set("chroma", (self._chroma_color if on else "")))
        self.k_color.clicked.connect(self._pick_key)
        self.k_simi.valueChanged.connect(C("chroma_sim", lambda v: v / 100.0))
        self.k_blend.valueChanged.connect(C("chroma_blend", lambda v: v / 100.0))
        self.x_temp.valueChanged.connect(C("temperature", lambda v: v / 100.0))
        self.x_hue.valueChanged.connect(C("hue", float))
        self.x_sharp.valueChanged.connect(C("sharpen", lambda v: v / 100.0))
        self.x_blur.valueChanged.connect(C("blur", lambda v: v / 10.0))
        self.x_stab.toggled.connect(C("stabilize"))
        self.x_dn.toggled.connect(C("denoise"))
        self.x_vig.toggled.connect(C("vignette"))
        self.x_rev.toggled.connect(C("reverse"))
        self.x_lut.clicked.connect(self._pick_lut)
        self.x_lut_clear.clicked.connect(lambda: self._set("lut", ""))
        self.y_dn.toggled.connect(C("a_denoise"))
        self.y_voice.toggled.connect(C("a_voice"))
        self.y_comp.toggled.connect(C("a_compress"))
        self.y_norm.toggled.connect(C("a_normalize"))
        self.p_duck.toggled.connect(lambda v: self._set_proj("ducking", v))
        self._chroma_color = "#00ff00"
        self.tr_type.activated.connect(self._tr_type)
        self.tr_dur.valueChanged.connect(self._tr_dur)
        self.tr_del.clicked.connect(self._tr_remove)
        self.tr_all.clicked.connect(self._tr_all)
        self.c_res.activated.connect(self._res)
        self.c_fps.activated.connect(self._fps)
        self.b_rot.clicked.connect(self._rotate_canvas)
        self.c_pfit.activated.connect(lambda i: self._set_proj("fit_mode", self.c_pfit.itemData(i)))
        self.b_bg.clicked.connect(self._pick_bg)
        self.c_sr.activated.connect(lambda i: self._set_proj("sample_rate", self.c_sr.itemData(i)))
        self.s_master.valueChanged.connect(lambda v: self._set_proj("master_gain", v))
        self.c_loud.activated.connect(lambda i: self._set_proj("loudness", self.c_loud.itemData(i)))
        self.c_fit.activated.connect(lambda i: self._set("fit", self.c_fit.itemData(i)))
        self.c_slow.activated.connect(lambda i: self._set("slowmo", self.c_slow.itemData(i)))
        self.c_chan.activated.connect(lambda i: self._set("channels", self.c_chan.itemData(i)))
        self.c_astream.activated.connect(lambda i: self._set("audio_stream", self.c_astream.itemData(i)))
        self.b_analyze.clicked.connect(lambda: self.win.analyze_loudness(self.clip))
        self.t_anim.activated.connect(lambda i: self._set("animation", self.t_anim.itemData(i)))
        self.p_fin.valueChanged.connect(lambda v: self._set_proj("fade_in", v))
        self.p_fout.valueChanged.connect(lambda v: self._set_proj("fade_out", v))
        self.refresh()

    def _spin(self, lo, hi, suf):
        s = QDoubleSpinBox()
        s.setRange(lo, hi)
        s.setDecimals(2)
        s.setSingleStep(0.1)
        s.setSuffix(suf)
        s.setKeyboardTracking(False)
        return s

    def _slider(self, lo, hi):
        s = QSlider(Qt.Horizontal)
        s.setRange(lo, hi)
        s.setMinimumWidth(60)
        return s

    @property
    def project(self):
        return self.win.project

    def set_clip(self, cid):
        self.trans_clip = None
        if cid and str(cid).startswith("tr:"):
            self.trans_clip = self.project.clip_by_id(cid[3:])
            self.clip = None
        else:
            self.clip = self.project.clip_by_id(cid) if cid else None
        self._last_key = None
        self._fx_sig = None
        self.refresh()

    def forget_edit(self):
        self._last_key = None

    def refresh(self):
        self._loading = True
        p = self.project
        c = self.clip = self.project.clip_by_id(self.clip.id) if self.clip else None
        is_title = isinstance(c, model.Title)
        self.clip_box.setVisible(c is not None and not is_title)
        self.title_box.setVisible(is_title)
        self.color_box.setVisible(False)
        for b in (self.motion_box, self.key_box, self.vfx_box, self.afx_box, self.mask_box, self.fx_box,
                  self.trans_box, self.track_box, self.mc_box):
            b.setVisible(False)
        tc = self.trans_clip = (self.project.clip_by_id(self.trans_clip.id)
                                if self.trans_clip is not None else None)
        if tc is not None and (tc not in p.storyline or tc.transition <= 0):
            tc = self.trans_clip = None
        self.title.setText("<b>Transição selecionada</b>" if tc is not None else
                           "<b>Título selecionado</b>" if is_title else
                           "<b>Clipe selecionado</b>" if c else "<b>Projeto</b>")
        if tc is not None:
            self.trans_box.setVisible(True)
            self.proj_box.setVisible(False)
            idx = p.storyline.index(tc)
            self.tr_type.setCurrentIndex(max(0, self.tr_type.findData(tc.transition_type)))
            self.tr_dur.setMaximum(max(0.05, p.max_transition(idx)))
            self.tr_dur.setValue(tc.transition)
            a = p.media[p.storyline[idx - 1].media_id].name
            b = p.media[tc.media_id].name
            self.tr_info.setText(f"Entre “{a}” e “{b}”. Arraste as bordas da transição na linha do tempo "
                                 f"para mudar a duração; botão direito para outros tipos.")
            self._loading = False
            return
        self.proj_box.setVisible(True)
        if c is not None and not is_title:
            self.fx_box.setVisible(True)
            self._rebuild_fx(c)
        if is_title:
            if self.t_text.toPlainText() != c.text:
                self.t_text.setPlainText(c.text)
            self.t_font.setCurrentFont(QFont(c.font))
            self.t_size.setValue(c.size * 100)
            self.t_color.setText(c.color)
            self.t_color.setStyleSheet(f"background:{c.color}; color:{'#000' if QColor(c.color).lightness() > 128 else '#fff'};")
            self.t_bold.setChecked(c.bold)
            self.t_italic.setChecked(c.italic)
            self.t_pos.setCurrentIndex(max(0, self.t_pos.findData(c.position)))
            self.t_bg.setCurrentIndex(max(0, self.t_bg.findData(c.background)))
            self.t_dur.setValue(c.duration)
            self.t_fade.setValue(c.fade)
            self.t_anim.setCurrentIndex(max(0, self.t_anim.findData(getattr(c, "animation", "none"))))
        elif c:
            m = p.media[c.media_id]
            in_story = c in p.storyline
            is_img = m.kind == "image"
            self.l_file.setText(m.name)
            self.l_src.setText("imagem" if is_img else
                               f"{fmt_tc(c.src_in, p.fps)} → {fmt_tc(c.src_out, p.fps)}")
            lim = p.source_limit(c)
            self.s_dur.setMaximum(((lim - c.src_in) / c.speed) if lim else 36000)
            self.s_dur.setValue(c.duration)
            self.r_speed.setVisible(not is_img)
            self.s_speed.setVisible(not is_img)
            self.s_speed.setValue(c.speed)
            self.s_vol.setValue(int(round(c.volume * 100)))
            self.l_vol.setText(f"{int(round(c.volume * 100))}%")
            self.s_vol.setEnabled(m.has_audio)
            idx = p.storyline.index(c) if in_story else -1
            show_t = in_story and idx > 0
            for w in (self.r_trans, self.s_trans, self.r_ttype, self.c_ttype):
                w.setVisible(show_t)
            if show_t:
                self.s_trans.setMaximum(max(0.0, p.max_transition(idx)))
                self.s_trans.setValue(c.transition)
                self.c_ttype.setCurrentIndex(max(0, self.c_ttype.findData(c.transition_type)))
            for w in (self.r_fin, self.s_fin, self.r_fout, self.s_fout):
                w.setVisible(not in_story)
            self.s_fin.setValue(c.fade_in)
            self.s_fout.setValue(c.fade_out)
            self.k_bri.setValue(int(round(c.brightness * 200)))
            self.k_con.setValue(int(round(c.contrast * 100)))
            self.k_sat.setValue(int(round(c.saturation * 100)))
            self.k_gam.setValue(int(round(c.gamma * 100)))
            self.k_hflip.setChecked(c.hflip)
            self.k_vflip.setChecked(c.vflip)
            in_v2 = c in p.overlay
            visual = (in_story or in_v2) and m.has_video
            self.color_box.setVisible(visual)
            self.motion_box.setVisible(visual)
            self.vfx_box.setVisible(visual)
            self.key_box.setVisible(in_v2)
            self.mask_box.setVisible(in_v2)
            self.q_shape.setCurrentIndex(max(0, self.q_shape.findData(c.mask)))
            self.q_w.setValue(int(round(c.mask_w * 100)))
            self.q_h.setValue(int(round(c.mask_h * 100)))
            self.q_f.setValue(int(round(c.mask_feather * 100)))
            hand = c.mask == "path"
            for w in (self.q_w, self.q_h, self.r_qw, self.r_qh):
                if w is not None:
                    w.setVisible(not hand)
            self.q_draw.setVisible(hand)
            self.q_inv.setVisible(bool(c.mask))
            self.q_inv.setChecked(bool(c.mask_invert))
            self.cv.set_curves(c.curves)
            self.cv.set_channel(self.cv_ch.currentData() or "master")
            # rastreamento: na V1 rastreia; na sobreposição, segue
            vid = m.kind == "video"
            self.track_box.setVisible((in_story and vid) or in_v2)
            for w in (self.tk_run, self.tk_fx, self.tk_amt, self.tk_grow, self.tk_clear,
                      self.r_tkfx, self.r_tkamt, self.r_tkgrow):
                if w is not None:
                    w.setVisible(in_story and vid)
            self.tk_follow.setVisible(in_v2)
            has = bool(c.track)
            for w in (self.tk_fx, self.tk_amt, self.tk_grow, self.tk_clear):
                w.setEnabled(has)
            self.tk_fx.setCurrentIndex(max(0, self.tk_fx.findData(c.track_fx)))
            self.tk_amt.setValue(int(round(c.track_amount * 100)))
            g0 = self._tk_base.setdefault(c.id, (c.track_w, c.track_h))
            self.tk_grow.setValue(int(round(100 * c.track_w / max(1e-6, g0[0]))))
            if in_story:
                self.tk_info.setText(
                    (f"Objeto rastreado: {len(c.track)} pontos, de {c.track[0]['t']:.1f} s a {c.track[-1]['t']:.1f} s "
                     "da fonte.") if has else
                    "Marque um objeto (rosto, placa, bola…) e o Directeur o acompanha do início ao fim do clipe.")
            else:
                self.tk_info.setText("Faz este clipe acompanhar um objeto rastreado no clipe da V1 abaixo dele.")
            # multicâmera
            angs = model.mc_angles(p, c)
            self.mc_box.setVisible(bool(angs))
            if angs:
                self.mc_angle.clear()
                self.mc_audio.clear()
                self.mc_audio.addItem("Do ângulo ativo", -1)
                for k, a in enumerate(angs):
                    mm = p.media.get(a["media_id"])
                    nm = mm.name if mm else "?"
                    self.mc_angle.addItem(f"{k + 1}: {nm}", k)
                    self.mc_audio.addItem(f"Sempre do ângulo {k + 1} ({nm})", k)
                self.mc_angle.setCurrentIndex(max(0, self.mc_angle.findData(c.mc_angle)))
                g = p.multicam.get(c.mc_group, {})
                self.mc_audio.setCurrentIndex(max(0, self.mc_audio.findData(g.get("audio_angle", -1))))
            self.w_sh.set_rgb(c.wheel_shadows)
            self.w_mi.set_rgb(c.wheel_mids)
            self.w_hi.set_rgb(c.wheel_highs)
            self.afx_box.setVisible(m.has_audio)
            self.r_speed.setVisible(not is_img)
            self.x_rev.setEnabled(not is_img)
            lo = 1.0 if in_story else 0.05
            self.m_s.setMinimum(lo)
            lt = self.win.clip_local_time(c)
            mx, my, ms = c.motion_at_time(lt)
            self.m_x.setValue(mx)
            self.m_y.setValue(my)
            self.m_s.setValue(ms)
            self.kf_ease.setCurrentIndex(max(0, self.kf_ease.findData(c.ease)))
            on = model.key_at(c.keyframes, lt) is not None
            self.kf_add.setStyleSheet("color:#ffd84a;" if on else "")
            self.kf_info.setText(
                (f"{len(c.keyframes)} keyframe(s) de movimento" + (" · agulha sobre um keyframe" if on else ""))
                if c.keyframes else "Sem keyframes: os valores valem para o clipe todo.")
            if c.vol_keys:
                self.s_vol.setValue(int(round(c.volume_at(lt) * 100)))
                self.l_vol.setText(f"{int(round(c.volume_at(lt) * 100))}% ◆")
            self.vk_clear.setEnabled(bool(c.vol_keys))
            self.r_op.setVisible(in_v2)
            self.m_op.setVisible(in_v2)
            self.m_op.setValue(int(round(c.opacity * 100)))
            self.m_note.setText("Na V1, escala ≥ 1 aproxima a imagem; Horizontal/Vertical (−1 a 1) "
                                "escolhem o enquadramento. Com keyframes, os valores mudam ao longo "
                                "do clipe (posicione a agulha e ajuste)."
                                if in_story else
                                "Escala 1 = quadro inteiro. Horizontal/Vertical: −1 = esquerda/topo, "
                                "1 = direita/baixo (em metades do quadro).")
            if c.chroma:
                self._chroma_color = c.chroma
            self.k_on.setChecked(bool(c.chroma))
            self.k_color.setText(self._chroma_color)
            self.k_color.setStyleSheet(f"background:{self._chroma_color}; color:#000;")
            self.k_simi.setValue(int(round(c.chroma_sim * 100)))
            self.k_blend.setValue(int(round(c.chroma_blend * 100)))
            self.x_temp.setValue(int(round(c.temperature * 100)))
            self.x_hue.setValue(int(round(c.hue)))
            self.x_sharp.setValue(int(round(c.sharpen * 100)))
            self.x_blur.setValue(int(round(c.blur * 10)))
            self.x_stab.setChecked(c.stabilize)
            self.x_dn.setChecked(c.denoise)
            self.x_vig.setChecked(c.vignette)
            self.x_rev.setChecked(c.reverse)
            self.x_lut.setText(("LUT: " + os.path.basename(c.lut)) if c.lut else "LUT (.cube)…")
            self.x_lut_clear.setEnabled(bool(c.lut))
            self.y_dn.setChecked(c.a_denoise)
            self.y_voice.setChecked(c.a_voice)
            self.y_comp.setChecked(c.a_compress)
            self.y_norm.setChecked(c.a_normalize)
            self.r_fit.setVisible(in_story and m.has_video)
            self.c_fit.setVisible(in_story and m.has_video)
            self.c_fit.setCurrentIndex(max(0, self.c_fit.findData(c.fit)))
            slow = (not is_img) and m.kind == "video" and c.speed < 0.999
            self.r_slow.setVisible(slow)
            self.c_slow.setVisible(slow)
            self.c_slow.setCurrentIndex(max(0, self.c_slow.findData(c.slowmo)))
            stereo = m.has_audio and (m.channels or 2) >= 2
            self.r_chan.setVisible(stereo)
            self.c_chan.setVisible(stereo)
            self.c_chan.setCurrentIndex(max(0, self.c_chan.findData(c.channels)))
            multi = m.has_audio and m.audio_streams > 1
            self.r_astream.setVisible(multi)
            self.c_astream.setVisible(multi)
            if multi:
                self.c_astream.clear()
                for k in range(m.audio_streams):
                    self.c_astream.addItem(f"Faixa {k + 1}", k)
                self.c_astream.setCurrentIndex(max(0, self.c_astream.findData(c.audio_stream)))
            self.b_analyze.setVisible(m.has_audio)
            self.l_tech.setText(mediamod.describe(m).split("\n", 1)[-1])
        sel = -1
        for i in range(self.c_res.count()):
            if self.c_res.itemData(i) == (p.width, p.height):
                sel = i
        self.c_res.setCurrentIndex(sel if sel >= 0 else self.c_res.count() - 1)
        self.l_canvas.setText(f"{p.width}×{p.height} · {model.aspect_label(p.width, p.height)} · "
                              f"{model.orientation(p.width, p.height)}")
        self.c_pfit.setCurrentIndex(max(0, self.c_pfit.findData(p.fit_mode)))
        self.b_bg.setText(p.bg_color)
        self.b_bg.setStyleSheet(f"background:{p.bg_color}; color:"
                                f"{'#000' if QColor(p.bg_color).lightness() > 128 else '#fff'};")
        self.c_sr.setCurrentIndex(max(0, self.c_sr.findData(int(p.sample_rate))))
        self.s_master.setValue(p.master_gain)
        li = 0
        for i in range(self.c_loud.count()):
            if self.c_loud.itemData(i) == p.loudness:
                li = i
        self.c_loud.setCurrentIndex(li)
        for i in range(self.c_fps.count()):
            if abs(self.c_fps.itemData(i) - float(p.fps)) < 1e-3:
                self.c_fps.setCurrentIndex(i)
        self.p_fin.setValue(p.fade_in)
        self.p_fout.setValue(p.fade_out)
        self.p_duck.setChecked(p.ducking)
        self.l_info.setText(fmt_tc(p.duration(), p.fps))
        self._loading = False

    def _apply(self, key, fn):
        """Aplica uma mudança; edições seguidas do mesmo campo viram um só desfazer."""
        if self._loading:
            return
        if key != self._last_key:
            self.win.history.push()
            self._last_key = key
        fn()
        self.project.clamp_transitions()
        self.changed.emit()

    def _set(self, attr, value):
        c = self.clip
        if c is None or self._loading:
            return
        self._apply((c.id, attr), lambda: setattr(c, attr, value))

    def _mask_shape(self, i):
        k = self.q_shape.itemData(i)
        self._set("mask", k)
        c = self.clip
        if k == "path" and c is not None and len(getattr(c, "mask_points", [])) < 3:
            self.win.draw_mask()
        self.refresh()

    def _track_grow(self, v):
        """Aumenta ou diminui a região do efeito em volta do objeto (não refaz o rastreamento)."""
        c = self.clip
        if c is None or self._loading or not c.track:
            return
        base = self._tk_base.setdefault(c.id, (c.track_w, c.track_h))
        self._apply((c.id, "track_grow"), lambda: (setattr(c, "track_w", base[0] * v / 100.0),
                                                   setattr(c, "track_h", base[1] * v / 100.0)))

    def _set_proj(self, attr, value):
        self._apply(("proj", attr), lambda: setattr(self.project, attr, value))

    def _dur(self, v):
        c = self.clip
        if c is not None and not isinstance(c, model.Title):
            sp = c.speed if self.project.source_limit(c) is not None else 1.0
            self._set("src_out", c.src_in + v * sp)

    def _speed(self, v):
        c = self.clip
        if c is not None and not isinstance(c, model.Title):
            self._set("speed", max(0.25, min(4.0, v)))

    def _vol(self, v):
        self.l_vol.setText(f"{v}%")
        c = self.clip
        if self._clip_ok() and c.vol_keys:
            lt = self.win.clip_local_time(c)
            self._apply((c.id, "vk", round(lt, 3)), lambda: model.set_key(c.vol_keys, lt, dict(v=v / 100.0)))
            return
        self._set("volume", v / 100.0)

    def _reset_color(self):
        c = self.clip
        if c is None or isinstance(c, model.Title):
            return
        def f():
            c.brightness, c.contrast, c.saturation, c.gamma = 0.0, 1.0, 1.0, 1.0
            c.hflip = c.vflip = False
            c.wheel_shadows, c.wheel_mids, c.wheel_highs = [0.0] * 3, [0.0] * 3, [0.0] * 3
        self._apply((c.id, "reset"), f)

    def _clip_ok(self):
        c = self.clip
        return c is not None and not isinstance(c, model.Title) and not self._loading

    def _motion(self, field, v):
        if not self._clip_ok():
            return
        c = self.clip
        if c.keyframes:
            lt = self.win.clip_local_time(c)
            x, y, s = c.motion_at_time(lt)
            vals = dict(x=x, y=y, scale=s)
            vals[field] = v
            self._apply((c.id, "kf", round(lt, 3), field), lambda: model.set_key(c.keyframes, lt, vals))
            self.refresh()
        else:
            self._set(field, v)

    def _kf_add(self):
        if not self._clip_ok():
            return
        c = self.clip
        lt = self.win.clip_local_time(c)
        x, y, s = c.motion_at_time(lt)
        def f():
            if not c.keyframes and lt > 0.05:
                # primeiro keyframe: fixa também o início com os valores atuais
                model.set_key(c.keyframes, 0.0, dict(x=c.x, y=c.y, scale=c.scale))
            model.set_key(c.keyframes, lt, dict(x=x, y=y, scale=s))
        self._apply((c.id, "kfadd", round(lt, 3)), f)
        self.refresh()

    def _kf_del(self):
        if not self._clip_ok():
            return
        c = self.clip
        k = model.key_at(c.keyframes, self.win.clip_local_time(c))
        if k is None:
            return
        def f():
            c.keyframes.remove(k)
            if len(c.keyframes) == 1:      # um só keyframe = valor fixo
                k1 = c.keyframes.pop()
                c.x, c.y, c.scale = k1["x"], k1["y"], k1["scale"]
        self._apply((c.id, "kfdel", id(k)), f)
        self.refresh()

    def _kf_clear(self):
        if not self._clip_ok() or not self.clip.keyframes:
            return
        c = self.clip
        x, y, s = c.motion_at_time(self.win.clip_local_time(c))
        def f():
            c.keyframes = []
            c.x, c.y, c.scale = x, y, s
        self._apply((c.id, "kfclear"), f)
        self.refresh()

    def _kf_jump(self, d):
        c = self.clip
        if c is None or isinstance(c, model.Title):
            return
        lt = self.win.clip_local_time(c)
        ts = sorted({k["t"] for k in c.keyframes + c.vol_keys})
        nxt = (next((t for t in ts if t > lt + 1e-3), None) if d > 0 else
               next((t for t in reversed(ts) if t < lt - 1e-3), None))
        if nxt is not None:
            self.win.goto(self.win.clip_start(c) + nxt)

    def _vk_add(self):
        if not self._clip_ok():
            return
        c = self.clip
        lt = self.win.clip_local_time(c)
        v = c.volume_at(lt)
        def f():
            if not c.vol_keys and lt > 0.05:
                model.set_key(c.vol_keys, 0.0, dict(v=c.volume))
            model.set_key(c.vol_keys, lt, dict(v=v))
        self._apply((c.id, "vkadd", round(lt, 3)), f)
        self.refresh()

    def _pick_key(self):
        col = QColorDialog.getColor(QColor(self._chroma_color), self, "Cor a remover")
        if col.isValid():
            self._chroma_color = col.name()
            if self.clip is not None and self.clip.chroma:
                self._set("chroma", self._chroma_color)
            self.refresh()

    def _pick_lut(self):
        path, _ = QFileDialog.getOpenFileName(self, "Escolher LUT", os.path.expanduser("~"),
                                              "LUT 3D (*.cube *.3dl *.dat);;Todos (*)")
        if path:
            self._set("lut", path)
            self.refresh()

    # ---------- transição ----------
    def _tr_type(self, i):
        tc = self.trans_clip
        tid = self.tr_type.itemData(i)
        if tc is None or not tid or self._loading:
            return
        self._apply((tc.id, "trtype"), lambda: setattr(tc, "transition_type", tid))

    def _tr_dur(self, v):
        tc = self.trans_clip
        if tc is None or self._loading:
            return
        self._apply((tc.id, "trdur"), lambda: setattr(tc, "transition", v))

    def _tr_remove(self):
        tc = self.trans_clip
        if tc is None:
            return
        self._apply((tc.id, "trdel"), lambda: setattr(tc, "transition", 0.0))
        self.win.tl.select(tc.id)

    def _tr_all(self):
        tc = self.trans_clip
        if tc is None:
            return
        ttype, dur = tc.transition_type, tc.transition
        p = self.project

        def f():
            for i, c in enumerate(p.storyline):
                if i:
                    c.transition_type = ttype
                    c.transition = min(dur, p.max_transition(i))
        self._apply(("trall", ttype), f)

    # ---------- pilha de efeitos ----------
    def _rebuild_fx(self, c):
        sig = (c.id, tuple((e.get("uid"), e.get("on", True), e["id"]) for e in c.effects))
        m = self.project.media.get(c.media_id)
        self._fill_fx_menu(c, m)
        if sig == self._fx_sig:
            return
        self._fx_sig = sig
        while self.fx_cards.count():
            it = self.fx_cards.takeAt(0)
            if it.widget():
                it.widget().deleteLater()
        self.fx_empty.setVisible(not c.effects)
        for n, e in enumerate(c.effects):
            spec = fx.get(e["id"])
            card = _QFrame()
            card.setObjectName("fxcard")
            card.setStyleSheet("#fxcard { border: 1px solid palette(mid); border-radius: 10px; }")
            v = QVBoxLayout(card)
            v.setContentsMargins(8, 6, 8, 8)
            v.setSpacing(4)
            hd = QHBoxLayout()
            on = QCheckBox()
            on.setChecked(e.get("on", True))
            on.setToolTip("Ligar/desligar este efeito")
            name = QLabel(f"<b>{spec.name if spec else e['id']}</b>" +
                          ("" if spec else " <i>(plugin não instalado)</i>"))
            name.setWordWrap(True)
            up, dn, rm = QToolButton(text="▲"), QToolButton(text="▼"), QToolButton(text="✕")
            up.setToolTip("Subir (aplica antes)")
            dn.setToolTip("Descer (aplica depois)")
            rm.setToolTip("Remover efeito")
            for b_ in (up, dn, rm):
                b_.setAutoRaise(True)
            up.setEnabled(n > 0)
            dn.setEnabled(n < len(c.effects) - 1)
            hd.addWidget(on)
            hd.addWidget(name, 1)
            hd.addWidget(up)
            hd.addWidget(dn)
            hd.addWidget(rm)
            v.addLayout(hd)
            if spec is not None and spec.params:
                form = ParamForm(spec, e.get("params", {}))
                form.changed.connect(lambda k, val, e=e, c=c: self._apply(
                    (c.id, "fx", e["uid"], k), lambda: e.setdefault("params", {}).__setitem__(k, val)))
                v.addWidget(form)
            on.toggled.connect(lambda st, e=e, c=c: self._apply((c.id, "fxon", e["uid"]),
                                                                 lambda: e.__setitem__("on", bool(st))))
            up.clicked.connect(lambda _=False, n=n, c=c: self._fx_move(c, n, -1))
            dn.clicked.connect(lambda _=False, n=n, c=c: self._fx_move(c, n, 1))
            rm.clicked.connect(lambda _=False, n=n, c=c: self._fx_remove(c, n))
            self.fx_cards.addWidget(card)

    def _fill_fx_menu(self, c, m):
        menu = QMenu(self.fx_add)
        kinds = []
        if m is not None and m.has_video and c not in self.project.audio:
            kinds.append(("video", "Vídeo", fx.CATEGORIES_VIDEO))
        if m is not None and m.has_audio:
            kinds.append(("audio", "Áudio", fx.CATEGORIES_AUDIO))
        for kind, label, cats in kinds:
            sub = menu.addMenu(label) if len(kinds) > 1 else menu
            for cat in cats:
                effs = [e for e in fx.list_effects(kind) if e.category == cat and not getattr(e, "broken", False)]
                if not effs:
                    continue
                cm = sub.addMenu(f"{cat} ({len(effs)})")
                for e in sorted(effs, key=lambda e: e.name.lower()):
                    cm.addAction(e.name, lambda eid=e.id, c=c: self.add_effect(c, eid))
        self.fx_add.setMenu(menu)

    def add_effect(self, c, eid):
        self._apply((c.id, "fxadd", eid, len(c.effects)), lambda: c.effects.append(fx.new_instance(eid)))
        self._fx_sig = None
        self.refresh()

    def _fx_move(self, c, n, d):
        j = n + d
        if 0 <= j < len(c.effects):
            def f():
                c.effects[n], c.effects[j] = c.effects[j], c.effects[n]
            self._apply((c.id, "fxmove", n, j), f)
            self._fx_sig = None
            self.refresh()

    def _fx_remove(self, c, n):
        self._apply((c.id, "fxdel", n), lambda: c.effects.pop(n))
        self._fx_sig = None
        self.refresh()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        w = self.viewport().width()
        for form in self.findChildren(QFormLayout):
            responsive_form(form, w - 24)

    def _pick_color(self):
        c = self.clip
        if not isinstance(c, model.Title):
            return
        col = QColorDialog.getColor(QColor(c.color), self, "Cor do texto")
        if col.isValid():
            self._set("color", col.name())
            self.refresh()

    def _res(self, i):
        d = self.c_res.itemData(i)
        if d == "custom":
            dlg = QDialog(self)
            dlg.setWindowTitle("Tela personalizada")
            fl = QFormLayout(dlg)
            from .qt.QtWidgets import QSpinBox
            sw, sh = QSpinBox(), QSpinBox()
            for sp, v in ((sw, self.project.width), (sh, self.project.height)):
                sp.setRange(16, 8192)
                sp.setSingleStep(2)
                sp.setValue(v)
            fl.addRow("Largura:", sw)
            fl.addRow("Altura:", sh)
            bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
            bb.accepted.connect(dlg.accept)
            bb.rejected.connect(dlg.reject)
            fl.addRow(bb)
            if dlg.exec() != QDialog.Accepted:
                self.refresh()
                return
            d = (max(16, sw.value() // 2 * 2), max(16, sh.value() // 2 * 2))
        if not d:
            return
        w, h = d
        self._apply(("proj", "res"), lambda: (setattr(self.project, "width", w),
                                              setattr(self.project, "height", h)))
        self.refresh()

    def _rotate_canvas(self):
        p = self.project
        w, h = p.width, p.height
        self._apply(("proj", "rot"), lambda: (setattr(p, "width", h), setattr(p, "height", w)))
        self._last_key = None
        self.refresh()

    def _pick_bg(self):
        col = QColorDialog.getColor(QColor(self.project.bg_color), self, "Cor de fundo")
        if col.isValid():
            self._set_proj("bg_color", col.name())
            self.refresh()

    def _fps(self, i):
        self._set_proj("fps", self.c_fps.itemData(i))


from .ui.exportdlg import ExportDialog  # noqa: E402


def run_busy(parent, label, fn, maximum=0):
    """Roda fn(state) numa thread mostrando progresso; state["n"] avança, state["cancel"] cancela.
    Retorna (resultado, erro)."""
    import threading
    import time
    from .qt.QtWidgets import QProgressDialog
    state = {"n": 0, "cancel": False, "result": None, "error": None}

    def work():
        try:
            state["result"] = fn(state)
        except Exception as ex:          # mostrado ao usuário
            state["error"] = ex
    th = threading.Thread(target=work, daemon=True)
    dlg = QProgressDialog(label, "Cancelar", 0, maximum, parent)
    dlg.setWindowModality(Qt.WindowModal)
    dlg.setMinimumDuration(300)
    th.start()
    while th.is_alive():
        QApplication.processEvents()
        if maximum:
            dlg.setValue(min(maximum - 1, state["n"]))
        if dlg.wasCanceled():
            state["cancel"] = True
        time.sleep(0.03)
    dlg.close()
    if state["cancel"]:
        return None, None
    return state["result"], state["error"]


def grab_frame(m, src_t):
    """QPixmap do quadro da mídia no tempo da fonte."""
    from .ui.angles import grab_still
    out = os.path.join(tempfile.gettempdir(), f"directeur-quadro-{os.getpid()}.png")
    if grab_still(m, src_t, out):
        pm = QPixmap(out)
        try:
            os.remove(out)
        except OSError:
            pass
        return pm
    return QPixmap()


class MaskDialog(QDialog):
    """Desenhar a máscara à mão sobre o quadro do clipe."""

    def __init__(self, parent, pixmap, points):
        super().__init__(parent)
        self.setWindowTitle("Desenhar máscara")
        lay = QVBoxLayout(self)
        tip = QLabel("Clique para criar pontos ao redor da área que deve aparecer. Arraste um ponto "
                     "para movê-lo; o botão direito apaga. A forma é fechada e suavizada.")
        tip.setWordWrap(True)
        lay.addWidget(tip)
        self.canvas = FrameCanvas(pixmap, "poly")
        self.canvas.points = [list(pt) for pt in points]
        lay.addWidget(self.canvas, 1)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Cancel).setText("Cancelar")
        clear = bb.addButton("Limpar", QDialogButtonBox.ResetRole)
        clear.clicked.connect(lambda: (self.canvas.points.clear(), self.canvas.update()))
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        scr = QApplication.primaryScreen()
        g = scr.availableGeometry() if scr else None
        self.resize(min(820, int(g.width() * 0.9)) if g else 820, min(560, int(g.height() * 0.9)) if g else 560)


class TrackDialog(QDialog):
    """Marcar o objeto a rastrear."""

    def __init__(self, parent, pixmap, clip):
        super().__init__(parent)
        self.setWindowTitle("Rastrear objeto")
        lay = QVBoxLayout(self)
        tip = QLabel("Arraste um retângulo em volta do objeto (rosto, placa, bola…). O Directeur "
                     "acompanha o objeto do início ao fim do clipe, a partir deste quadro.")
        tip.setWordWrap(True)
        lay.addWidget(tip)
        self.canvas = FrameCanvas(pixmap, "rect")
        if clip.track:
            self.canvas.path_points = [(k["x"], k["y"]) for k in clip.track]
        lay.addWidget(self.canvas, 1)
        h = QHBoxLayout()
        h.addWidget(QLabel("Depois de rastrear:"))
        self.fx = QComboBox()
        for k, name in (("blur", "Desfocar a região"), ("pixelate", "Pixelizar a região"),
                        ("", "Só rastrear (para outro clipe seguir)")):
            self.fx.addItem(name, k)
        self.fx.setCurrentIndex(max(0, self.fx.findData(clip.track_fx or "blur")))
        h.addWidget(self.fx, 1)
        lay.addLayout(h)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Rastrear")
        bb.button(QDialogButtonBox.Cancel).setText("Cancelar")
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        scr = QApplication.primaryScreen()
        g = scr.availableGeometry() if scr else None
        self.resize(min(820, int(g.width() * 0.9)) if g else 820, min(600, int(g.height() * 0.9)) if g else 600)

    def _ok(self):
        if self.canvas.box() is None:
            QMessageBox.information(self, APP_NAME, "Marque o objeto arrastando um retângulo sobre o quadro.")
            return
        self.accept()


class MulticamDialog(QDialog):
    """Criar um clipe multicâmera a partir de vídeos da biblioteca."""

    def __init__(self, parent, items):
        super().__init__(parent)
        from .qt.QtWidgets import QListWidget, QListWidgetItem, QAbstractItemView, QLineEdit
        self.setWindowTitle("Criar clipe multicâmera")
        f = QFormLayout(self)
        f.addRow(QLabel("Ângulos (arraste para mudar a ordem das teclas 1, 2, 3…):"))
        self.lst = QListWidget()
        self.lst.setDragDropMode(QAbstractItemView.InternalMove)
        for m in items:
            it = QListWidgetItem(m.name)
            it.setData(Qt.UserRole, m.id)
            self.lst.addItem(it)
        self.lst.setMaximumHeight(160)
        f.addRow(self.lst)
        self.name = QLineEdit("Multicâmera")
        f.addRow("Nome:", self.name)
        self.sync = QComboBox()
        self.sync.addItem("Pelo som (recomendado)", "audio")
        self.sync.addItem("Pelo início dos arquivos", "start")
        f.addRow("Sincronizar:", self.sync)
        self.audio = QComboBox()
        self.audio.addItem("Do ângulo ativo", -1)
        for k, m in enumerate(items):
            self.audio.addItem(f"Sempre do ângulo {k + 1} ({m.name})", k)
        self.audio.setCurrentIndex(1)
        f.addRow("Som:", self.audio)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Criar")
        bb.button(QDialogButtonBox.Cancel).setText("Cancelar")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)
        responsive_form(f, 360)

    def media_ids(self):
        return [self.lst.item(i).data(Qt.UserRole) for i in range(self.lst.count())]


class VoiceDialog(QDialog):
    """Grava narração do microfone com o FFmpeg (PulseAudio/ALSA no Linux, OSS no FreeBSD)."""

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.setWindowTitle("Gravar narração")
        self.result_path = None
        self.start_time = win.tl.playhead
        self.proc = None
        lay = QVBoxLayout(self)
        self.info = QLabel(f"A narração entra numa trilha de áudio em {fmt_tc(self.start_time, win.project.fps)}.")
        self.info.setWordWrap(True)
        self.src = QComboBox()
        import sys
        if sys.platform.startswith("freebsd"):
            self.src.addItem("OSS (/dev/dsp)", ["-f", "oss", "-i", "/dev/dsp"])
        else:
            self.src.addItem("PulseAudio / PipeWire", ["-f", "pulse", "-i", "default"])
            self.src.addItem("ALSA", ["-f", "alsa", "-i", "default"])
            self.src.addItem("OSS (/dev/dsp)", ["-f", "oss", "-i", "/dev/dsp"])
        self.state = QLabel("Pronto para gravar.")
        self.btn = QPushButton("● Gravar")
        self.btn.clicked.connect(self.toggle)
        self.play_along = QCheckBox("Reproduzir o projeto enquanto grava (use fones)")
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(self.reject)
        lay.addWidget(self.info)
        lay.addWidget(QLabel("Entrada:"))
        lay.addWidget(self.src)
        lay.addWidget(self.play_along)
        lay.addWidget(self.btn)
        lay.addWidget(self.state)
        lay.addWidget(bb)
        self.timer = QTimer(self, interval=250)
        self.timer.timeout.connect(self._tick)

    def _folder(self):
        p = self.win.project.path
        d = os.path.join(os.path.dirname(p), "directeur-narration") if p else \
            os.path.join(mediamod.cache_dir(), "narracao")
        os.makedirs(d, exist_ok=True)
        return d

    def toggle(self):
        if self.proc is None:
            import time
            self.path = os.path.join(self._folder(), time.strftime("narracao-%Y%m%d-%H%M%S.wav"))
            argv = [mediamod.ffmpeg_bin(), "-v", "error", "-y"] + self.src.currentData() + \
                   ["-ac", "1", "-ar", "48000", self.path]
            self.proc = QProcess(self)
            self.proc.finished.connect(self._done)
            self.proc.start(argv[0], argv[1:])
            if not self.proc.waitForStarted(3000):
                self.state.setText("Não foi possível iniciar a gravação.")
                self.proc = None
                return
            from .qt.QtCore import QElapsedTimer
            self.clock = QElapsedTimer()
            self.clock.start()
            self.timer.start()
            self.btn.setText("■ Parar")
            self.src.setEnabled(False)
            if self.play_along.isChecked():
                self.win.viewer.seek(self.start_time)
                self.win.viewer.play()
        else:
            self.proc.write(b"q")
            self.proc.closeWriteChannel()
            if not self.proc.waitForFinished(5000):
                self.proc.terminate()
            self.win.viewer.pause()

    def _tick(self):
        self.state.setText(f"Gravando… {self.clock.elapsed() / 1000:.1f} s")

    def _done(self, code, status):
        self.timer.stop()
        err = bytes(self.proc.readAllStandardError()).decode(errors="replace") if self.proc else ""
        self.proc = None
        self.btn.setText("● Gravar")
        self.src.setEnabled(True)
        if os.path.exists(getattr(self, "path", "")) and os.path.getsize(self.path) > 1000:
            self.result_path = self.path
            self.accept()
        else:
            self.state.setText("A gravação falhou. Tente outra entrada.\n" + err[-300:])

    def reject(self):
        if self.proc is not None:
            self.proc.kill()
        super().reject()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.project = Project()
        self.history = History(self.project)
        self.modified = False
        self.settings = QSettings("Pou", "Directeur")
        self.thumb_paths = {}
        self._thumbs = _Thumbs()
        self._thumbs.done.connect(self._thumb_done)
        self._thumbs.wave.connect(self._wave_done)
        self._thumbs.proxy.connect(self._proxy_done)
        self._thumbs.compat.connect(self._compat_done)
        self._proxy_busy = False
        self.waves_requested = set()
        self._proc = None

        self.library = MediaList()
        self.library.filesDropped.connect(self.import_files)
        self.viewer = Viewer(self.project)
        self.viewer.title_png = titlesmod.title_png
        self.use_proxies = self.settings.value("use_proxies", False, bool)
        self.viewer.proxy_for = self._proxy_for
        self.pcache = PreviewCache(self.project, self)
        self.pcache.enabled = self.settings.value("faithful_preview", True, bool)
        self.pcache.height = int(self.settings.value("preview_height", 360))
        self.viewer.set_cache(self.pcache)
        QApplication.instance().aboutToQuit.connect(self._shutdown)
        self._export_queue = []
        self._export_job = None
        self.timeline = TimelinePanel(self.project, self.history)
        self.tl = self.timeline.view
        self.inspector = Inspector(self)

        # ---- painéis (organizados pelo Shell conforme o modo de tela) ----
        lib = QWidget()
        ll = QVBoxLayout(lib)
        ll.setContentsMargins(4, 4, 4, 4)
        hdr = QHBoxLayout()
        self.lib_search = QLineEdit()
        self.lib_search.setPlaceholderText("Buscar na biblioteca…")
        self.lib_search.setClearButtonEnabled(True)
        self.lib_search.textChanged.connect(self._filter_library)
        b_imp = QPushButton("Importar…")
        b_imp.clicked.connect(self.import_dialog)
        hdr.addWidget(self.lib_search, 1)
        hdr.addWidget(b_imp)
        ll.addLayout(hdr)
        ll.addWidget(self.library, 1)
        self.lib_tip = QLabel("Arraste para a linha do tempo ou dê duplo clique. Botão direito: extrair áudio e mais.")
        self.lib_tip.setWordWrap(True)
        ll.addWidget(self.lib_tip)
        self.library.setContextMenuPolicy(Qt.CustomContextMenu)
        self.library.customContextMenuRequested.connect(self._library_menu)

        vw = QWidget()
        vl = QVBoxLayout(vw)
        vl.setContentsMargins(2, 2, 2, 2)
        vl.setSpacing(2)
        vl.addWidget(self.viewer, 1)
        self.transport = QWidget()
        tr = QHBoxLayout(self.transport)
        tr.setContentsMargins(0, 0, 0, 0)
        self.b_start = QToolButton()
        self.b_back = QToolButton()
        self.b_play = QToolButton()
        self.b_fwd = QToolButton()
        self.b_end = QToolButton()
        self._set_transport_icons()
        self.b_start.setToolTip("Início (Home)")
        self.b_back.setToolTip("Quadro anterior (←)")
        self.b_play.setToolTip("Reproduzir / pausar (Espaço)")
        self.b_fwd.setToolTip("Próximo quadro (→)")
        self.b_end.setToolTip("Fim (End)")
        self.v_tc = TimecodeEdit("00:00:00:00")
        self.v_tc.entered.connect(self._tc_entered)
        self.b_loop = QToolButton()
        self.b_loop.setCheckable(True)
        self.b_loop.setToolTip("Repetir (Ctrl+L): a reprodução volta ao início do projeto ou do intervalo")
        self.b_loop.setChecked(self.settings.value("loop", False, bool))
        self.viewer.loop = self.b_loop.isChecked()
        self.b_loop.toggled.connect(self._set_loop)
        self.b_vol = QToolButton()
        self.b_vol.setCheckable(True)
        self.b_vol.setToolTip("Silenciar a prévia (não afeta a exportação)")
        self.s_vol = QSlider(Qt.Horizontal)
        self.s_vol.setRange(0, 150)
        self.s_vol.setValue(int(self.settings.value("monitor_volume", 100)))
        self.s_vol.setToolTip("Volume da prévia")
        self.s_vol.setMaximumWidth(110)
        self.s_vol.valueChanged.connect(self._monitor)
        self.b_vol.toggled.connect(self._monitor)
        self.b_vfull = QToolButton()
        self.b_vfull.setToolTip("Visualizador em tela cheia (Ctrl+Shift+F)")
        self.b_vfull.clicked.connect(self.toggle_viewer_full)
        self.l_rate = QLabel("")
        self.l_rate.setStyleSheet("color:#e0a040; font-weight:bold;")
        tr.addWidget(self.b_loop)
        tr.addStretch(1)
        for b_ in (self.b_start, self.b_back, self.b_play, self.b_fwd, self.b_end):
            b_.setAutoRaise(True)
            tr.addWidget(b_)
        tr.addSpacing(8)
        tr.addWidget(self.v_tc)
        tr.addWidget(self.l_rate)
        tr.addStretch(1)
        for b_ in (self.b_loop, self.b_vol, self.b_vfull):
            b_.setAutoRaise(True)
        tr.addWidget(self.b_vol)
        tr.addWidget(self.s_vol)
        tr.addWidget(self.b_vfull)
        self._monitor()
        vl.addWidget(self.transport)
        if not HAVE_MM:
            warn = QLabel("Módulo de multimídia do Qt ausente: pré-visualização só por quadros, sem som.")
            warn.setWordWrap(True)
            warn.setStyleSheet("color:#e0a040;")
            vl.addWidget(warn)

        self.fx_video = Browser("video")
        self.fx_audio = Browser("audio")
        self.fx_trans = Browser("transition")
        for br in (self.fx_video, self.fx_audio, self.fx_trans):
            br.activated.connect(self._browser_activated)
        self.titles_panel = self._build_titles_panel()
        self._build_scopes()
        from .ui.mixer import Mixer
        from .ui.angles import AnglesPanel
        self.mixer = Mixer(self)
        self.angles_panel = AnglesPanel(self)
        self.angles_panel.angleClicked.connect(self.cut_to_angle)
        self.shell = Shell({"library": lib, "viewer": vw, "timeline": self.timeline,
                            "effects": self.fx_video, "transitions": self.fx_trans, "audiofx": self.fx_audio,
                            "titles": self.titles_panel, "inspector": self.inspector,
                            "scopes": self.scopes_panel, "mixer": self.mixer, "angles": self.angles_panel})
        self.shell.modeChanged.connect(self._mode_changed)
        self.shell.menuRequested.connect(self._micro_menu)
        self.setCentralWidget(self.shell)
        self.setMinimumSize(256, 144)
        T.changed.connect(self._apply_tokens)
        self.resize(1440, 900)

        # sinais
        self.b_play.clicked.connect(self.viewer.toggle)
        self.b_start.clicked.connect(lambda: self.goto(0))
        self.b_end.clicked.connect(lambda: self.goto(self.project.duration()))
        self.b_back.clicked.connect(lambda: self.step(-1))
        self.b_fwd.clicked.connect(lambda: self.step(1))
        self.viewer.timeChanged.connect(self._viewer_time)
        self.viewer.playingChanged.connect(self._playing)
        self.tl.playheadMoved.connect(self._tl_seek)
        self.tl.cache = self.pcache
        self.pcache.changed.connect(self._cache_changed)
        self.tl.selectionChanged.connect(self.inspector.set_clip)
        self.tl.edited.connect(self.on_edited)
        self.tl.message.connect(lambda s: self.statusBar().showMessage(s, 5000))
        self.inspector.changed.connect(self.on_edited)
        self.library.activated2.connect(self.tl.append_media)
        self.timeline.blade_btn.clicked.connect(self.blade)
        self.timeline.trans_btn.clicked.connect(self.add_transition)
        self.tl.contextRequested.connect(self._context_menu)
        self.tl.effectDropped.connect(self._effect_dropped)
        self.tl.transitionDropped.connect(self._transition_dropped)
        self._plugins_loaded = False
        QTimer.singleShot(400, self._load_plugins)

        self._build_menus()
        self.update_title()
        self.statusBar().showMessage(
            "Pronto." if mediamod.tools_available() else
            "ATENÇÃO: FFmpeg não encontrado — instale o pacote 'ffmpeg'.")
        self.exp_bar = QProgressBar()
        self.exp_bar.setMaximumWidth(220)
        self.exp_bar.setRange(0, 1000)
        self.exp_bar.setFormat("Exportando %p%")
        self.exp_cancel = QToolButton(text="Cancelar")
        self.exp_bar.hide()
        self.exp_cancel.hide()
        self.exp_cancel.clicked.connect(self._cancel_export)
        self.prev_label = QLabel()
        self.prev_label.setStyleSheet("color:#aaa;")
        self.statusBar().addPermanentWidget(self.prev_label)
        self.statusBar().addPermanentWidget(self.exp_bar)
        self.statusBar().addPermanentWidget(self.exp_cancel)
        self.autosave_path = os.path.join(mediamod.cache_dir(), "autosave.directeur")
        self.autosave_timer = QTimer(self, interval=60000)
        self.autosave_timer.timeout.connect(self.autosave)
        self.autosave_timer.start()

    # ---------- menus ----------
    def _act(self, menu, text, slot, shortcut=None, ctx=Qt.WindowShortcut):
        a = QAction(text, self)
        if shortcut:
            a.setShortcut(QKeySequence(shortcut))
            a.setShortcutContext(ctx)
        a.triggered.connect(slot)
        menu.addAction(a)
        return a

    def _build_menus(self):
        mb = self.menuBar()
        f = mb.addMenu("&Arquivo")
        self._act(f, "&Novo projeto", self.new_project, QKeySequence.New)
        self._act(f, "&Abrir projeto…", self.open_dialog, QKeySequence.Open)
        self.recent_menu = f.addMenu("Abertos recentemente")
        self._fill_recent()
        self._act(f, "&Salvar", self.save, QKeySequence.Save)
        self._act(f, "Salvar &como…", self.save_as, QKeySequence.SaveAs)
        f.addSeparator()
        self._act(f, "&Importar mídia…", self.import_dialog, "Ctrl+I")
        self._act(f, "Importar &pasta…", self.import_folder, "Ctrl+Shift+I")
        self._act(f, "Importar sequência de imagens…", self.import_sequence)
        self._act(f, "Reconectar mídias ausentes…", self.relink_media)
        self._act(f, "Importar legendas (.srt)…", self.import_srt)
        self._act(f, "Exportar legendas (.srt)…", self.export_srt)
        self._act(f, "&Exportar vídeo ou áudio…", self.export, "Ctrl+E")
        self._act(f, "Exportar &quadro atual (imagem)…", self.export_frame, "Ctrl+Shift+E")
        f.addSeparator()
        self._act(f, "Sai&r", self.close, QKeySequence.Quit)

        e = mb.addMenu("&Editar")
        self._act(e, "&Desfazer", self.undo, QKeySequence.Undo)
        self._act(e, "&Refazer", self.redo, "Ctrl+Shift+Z")
        e.addSeparator()
        self._act(e, "Cortar na agulha", self.blade, "B")
        self._act(e, "Apagar clipe", self.delete, QKeySequence.Delete)
        self._act(e, "Apagar clipe (Backspace)", self.delete, "Backspace").setVisible(False)
        self._act(e, "Duplicar clipe", self.duplicate, "Ctrl+D")
        self._act(e, "Adicionar transição (dissolver)", self.add_transition, "T")
        self._act(e, "Remover transição", self.remove_transition, "Shift+T")
        e.addSeparator()
        self._act(e, "Aparar início até a agulha", lambda: self.trim_to_playhead("in"), "Q")
        self._act(e, "Aparar fim até a agulha", lambda: self.trim_to_playhead("out"), "W")
        self._act(e, "Acrescentar mídia selecionada ao fim", self.append_selected, "E")
        self._act(e, "Separar áudio do clipe", self.detach_audio, "Ctrl+Shift+S")
        self._act(e, "Congelar quadro na agulha", self.freeze_frame, "Shift+F")
        self._act(e, "Mover clipe para a V2 / V1", self.toggle_overlay, "Ctrl+Shift+O")
        self._act(e, "Velocidade: mais rápido (×2)", lambda: self.change_speed(2.0), "]")
        self._act(e, "Velocidade: mais lento (÷2)", lambda: self.change_speed(0.5), "[")
        self._act(e, "Velocidade normal", lambda: self.change_speed(None), "Ctrl+0")
        e.addSeparator()
        self._act(e, "Ligar/desligar ímã", lambda: self.timeline.snap.toggle(), "N")

        md = mb.addMenu("Mí&dia")
        self._act(md, "Gerar proxies (pré-visualização leve)", self.generate_proxies)
        self.proxy_act = self._act(md, "Usar proxies na pré-visualização", self._toggle_proxies)
        self.proxy_act.setCheckable(True)
        self.proxy_act.setChecked(self.use_proxies)
        self._act(md, "Remover mídia não usada da biblioteca", self.remove_unused)
        md.addSeparator()
        self._act(md, "Criar clipe multicâmera…", self.create_multicam, "Ctrl+Alt+M")
        self._act(md, "Painel de ângulos", lambda: self.shell.show_panel("angles"))
        ang = md.addMenu("Cortar para o ângulo")
        for k in range(1, 10):
            self._act(ang, f"Ângulo {k}", lambda _=False, k=k: self.cut_to_angle(k - 1), str(k))
        self._act(md, "Rastrear objeto no clipe…", self.track_clip, "Ctrl+Alt+T")
        self._act(md, "Seguir o objeto rastreado", self.follow_track)
        self._act(md, "Desenhar máscara à mão…", self.draw_mask)
        md.addSeparator()
        self._act(md, "Gravar narração…", self.record_voice, "Ctrl+Shift+R")

        tm = mb.addMenu("&Título")
        self._act(tm, "Adicionar título na agulha", self.add_title, "Ctrl+T")
        self._act(tm, "Adicionar legenda no terço inferior", lambda: self.add_title("lower"), "Ctrl+Shift+T")
        mk = mb.addMenu("&Marcar")
        self._act(mk, "Adicionar/remover marcador", self.toggle_marker, "M")
        self._act(mk, "Marcador anterior", lambda: self.jump_marker(-1), "Ctrl+Left")
        self._act(mk, "Próximo marcador", lambda: self.jump_marker(1), "Ctrl+Right")
        mk.addSeparator()
        self._act(mk, "Marcar entrada (I)", lambda: self.set_range("in"), "I")
        self._act(mk, "Marcar saída (O)", lambda: self.set_range("out"), "O")
        self._act(mk, "Limpar intervalo", lambda: self.set_range(None), "Alt+X")

        r = mb.addMenu("&Reproduzir")
        self._act(r, "Reproduzir / pausar", self.viewer.toggle, "Space")
        self._act(r, "Para a frente / acelerar (L)", lambda: self.shuttle(1), "L")
        self._act(r, "Parar (K)", self.viewer.pause, "K")
        self._act(r, "Para trás / acelerar (J)", lambda: self.shuttle(-1), "J")
        self._act(r, "Tocar o intervalo I → O", self.play_in_out, "Ctrl+/")
        self._act(r, "Tocar ao redor da agulha", self.play_around, "Shift+/")
        self.loop_act = self._act(r, "Repetir", lambda on: self.b_loop.setChecked(on), "Ctrl+L")
        self.loop_act.setCheckable(True)
        self.loop_act.setChecked(self.b_loop.isChecked())
        fm_ = r.addMenu("Rolagem da linha do tempo ao tocar")
        fg = QActionGroup(self)
        self.tl.follow = str(self.settings.value("follow", "page"))
        for k, label in (("page", "Por página"), ("center", "Contínua (agulha no centro)"), ("off", "Não rolar")):
            a = fm_.addAction(label)
            a.setCheckable(True)
            a.setChecked(self.tl.follow == k)
            fg.addAction(a)
            a.triggered.connect(lambda _=False, k=k: self._set_follow(k))
        r.addSeparator()
        self._act(r, "Quadro anterior", lambda: self.step(-1), "Left")
        self._act(r, "Próximo quadro", lambda: self.step(1), "Right")
        self._act(r, "Voltar 1 segundo", lambda: self.goto(self.tl.playhead - 1), "Shift+Left")
        self._act(r, "Avançar 1 segundo", lambda: self.goto(self.tl.playhead + 1), "Shift+Right")
        self._act(r, "Corte anterior", lambda: self.jump_edit(-1), "Up")
        self._act(r, "Próximo corte", lambda: self.jump_edit(1), "Down")
        self._act(r, "Início", lambda: self.goto(0), "Home")
        self._act(r, "Fim", lambda: self.goto(self.project.duration()), "End")

        v = mb.addMenu("&Visualizar")
        self._act(v, "Aproximar", lambda: self.tl.set_zoom(self.tl.pps * 1.4), "=")
        self._act(v, "Aproximar (+)", lambda: self.tl.set_zoom(self.tl.pps * 1.4), "+").setVisible(False)
        self._act(v, "Afastar", lambda: self.tl.set_zoom(self.tl.pps / 1.4), "-")
        self._act(v, "Mostrar projeto inteiro", self.tl.zoom_to_fit, "Shift+Z")
        self._act(v, "Tela cheia", self.toggle_full, "F11")
        self._act(v, "Visualizador em tela cheia", self.toggle_viewer_full, "Ctrl+Shift+F")
        v.addSeparator()
        self.faith_act = self._act(v, "Prévia fiel (renderizar em segundo plano)", self._toggle_faithful)
        self.faith_act.setCheckable(True)
        self.faith_act.setChecked(self.settings.value("faithful_preview", True, bool))
        qm = v.addMenu("Qualidade da prévia")
        cur = int(self.settings.value("preview_height", 360))
        for name, h in PREVIEW_HEIGHTS.items():
            a = qm.addAction(name)
            a.setCheckable(True)
            a.setChecked(h == cur)
            a.triggered.connect(lambda _=False, h=h, a=a, qm=qm: self._preview_quality(h, qm, a))
        self._act(v, "Limpar cache da prévia", lambda: self.pcache.clear())
        self._act(v, "Escopos de vídeo", self._toggle_scopes, "Ctrl+Shift+W")
        gm = v.addMenu("Guias da imagem")
        from .preview import GUIDES
        on_guides = set(filter(None, str(self.settings.value("guides", "") or "").split(",")))
        for key, label in GUIDES:
            a = gm.addAction(label)
            a.setCheckable(True)
            a.setChecked(key in on_guides)
            self.viewer.set_guide(key, key in on_guides)
            a.toggled.connect(lambda on, k=key: self._guide(k, on))

        j = mb.addMenu("&Janela")
        lm = j.addMenu("Layout")
        self._layout_group = QActionGroup(self)
        for name in PRESETS:
            a = lm.addAction(name)
            a.setCheckable(True)
            a.setChecked(name == self.settings.value("layout/preset", "Edição"))
            self._layout_group.addAction(a)
            a.triggered.connect(lambda _=False, n=name: self.shell.apply_preset(n))
        lm.addSeparator()
        lm.addAction("Restaurar tamanhos padrão", self._reset_layout)
        pm = j.addMenu("Mostrar painel")
        for k in ("library", "effects", "transitions", "audiofx", "titles", "inspector", "mixer", "scopes",
                  "viewer", "timeline"):
            pm.addAction(Shell.TITLES[k], lambda k=k: self.shell.show_panel(k))
        self._act(j, "Maximizar/restaurar painel sob o mouse", self._toggle_focus_panel, "`")
        j.addSeparator()
        sm = j.addMenu("Tamanho da interface")
        self._scale_group = QActionGroup(self)
        for pct in (75, 90, 100, 115, 130, 150, 175, 200):
            a = sm.addAction(f"{pct} %")
            a.setCheckable(True)
            a.setChecked(abs(T.user_scale * 100 - pct) < 1)
            self._scale_group.addAction(a)
            a.triggered.connect(lambda _=False, v=pct: T.set_scale(v / 100))
        dm = j.addMenu("Densidade")
        self._dens_group = QActionGroup(self)
        for key, label in (("comfortable", "Confortável"), ("compact", "Compacta")):
            a = dm.addAction(label)
            a.setCheckable(True)
            a.setChecked(T.density == key)
            self._dens_group.addAction(a)
            a.triggered.connect(lambda _=False, k=key: T.set_density(k))
        tm2 = j.addMenu("Tema")
        self._theme_group = QActionGroup(self)
        from . import theme as _th
        for key, label in (("auto", "Automático (do sistema)"), ("light", "Claro"), ("dark", "Escuro")):
            a = tm2.addAction(label)
            a.setCheckable(True)
            a.setChecked(_th.mode() == key)
            self._theme_group.addAction(a)
            a.triggered.connect(lambda _=False, k=key: self._set_theme(k))

        asm = mb.addMenu("A&ssistentes")
        self._act(asm, "Detectar cenas → marcadores", lambda: self.auto_scenes(cut=False))
        self._act(asm, "Detectar cenas → cortar a V1", lambda: self.auto_scenes(cut=True))
        self._act(asm, "Remover silêncios do clipe selecionado", self.auto_silence)
        self._act(asm, "Legendas automáticas da fala (whisper.cpp)…", self.auto_subtitles)
        asm.addSeparator()
        self.ext_menu = asm.addMenu("Assistentes do sistema")
        self._fill_ext_assistants()
        self._act(asm, "Como conectar um assistente…", self._assistant_help)

        h = mb.addMenu("Aj&uda")
        self._act(h, "Atalhos de teclado", self.show_shortcuts, "F1")
        self._act(h, "Componentes e atualizações…", self.show_components)
        self._act(h, "Sobre o Directeur", self.about)

    def _fill_recent(self):
        self.recent_menu.clear()
        rec = self.settings.value("recent", [], list) or []
        for p in rec[:8]:
            a = self.recent_menu.addAction(p)
            a.triggered.connect(lambda _=False, p=p: self.open_project(p))
        self.recent_menu.setEnabled(bool(rec))

    def _add_recent(self, path):
        rec = [p for p in (self.settings.value("recent", [], list) or []) if p != path]
        self.settings.setValue("recent", [path] + rec[:7])
        self._fill_recent()

    # ---------- estado ----------
    def update_title(self):
        name = os.path.basename(self.project.path) if self.project.path else "Sem título"
        self.setWindowTitle(f"{'• ' if self.modified else ''}{name} — {APP_NAME}")

    def on_edited(self):
        self._refresh_titles_list()
        self.pcache.invalidate()
        self.viewer.update_geometry()
        self.modified = True
        self.update_title()
        self.inspector.refresh()
        self.mixer.rebuild()
        self.angles_panel.refresh()
        self.tl.update()
        self.timeline.sync_scroll()
        if not self.viewer.playing:
            self.viewer.seek(self.tl.playhead)

    def measure_mix(self):
        """Loudness integrada e pico da mixagem final (EBU R128)."""
        if self.project.duration() <= 0:
            return
        import subprocess

        def work():
            r = subprocess.run(render.build_loudness_command(self.project), capture_output=True, text=True)
            return mediamod.parse_ebur128(r.stderr)

        def done(r):
            if isinstance(r, Exception) or r is None:
                QMessageBox.information(self, APP_NAME, "Não foi possível medir a mixagem (sem som?).")
                return
            lufs, peak = r
            tgt = self.project.loudness
            msg = f"Mixagem: {lufs:.1f} LUFS integrados, pico {peak:.1f} dBFS."
            if tgt is not None:
                msg += f"\nNa exportação, o alvo de {tgt:.0f} LUFS será aplicado ({tgt - lufs:+.1f} dB)."
            elif peak > -1.0:
                msg += "\nO pico passa de −1 dBFS: considere baixar a saída ou usar um alvo de loudness."
            self.mixer.info.setText(msg.replace("\n", " "))
            QMessageBox.information(self, APP_NAME, msg)
        self._run_bg("Medindo a mixagem (EBU R128)", work, done)

    def refresh_all(self):
        self.pcache.stop()
        self.pcache.invalidate()
        self.tl.selected = None
        self.inspector.set_clip(None)
        self.rebuild_library()
        self.mixer.rebuild(True)
        self.tl.update()
        self.timeline.sync_scroll()
        self.viewer.seek(min(self.tl.playhead, self.project.duration()))

    # ---------- transporte ----------
    def goto(self, t):
        t = max(0.0, min(t, self.project.duration()))
        self.tl.set_playhead(t)

    def step(self, n):
        self.viewer.pause()
        self.goto(self.tl.playhead + n / float(self.project.fps))

    def jump_edit(self, direction):
        pts = sorted({round(x, 4) for x in self.tl.snap_points()} | {round(self.project.duration(), 4)})
        cur = self.tl.playhead
        if direction > 0:
            nxt = next((p for p in pts if p > cur + 1e-3), None)
        else:
            nxt = next((p for p in reversed(pts) if p < cur - 1e-3), None)
        if nxt is not None:
            self.goto(nxt)

    def _tl_seek(self, t):
        self.viewer.seek(t)
        self._show_tc(t)
        c = self.inspector.clip
        if c is not None and not isinstance(c, model.Title) and (c.keyframes or c.vol_keys):
            self.inspector.refresh()
        if self.scopes_panel.isVisible():
            self._scope_timer.start()

    def _viewer_time(self, t):
        self.tl.set_playhead(t, emit=False)
        self.tl.ensure_visible(t, playing=self.viewer.playing)
        self._show_tc(t)
        if self.viewer.playing:
            self.mixer.update_levels(t)

    def _show_tc(self, t):
        tc = fmt_tc(t, self.project.fps)
        self.v_tc.show_time(tc)
        self.timeline.tc.setText(tc)
        r = self.viewer.rate if self.viewer.playing else 1.0
        self.l_rate.setText("" if abs(r - 1) < 1e-3 else (f"◀◀ {abs(r):g}×" if r < 0 else f"▶▶ {r:g}×"))

    def _tc_entered(self, text):
        from .timeline import parse_tc
        t = parse_tc(text, self.project.fps, self.tl.playhead)
        if t is None:
            self.statusBar().showMessage("Código de tempo não reconhecido: " + text, 4000)
            return
        self.goto(min(t, self.project.duration()))

    def _set_loop(self, on):
        self.viewer.loop = bool(on)
        self.settings.setValue("loop", bool(on))
        if hasattr(self, "loop_act") and self.loop_act.isChecked() != bool(on):
            self.loop_act.setChecked(bool(on))

    def _monitor(self, *_):
        v = self.s_vol.value()
        self.settings.setValue("monitor_volume", v)
        muted = self.b_vol.isChecked() or v == 0
        from .ui.icons import icon
        self.b_vol.setIcon(icon("mute" if muted else "volume"))
        self.viewer.set_monitor(v / 100.0, self.b_vol.isChecked())

    def shuttle(self, direction):
        """J/L: cada toque dobra a velocidade naquele sentido; K para."""
        v = self.viewer
        r = v.rate if v.playing else 0.0
        if direction > 0:
            nr = 1.0 if r <= 0 else min(8.0, r * 2)
        else:
            nr = -1.0 if r >= 0 else max(-8.0, r * 2)
        v.set_rate(nr)
        self._show_tc(v.current_time())

    def play_in_out(self):
        p = self.project
        a = p.range_in if p.range_in is not None else 0.0
        b = p.range_out if p.range_out is not None else p.duration()
        if b - a < 0.05:
            self.statusBar().showMessage("Marque entrada (I) e saída (O) para tocar o intervalo.", 4000)
            return
        self.viewer.play_range(a, b)

    def play_around(self):
        t = self.tl.playhead
        pre = float(self.settings.value("preroll", 2.0))
        self.viewer.play_range(max(0.0, t - pre), t + pre)

    def _set_follow(self, mode):
        self.tl.follow = mode
        self.settings.setValue("follow", mode)

    def toggle_viewer_full(self):
        """Só o visualizador na tela inteira; Esc ou o mesmo atalho voltam."""
        if getattr(self, "_vfull", None):
            self.shell.toggle_maximize()
            self.menuBar().setVisible(True)
            self.statusBar().setVisible(T.mode != "micro")
            if not self._vfull[0]:
                self.showNormal()
            self._vfull = None
            return
        self._vfull = (self.isFullScreen(),)
        self.shell.toggle_maximize(self.viewer.parentWidget())
        self.menuBar().setVisible(False)
        self.statusBar().setVisible(False)
        self.showFullScreen()

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape and getattr(self, "_vfull", None):
            self.toggle_viewer_full()
            return
        super().keyPressEvent(e)

    def _set_transport_icons(self):
        from .ui.icons import icon
        for name, b_ in (("loop", "b_loop"), ("fullscreen", "b_vfull")):
            if hasattr(self, b_):
                getattr(self, b_).setIcon(icon(name))
        if hasattr(self, "b_vol"):
            self.b_vol.setIcon(icon("mute" if (self.b_vol.isChecked() or self.s_vol.value() == 0) else "volume"))
        self.b_start.setIcon(icon("start"))
        self.b_back.setIcon(icon("prev"))
        self.b_play.setIcon(icon("pause" if getattr(self.viewer, "playing", False) else "play"))
        self.b_fwd.setIcon(icon("next"))
        self.b_end.setIcon(icon("end"))

    def _playing(self, on):
        from .ui.icons import icon
        self.b_play.setIcon(icon("pause" if on else "play"))

    def toggle_full(self):
        self.showNormal() if self.isFullScreen() else self.showFullScreen()

    # ---------- biblioteca ----------
    def import_dialog(self):
        last = self.settings.value("last_dir", os.path.expanduser("~"))
        files, _ = QFileDialog.getOpenFileNames(self, "Importar mídia", last, mediamod.MEDIA_FILTER)
        if files:
            self.settings.setValue("last_dir", os.path.dirname(files[0]))
            self.import_files(files)

    def import_files(self, files):
        if not mediamod.tools_available():
            QMessageBox.critical(self, APP_NAME, "O FFmpeg (ffmpeg e ffprobe) não foi encontrado.\n"
                                                 "Instale-o pelo gerenciador de pacotes do sistema.")
            return
        errors, new = [], []
        existing = {m.path for m in self.project.media.values()} | \
                   {m.source for m in self.project.media.values() if m.source}
        # pastas: importa tudo o que for mídia; quadros numerados viram sequência
        flat, seqs = mediamod.expand_paths(files)
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            for first in seqs:
                try:
                    m = mediamod.probe_sequence(first, self.project.fps)
                except ValueError as ex:
                    errors.append(str(ex))
                    continue
                if m.path not in existing:
                    new.append(m)
            for f in flat:
                if os.path.abspath(f) in existing:
                    continue
                try:
                    m = mediamod.probe(f)
                except ValueError as ex:
                    errors.append(str(ex))
                    continue
                new.append(m)
        finally:
            QApplication.restoreOverrideCursor()
        if new:
            self.history.push()
            for m in new:
                self.project.media[m.id] = m
            self.rebuild_library()
            self.on_edited()
            self.statusBar().showMessage(f"{len(new)} arquivo(s) importado(s)" +
                                         (f", {len(seqs)} sequência(s) de imagens" if seqs else "") + ".", 4000)
            self._compat_proxies(new)
            self._suggest_canvas(new)
        if errors:
            QMessageBox.warning(self, APP_NAME, "Alguns arquivos não foram importados:\n\n" + "\n".join(errors))

    def _suggest_canvas(self, new):
        """Projeto vazio + primeiro vídeo em pé: oferece mudar a tela para vertical."""
        if self.project.storyline or self.project.overlay or len(self.project.media) != len(new):
            return
        vids = [m for m in new if m.kind == "video" and m.width and m.height]
        if not vids:
            return
        m = vids[0]
        cur = model.orientation(self.project.width, self.project.height)
        src = model.orientation(m.width, m.height)
        if src == cur:
            return
        best = None
        for _g, name, w, h in model.CANVAS_PRESETS:
            if model.orientation(w, h) == src and abs(w / h - m.width / m.height) < 0.02 \
                    and w <= max(m.width, 1920) * 1.01:
                best = (name, w, h)
                break
        if best is None:
            best = ("Como a mídia", m.width // 2 * 2, m.height // 2 * 2)
        r = QMessageBox.question(
            self, APP_NAME,
            f"O vídeo “{m.name}” é {model.aspect_label(m.width, m.height)} ({src}), mas o projeto está "
            f"em {model.aspect_label(self.project.width, self.project.height)}.\n\n"
            f"Ajustar a tela do projeto para {best[0]} ({best[1]}×{best[2]})?")
        if r == QMessageBox.Yes:
            self.project.width, self.project.height = best[1], best[2]
            if m.fps:
                self.project.fps = m.fps
            self.on_edited()
            self.inspector.refresh()

    def import_sequence(self):
        f, _ = QFileDialog.getOpenFileName(self, "Escolha o primeiro quadro da sequência",
                                           self.settings.value("last_dir", os.path.expanduser("~")),
                                           mediamod.SEQUENCE_FILTER)
        if not f:
            return
        fps, ok = QInputDialog.getDouble(self, "Sequência de imagens", "Quadros por segundo:",
                                         float(self.project.fps), 1.0, 240.0, 3)
        if not ok:
            return
        try:
            m = mediamod.probe_sequence(f, fps)
        except ValueError as ex:
            QMessageBox.warning(self, APP_NAME, str(ex))
            return
        self.history.push()
        self.project.media[m.id] = m
        self.rebuild_library()
        self.on_edited()
        self._compat_proxies([m])
        self.statusBar().showMessage(f"Sequência importada: {m.seq_count} quadros, "
                                     f"{m.duration:.2f} s.", 5000)

    def analyze_loudness(self, c, target=-16.0):
        """Mede o clipe (EBU R128) e ajusta o volume para o alvo, sem passar de 0 dBFS de pico."""
        if c is None or isinstance(c, model.Title):
            return
        m = self.project.media[c.media_id]
        if not m.has_audio:
            return

        def done(r):
            if isinstance(r, Exception) or r is None:
                QMessageBox.information(self, APP_NAME, "Não foi possível medir: o trecho parece silencioso.")
                return
            lufs, peak = r
            gain = target - lufs
            gain = min(gain, -1.0 - peak)          # deixa 1 dB de folga no pico
            vol = max(0.0, min(2.0, 10 ** (gain / 20.0)))
            self.history.push()
            c.volume = round(vol, 3)
            self.on_edited()
            self.inspector.refresh()
            lim = " (limitado pelo máximo de 200%)" if 10 ** (gain / 20.0) > 2.0 else ""
            self.statusBar().showMessage(
                f"Medido: {lufs:.1f} LUFS, pico {peak:.1f} dBFS → volume {vol * 100:.0f}%{lim}.", 8000)
        self._run_bg("Medindo o volume (EBU R128)",
                     lambda: mediamod.measure_loudness(m, c.src_in, c.span,
                                                       min(c.audio_stream, max(0, m.audio_streams - 1))),
                     done)

    # ---------- multicâmera, rastreamento e máscara à mão (vindos da linha 0.5.0 de 07/12) ----------
    def _clip_lt(self, c):
        return self.clip_local_time(c) if hasattr(self, "clip_local_time") else 0.0

    def draw_mask(self):
        c = self.selected_clip()
        if c is None or isinstance(c, model.Title) or c not in self.project.overlay:
            self.statusBar().showMessage("Selecione um clipe numa trilha de sobreposição (V2 em diante).", 4000)
            return
        m = self.project.media[c.media_id]
        pm = grab_frame(m, model.source_time(c, self._clip_lt(c)) if m.kind != "image" else 0)
        dlg = MaskDialog(self, pm, c.mask_points)
        if dlg.exec_() != QDialog.Accepted:
            return
        pts = dlg.canvas.points
        self.history.push()
        c.mask_points = [list(pt) for pt in pts]
        c.mask = "path" if len(pts) >= 3 else ("" if c.mask == "path" else c.mask)
        self.on_edited()

    def track_clip(self):
        c = self.selected_clip()
        if c is None or isinstance(c, model.Title) or c not in self.project.storyline or \
                self.project.media[c.media_id].kind != "video":
            self.statusBar().showMessage("Selecione um clipe de vídeo da trilha V1.", 4000)
            return
        try:
            from . import analysis
            analysis._np()
        except Exception as ex:
            QMessageBox.warning(self, APP_NAME, str(ex))
            return
        m = self.project.media[c.media_id]
        st = model.source_time(c, self._clip_lt(c))
        dlg = TrackDialog(self, grab_frame(m, st), c)
        if dlg.exec_() != QDialog.Accepted:
            return
        box = dlg.canvas.box()
        fxk = dlg.fx.currentData()
        total = int((c.src_out - c.src_in) * analysis.TRACK_FPS) + 2

        def work(state):
            def prog(n):
                state["n"] += 1
            return analysis.track_region(m, c.src_in, c.src_out, box, m.width, m.height,
                                         start_at=st, progress=prog, cancel=lambda: state["cancel"])
        pts, err = run_busy(self, "Rastreando o objeto…", work, total)
        if err is not None:
            QMessageBox.warning(self, APP_NAME, f"O rastreamento falhou:\n{err}")
            return
        if not pts:
            return
        self.history.push()
        c.track = pts
        c.track_w, c.track_h = box[2], box[3]
        c.track_fx = fxk
        self.inspector._tk_base.pop(c.id, None)
        self.on_edited()
        self.statusBar().showMessage(f"Objeto rastreado em {len(pts)} pontos.", 5000)

    def follow_track(self):
        c = self.selected_clip()
        if c is None or isinstance(c, model.Title) or c not in self.project.overlay:
            self.statusBar().showMessage("Selecione o clipe de sobreposição que deve seguir o objeto.", 4000)
            return
        src = None
        mid = c.start + c.duration / 2
        for v, s0 in self.project.storyline_layout():
            if v.track and s0 < c.start + c.duration and s0 + v.duration > c.start:
                if src is None or s0 <= mid < s0 + v.duration:
                    src = v
        if src is None:
            QMessageBox.information(self, APP_NAME, "Nenhum clipe da V1 sob este clipe tem objeto rastreado.\n"
                                                    "Selecione o clipe da V1 e use Mídia → Rastrear objeto.")
            return
        self.history.push()
        n = model.follow_track(self.project, c, src)
        if not n:
            self.history.discard_last()
            return
        self.on_edited()
        self.statusBar().showMessage(f"{n} keyframes criados: o clipe segue o objeto.", 5000)

    def create_multicam(self):
        items = [self.project.media[it.data(Qt.UserRole)] for it in self.library.selectedItems()]
        items = [m for m in items if m.kind == "video"]
        if len(items) < 2:
            QMessageBox.information(self, APP_NAME, "Selecione na biblioteca dois ou mais vídeos gravados ao "
                                                    "mesmo tempo (Ctrl+clique) e tente de novo.")
            return
        dlg = MulticamDialog(self, items)
        if dlg.exec_() != QDialog.Accepted:
            return
        ids = dlg.media_ids()
        mitems = [self.project.media[i] for i in ids]
        shifts = [0.0] * len(ids)
        if dlg.sync.currentData() == "audio":
            from . import analysis

            def work(state):
                return analysis.sync_by_audio(mitems, lambda k, n: state.__setitem__("n", k))
            res, err = run_busy(self, "Sincronizando os ângulos pelo som…", work, len(mitems))
            if err is not None:
                QMessageBox.warning(self, APP_NAME, f"Não foi possível sincronizar pelo som:\n{err}")
                return
            if res is None:
                return
            shifts, confs = res
            weak = [k + 1 for k, cf in enumerate(confs) if cf < 0.15]
            if weak:
                QMessageBox.information(self, APP_NAME, "A sincronização ficou incerta para o(s) ângulo(s) "
                                        + ", ".join(map(str, weak)) + ". Confira na prévia.")
        self.history.push()
        gid = model.make_multicam(self.project, ids, shifts, dlg.name.text().strip() or "Multicâmera",
                                  dlg.audio.currentData())
        c = model.multicam_clip(self.project, gid, 0)
        self.project.storyline.insert(model.storyline_index_at(self.project, self.tl.playhead), c)
        self.tl.select(c.id)
        self.on_edited()
        self.shell.show_panel("angles")
        self.angles_panel.refresh()
        self.statusBar().showMessage("Clipe multicâmera criado. Reproduza e tecle 1, 2, 3… para trocar de ângulo.",
                                     8000)

    def cut_to_angle(self, k):
        t = self.viewer.current_time() if self.viewer.playing else self.tl.playhead
        hit = next(((c, s0) for c, s0 in self.project.storyline_layout()
                    if s0 - 1e-6 <= t < s0 + c.duration and c.mc_group), None)
        if hit is None:
            self.statusBar().showMessage("Não há clipe multicâmera sob a agulha.", 3000)
            return
        if k >= len(model.mc_angles(self.project, hit[0])):
            return
        self.history.push()
        c = model.cut_to_angle(self.project, t, k)
        if c is None:
            self.history.discard_last()
            self.statusBar().showMessage(f"O ângulo {k + 1} não tem imagem neste ponto.", 3000)
            return
        self.on_edited()
        self.statusBar().showMessage(f"Ângulo {k + 1}", 1500)

    def set_clip_angle(self, k):
        c = self.selected_clip()
        if c is None or k is None or not getattr(c, "mc_group", "") or c.mc_angle == k:
            return
        self.history.push()
        if not model.switch_angle(self.project, c, k):
            self.history.discard_last()
            QMessageBox.information(self, APP_NAME, f"O ângulo {k + 1} não cobre todo o trecho deste clipe.\n"
                                    "Use as teclas 1 a 9 com a agulha no ponto da troca.")
            self.inspector.refresh()
            return
        self.on_edited()

    def set_audio_angle(self, k):
        c = self.selected_clip()
        g = self.project.multicam.get(getattr(c, "mc_group", "") or "") if c is not None else None
        if g is None or g.get("audio_angle", -1) == k:
            return
        self.history.push()
        g["audio_angle"] = k
        self.on_edited()

    def import_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Importar pasta",
                                             self.settings.value("last_dir", os.path.expanduser("~")))
        if d:
            self.import_files([d])

    def missing_media(self):
        return [m for m in self.project.media.values() if not mediamod.media_exists(m)]

    def relink_media(self, silent_if_none=False):
        """Reconecta arquivos que mudaram de lugar: procura pelo nome numa pasta escolhida."""
        miss = self.missing_media()
        if not miss:
            if not silent_if_none:
                self.statusBar().showMessage("Nenhuma mídia ausente.", 3000)
            return
        names = "\n".join("• " + m.name for m in miss[:12]) + ("\n…" if len(miss) > 12 else "")
        r = QMessageBox.question(self, APP_NAME,
                                 f"{len(miss)} arquivo(s) do projeto não foram encontrados:\n\n{names}\n\n"
                                 "Escolher uma pasta para procurar por eles?")
        if r != QMessageBox.Yes:
            return
        d = QFileDialog.getExistingDirectory(self, "Procurar mídias ausentes em…",
                                             os.path.dirname(miss[0].path))
        if not d:
            return
        found = mediamod.relink(miss, d)
        if found:
            self.history.push()
            for m, path in found:
                mediamod.relink_apply(m, path)
            self.thumb_paths = {k: v for k, v in self.thumb_paths.items()
                                if k not in {m.id for m, _ in found}}
            self.rebuild_library()
            self.on_edited()
        rest = len(miss) - len(found)
        QMessageBox.information(self, APP_NAME, f"{len(found)} arquivo(s) reconectado(s)." +
                                (f"\n{rest} continuam ausentes." if rest else ""))

    def rebuild_library(self):
        self.library.clear()
        need = []
        for m in self.project.media.values():
            it = QListWidgetItem(m.name)
            it.setData(Qt.UserRole, m.id)
            dur = "imagem" if m.kind == "image" else fmt_tc(m.duration, self.project.fps)
            it.setToolTip(mediamod.describe(m, dur))
            if not mediamod.media_exists(m):
                it.setForeground(QColor("#D94B4B"))
                it.setText("⚠ " + m.name)
            if m.id in self.thumb_paths:
                it.setIcon(QIcon(self.thumb_paths[m.id]))
            elif m.kind == "audio":
                it.setIcon(self.style().standardIcon(QStyle.SP_MediaVolume))
            else:
                it.setIcon(self.style().standardIcon(QStyle.SP_FileIcon))
                need.append(m)
            self.library.addItem(it)
        if need:
            mediamod.thumbnails_async(need, lambda mid, p: self._thumbs.done.emit(mid, p))
        wneed = [m for m in self.project.media.values()
                 if m.has_audio and m.id not in self.waves_requested]
        if wneed:
            self.waves_requested.update(m.id for m in wneed)
            mediamod.waveforms_async(wneed, lambda mid, w: self._thumbs.wave.emit(mid, w))

    def _thumb_done(self, mid, path):
        if mid == "__bg__":
            f = getattr(self, "_bg_done", None)
            self._bg_done = None
            if f:
                f()
            return
        if mid == "__plugins__":
            self._plugins_ready()
            return
        if mid == "__scope__":
            if path:
                pm = QPixmap(path)
                self.scope_img.setPixmap(pm.scaled(self.scope_img.size(), Qt.KeepAspectRatio,
                                                   Qt.SmoothTransformation))
            return
        self.thumb_paths[mid] = path
        self.tl.thumbs[mid] = QPixmap(path)
        for i in range(self.library.count()):
            it = self.library.item(i)
            if it.data(Qt.UserRole) == mid:
                it.setIcon(QIcon(path))
        self.tl.update()

    def _wave_done(self, mid, data):
        self.tl.waves[mid] = data
        self.tl.update()

    def append_selected(self):
        for it in self.library.selectedItems():
            self.tl.append_media(it.data(Qt.UserRole))

    # ---------- edição ----------
    def undo(self):
        if self.history.undo():
            self.after_history()

    def redo(self):
        if self.history.redo():
            self.after_history()

    def after_history(self):
        self.inspector.forget_edit()
        self.mixer.forget_edit()
        self.mixer.rebuild(True)
        known = set(self.thumb_paths)
        if set(self.project.media) - known or len(self.project.media) != self.library.count():
            self.rebuild_library()
        if self.tl.selected and not self.project.clip_by_id(self.tl.selected):
            self.tl.select(None)
        self.on_edited()

    def blade(self):
        self.history.push()
        n = model.blade(self.project, self.tl.playhead)
        if n:
            self.on_edited()
        else:
            self.history.discard_last()
            self.statusBar().showMessage("Nada para cortar sob a agulha.", 3000)

    def selected_clip(self):
        return self.project.clip_by_id(self.tl.selected) if self.tl.selected else None

    def delete(self):
        sel = self.tl.selection()
        if not sel:
            return
        if len(sel) == 1 and str(sel[0]).startswith("tr:"):
            c = self.project.clip_by_id(sel[0][3:])
            if c is not None:
                self.history.push()
                c.transition = 0.0
                self.tl.select(c.id)
                self.on_edited()
            return
        ids = [x for x in sel if not str(x).startswith("tr:")]
        if not ids:
            return
        self.history.push()
        for cid in ids:
            model.delete_clip(self.project, cid)
        self.tl.select(None)
        self.on_edited()

    def duplicate(self):
        c = self.selected_clip()
        if not c:
            return
        self.history.push()
        if isinstance(c, model.Title):
            d = model.Title.from_dict({**c.to_dict(), "id": model.new_id(), "start": c.start + c.duration})
            self.project.titles.append(d)
            self.tl.select(d.id)
            self.on_edited()
            return
        d = model.Clip.from_dict({**c.to_dict(), "id": model.new_id(), "transition": 0.0})
        if c in self.project.storyline:
            self.project.storyline.insert(self.project.storyline.index(c) + 1, d)
        else:
            d.start = c.start + c.duration
            self.project.audio.append(d)
        self.tl.select(d.id)
        self.on_edited()

    def _story_clip_for_transition(self):
        c = self.selected_clip()
        if c in self.project.storyline:
            return c
        # sem seleção: corte mais próximo da agulha
        best, bd = None, 1e9
        for i, (cc, s) in enumerate(self.project.storyline_layout()):
            if i and abs(s - self.tl.playhead) < bd:
                best, bd = cc, abs(s - self.tl.playhead)
        return best

    def add_transition(self):
        c = self._story_clip_for_transition()
        if not c:
            self.statusBar().showMessage("Selecione um clipe da trilha V1 (que não seja o primeiro).", 4000)
            return
        idx = self.project.storyline.index(c)
        if idx == 0:
            self.statusBar().showMessage("O primeiro clipe não tem clipe anterior para a transição.", 4000)
            return
        mx = self.project.max_transition(idx)
        if mx < 0.05:
            self.statusBar().showMessage("Clipes curtos demais para uma transição.", 4000)
            return
        self.history.push()
        c.transition = min(1.0, mx)
        self.tl.select(c.id)
        self.on_edited()

    def remove_transition(self):
        c = self._story_clip_for_transition()
        if c and c.transition:
            self.history.push()
            c.transition = 0.0
            self.on_edited()

    def trim_to_playhead(self, which):
        c = self.selected_clip()
        t = self.tl.playhead
        if not c:
            # clipe da V1 sob a agulha
            for cc, s in self.project.storyline_layout():
                if s <= t < s + cc.duration:
                    c = cc
        if not c:
            return
        if c in self.project.storyline:
            s = dict((x.id, st) for x, st in self.project.storyline_layout())[c.id]
        else:
            s = c.start
        off = t - s
        if not (model.MIN_CLIP <= off <= c.duration - model.MIN_CLIP):
            return
        self.history.push()
        if isinstance(c, model.Title):
            if which == "in":
                c.start, c.duration = t, c.duration - off
            else:
                c.duration = off
            self.on_edited()
            return
        sp = c.speed if self.project.source_limit(c) is not None else 1.0
        if which == "in":
            if self.project.source_limit(c) is None:
                c.src_out -= off
            else:
                c.src_in += off * sp
            if c not in self.project.storyline:
                c.start = t
            else:
                self.tl.set_playhead(s)
        else:
            c.src_out = c.src_in + off * sp
        self.project.clamp_transitions()
        self.on_edited()

    # ---------- títulos, marcadores, intervalo, velocidade ----------
    def add_title(self, position="center"):
        self.history.push()
        t = model.Title(start=self.tl.playhead,
                        text="Legenda" if position == "lower" else "Título",
                        position=position, background="box" if position == "lower" else "shadow",
                        size=0.06 if position == "lower" else 0.09)
        self.project.titles.append(t)
        self.tl.select(t.id)
        self.on_edited()
        self.inspector.t_text.setFocus()
        self.inspector.t_text.selectAll()

    def toggle_marker(self):
        self.history.push()
        added = model.toggle_marker(self.project, self.tl.playhead, tol=3 / self.tl.pps)
        self.statusBar().showMessage("Marcador adicionado." if added else "Marcador removido.", 2000)
        self.on_edited()

    def jump_marker(self, direction):
        cur = self.tl.playhead
        ms = self.project.markers
        nxt = (next((m for m in ms if m > cur + 1e-3), None) if direction > 0 else
               next((m for m in reversed(ms) if m < cur - 1e-3), None))
        if nxt is not None:
            self.goto(nxt)

    def set_range(self, which):
        self.history.push()
        p = self.project
        t = round(self.tl.playhead, 4)
        if which == "in":
            p.range_in = t
            if p.range_out is not None and p.range_out <= t:
                p.range_out = None
        elif which == "out":
            p.range_out = t
            if p.range_in is not None and p.range_in >= t:
                p.range_in = None
        else:
            p.range_in = p.range_out = None
        self.on_edited()

    def change_speed(self, factor):
        c = self.selected_clip()
        if c is None or isinstance(c, model.Title) or self.project.source_limit(c) is None:
            self.statusBar().showMessage("Selecione um clipe de vídeo ou áudio.", 3000)
            return
        new = 1.0 if factor is None else max(0.25, min(4.0, c.speed * factor))
        if abs(new - c.speed) < 1e-6:
            return
        self.history.push()
        c.speed = new
        self.project.clamp_transitions()
        self.on_edited()
        self.statusBar().showMessage(f"Velocidade: {new:g}×", 2000)

    def detach_audio(self):
        c = self.selected_clip()
        if c is None or c not in self.project.storyline:
            self.statusBar().showMessage("Selecione um clipe da trilha V1.", 3000)
            return
        self.history.push()
        a = model.detach_audio(self.project, c.id)
        if a is None:
            self.history.discard_last()
            self.statusBar().showMessage("Esse clipe não tem áudio.", 3000)
            return
        self.tl.select(a.id)
        self.on_edited()

    def export_frame(self):
        if not self.project.storyline:
            return
        base = os.path.splitext(self.project.path or os.path.join(
            self.settings.value("last_dir", os.path.expanduser("~")), "quadro"))[0]
        from . import formats as F
        fmts = F.image_formats()
        filt = ";;".join(f"{label} (*.{ext})" for _i, label, ext, _e, _a in fmts)
        out, chosen = QFileDialog.getSaveFileName(self, "Exportar quadro", f"{base}-quadro.png", filt)
        if not out:
            return
        f = next((x for x in fmts if out.lower().endswith("." + x[2])), None)
        if f is None:
            f = next((x for x in fmts if chosen.startswith(x[1])), fmts[0])
            out += "." + f[2]
        try:
            argv = render.build_frame_command(self.project, self.tl.playhead, out, codec_args=f[4])
        except render.RenderError as ex:
            QMessageBox.warning(self, APP_NAME, str(ex))
            return
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            import subprocess
            r = subprocess.run(argv, capture_output=True, text=True, timeout=300)
        finally:
            QApplication.restoreOverrideCursor()
        if r.returncode == 0:
            self.statusBar().showMessage(f"Quadro salvo: {out}", 6000)
        else:
            QMessageBox.critical(self, APP_NAME, "Falha ao exportar o quadro.\n\n" + r.stderr[-2000:])

    # ---------- v0.3: legendas, congelar, V2, proxies ----------
    def import_srt(self):
        last = self.settings.value("last_dir", os.path.expanduser("~"))
        path, _ = QFileDialog.getOpenFileName(self, "Importar legendas", last, "Legendas SubRip (*.srt)")
        if not path:
            return
        try:
            entries = srtmod.read_file(path)
        except Exception as ex:
            QMessageBox.warning(self, APP_NAME, f"Não foi possível ler as legendas:\n{ex}")
            return
        if not entries:
            QMessageBox.information(self, APP_NAME, "Nenhuma legenda encontrada no arquivo.")
            return
        self.history.push()
        self.project.titles.extend(srtmod.to_titles(entries))
        self.on_edited()
        self.statusBar().showMessage(f"{len(entries)} legendas importadas para a trilha T.", 5000)

    def export_srt(self):
        if not self.project.titles:
            QMessageBox.information(self, APP_NAME, "Não há títulos ou legendas na trilha T.")
            return
        base = os.path.splitext(self.project.path or os.path.join(
            self.settings.value("last_dir", os.path.expanduser("~")), "legendas"))[0]
        path, _ = QFileDialog.getSaveFileName(self, "Exportar legendas", base + ".srt", "*.srt")
        if not path:
            return
        with open(path, "w", encoding="utf-8") as f:
            f.write(srtmod.from_titles(self.project.titles))
        self.statusBar().showMessage(f"Legendas salvas: {path}", 5000)

    def freeze_frame(self, seconds=2.0):
        t = self.tl.playhead
        hit = None
        for c, s in self.project.storyline_layout():
            if s <= t < s + c.duration:
                hit = (c, s)
        if not hit:
            self.statusBar().showMessage("Ponha a agulha sobre um clipe da V1.", 3000)
            return
        c, s = hit
        m = self.project.media[c.media_id]
        if m.kind == "image":
            self.statusBar().showMessage("O clipe já é uma imagem parada.", 3000)
            return
        local = (c.src_out - (t - s) * c.speed) if c.reverse else (c.src_in + (t - s) * c.speed)
        folder = (os.path.join(os.path.dirname(self.project.path), "directeur-quadros")
                  if self.project.path else os.path.join(mediamod.cache_dir(), "quadros"))
        os.makedirs(folder, exist_ok=True)
        out = os.path.join(folder, f"{os.path.splitext(m.name)[0]}-{local:.2f}s.png")
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            ok = mediamod.extract_still(m.path, local, out)
            mi = mediamod.probe(out) if ok else None
        except ValueError:
            mi = None
        finally:
            QApplication.restoreOverrideCursor()
        if mi is None:
            QMessageBox.warning(self, APP_NAME, "Não foi possível extrair o quadro.")
            return
        self.history.push()
        self.project.media[mi.id] = mi
        model.blade(self.project, t, only_storyline=True)
        lay = self.project.storyline_layout()
        idx = next((i for i, (cc, ss) in enumerate(lay) if abs(ss - t) < 1e-3), len(lay))
        fc = model.Clip(mi.id, 0.0, seconds)
        for attr in ("brightness", "contrast", "saturation", "gamma", "hflip", "vflip",
                     "temperature", "hue", "lut", "vignette", "sharpen", "blur"):
            setattr(fc, attr, getattr(c, attr))
        self.project.storyline.insert(idx, fc)
        self.rebuild_library()
        self.tl.select(fc.id)
        self.on_edited()
        self.statusBar().showMessage(f"Quadro congelado ({seconds:g} s) salvo em {out}", 6000)

    def toggle_overlay(self):
        c = self.selected_clip()
        if c is None or isinstance(c, model.Title):
            return
        m = self.project.media[c.media_id]
        if not m.has_video:
            return
        self.history.push()
        if c in self.project.storyline:
            s = dict((x.id, st) for x, st in self.project.storyline_layout())[c.id]
            self.project.storyline.remove(c)
            c.start, c.transition, c.scale = s, 0.0, 0.4
            c.x, c.y = 0.5, -0.5
            self.project.overlay.append(c)
        elif c in self.project.overlay:
            self.project.overlay.remove(c)
            c.scale, c.x, c.y, c.animate, c.opacity, c.chroma = 1.0, 0.0, 0.0, False, 1.0, ""
            self.project.storyline.insert(model.storyline_index_at(self.project, c.start), c)
        else:
            self.history.discard_last()
            return
        self.project.clamp_transitions()
        self.on_edited()

    def _proxy_for(self, m):
        compat = mediamod.needs_compat(m)
        if not (self.use_proxies or compat):
            return None
        p = mediamod.proxy_path(m)
        return p if os.path.exists(p) else None

    def _compat_proxies(self, items):
        """Fontes que o player não toca direto (sequências, HDR, entrelaçado, anamórfico)
        ganham uma cópia normalizada em segundo plano, sem o usuário pedir."""
        need = [m for m in items if mediamod.needs_compat(m)
                and not os.path.exists(mediamod.proxy_path(m))]
        if not need:
            return

        def run():
            for m in need:
                mediamod.make_proxy(m, 720)
            self._thumbs.compat.emit(len(need))
        import threading
        threading.Thread(target=run, daemon=True).start()
        self.statusBar().showMessage(f"Preparando a pré-visualização de {len(need)} arquivo(s) "
                                     "(HDR, entrelaçado, anamórfico ou sequência)…", 5000)

    def _compat_done(self, n):
        self.statusBar().showMessage(f"Pré-visualização normalizada pronta para {n} arquivo(s).", 4000)
        self.viewer.stop_all()
        self.viewer.seek(self.tl.playhead)

    def _guide(self, key, on):
        self.viewer.set_guide(key, on)
        self.settings.setValue("guides", ",".join(sorted(self.viewer.guides.on)))

    def _toggle_proxies(self, on):
        self.use_proxies = bool(on)
        self.settings.setValue("use_proxies", self.use_proxies)
        self.viewer.stop_all()
        self.viewer.seek(self.tl.playhead)
        self.statusBar().showMessage("Proxies ligados." if on else "Proxies desligados.", 3000)

    def generate_proxies(self):
        if self._proxy_busy:
            self.statusBar().showMessage("Já estou gerando proxies…", 3000)
            return
        items = [m for m in self.project.media.values()
                 if m.kind == "video" and not os.path.exists(mediamod.proxy_path(m))]
        if not items:
            self.statusBar().showMessage("Todos os vídeos já têm proxy.", 3000)
            if not self.use_proxies:
                self.proxy_act.setChecked(True)
                self._toggle_proxies(True)
            return
        self._proxy_busy = True
        total = len(items)

        def run():
            for n, m in enumerate(items, 1):
                p = mediamod.make_proxy(m) or ""
                self._thumbs.proxy.emit(m.id, p, n, total)
        import threading
        threading.Thread(target=run, daemon=True).start()
        self.statusBar().showMessage(f"Gerando proxies: 0/{total}…")

    def _proxy_done(self, mid, path, n, total):
        self.statusBar().showMessage(f"Gerando proxies: {n}/{total}…" if n < total else
                                     "Proxies prontos.", 0 if n < total else 5000)
        if n >= total:
            self._proxy_busy = False
            if not self.use_proxies:
                self.proxy_act.setChecked(True)
                self._toggle_proxies(True)

    def remove_unused(self):
        used = {c.media_id for c in self.project.storyline + self.project.audio + self.project.overlay}
        unused = [k for k in self.project.media if k not in used]
        if not unused:
            self.statusBar().showMessage("Toda a mídia da biblioteca está em uso.", 3000)
            return
        self.history.push()
        for k in unused:
            del self.project.media[k]
        self.rebuild_library()
        self.on_edited()
        self.statusBar().showMessage(f"{len(unused)} item(ns) removido(s) da biblioteca.", 4000)

    # ---------- salvamento automático ----------
    def autosave(self):
        if not self.modified:
            return
        try:
            d = self.project.to_dict()
            d["autosave_of"] = self.project.path
            tmp = self.autosave_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(d, f, ensure_ascii=False)
            os.replace(tmp, self.autosave_path)
        except OSError:
            pass

    def clear_autosave(self):
        try:
            os.remove(self.autosave_path)
        except OSError:
            pass

    def offer_recovery(self):
        if not os.path.exists(self.autosave_path):
            return
        r = QMessageBox.question(self, APP_NAME, "O Directeur não foi fechado corretamente da última vez.\n"
                                                 "Recuperar o trabalho salvo automaticamente?",
                                 QMessageBox.Yes | QMessageBox.No)
        if r != QMessageBox.Yes:
            self.clear_autosave()
            return
        try:
            with open(self.autosave_path, encoding="utf-8") as f:
                d = json.load(f)
            self.project.load_dict(d)
            self.project.path = d.get("autosave_of")
        except Exception as ex:
            QMessageBox.warning(self, APP_NAME, f"Não foi possível recuperar:\n{ex}")
            return
        self.history.clear()
        self.modified = True
        self.refresh_all()
        self.tl.zoom_to_fit()
        self.update_title()

    # ---------- arquivos de projeto ----------
    def confirm_discard(self):
        if not self.modified:
            return True
        r = QMessageBox.question(self, APP_NAME, "Salvar as alterações do projeto atual?",
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if r == QMessageBox.Save:
            return self.save()
        return r == QMessageBox.Discard

    def new_project(self):
        if not self.confirm_discard():
            return
        self.viewer.stop_all()
        self.project.__init__()
        self.history.clear()
        self.thumb_paths.clear()
        self.tl.thumbs.clear()
        self.tl.waves.clear()
        self.waves_requested.clear()
        self.modified = False
        self.tl.set_playhead(0)
        self.refresh_all()
        self.update_title()

    def open_dialog(self):
        if not self.confirm_discard():
            return
        last = self.settings.value("last_dir", os.path.expanduser("~"))
        path, _ = QFileDialog.getOpenFileName(self, "Abrir projeto", last, PROJECT_FILTER)
        if path:
            self.open_project(path, confirmed=True)

    def open_project(self, path, confirmed=False):
        if not confirmed and not self.confirm_discard():
            return
        self.viewer.stop_all()
        try:
            self.project.load(path)
        except Exception as ex:
            QMessageBox.critical(self, APP_NAME, f"Não foi possível abrir o projeto:\n{ex}")
            return
        self.history.clear()
        self.thumb_paths.clear()
        self.tl.thumbs.clear()
        self.tl.waves.clear()
        self.waves_requested.clear()
        self.modified = False
        self._add_recent(path)
        self.tl.set_playhead(0)
        self.refresh_all()
        self.tl.zoom_to_fit()
        self.update_title()
        if self.missing_media():
            QTimer.singleShot(0, lambda: self.relink_media(True))
        self._compat_proxies(list(self.project.media.values()))

    def save(self):
        if not self.project.path:
            return self.save_as()
        try:
            self.project.save(self.project.path)
        except OSError as ex:
            QMessageBox.critical(self, APP_NAME, f"Erro ao salvar:\n{ex}")
            return False
        self.modified = False
        self.clear_autosave()
        self.update_title()
        self.statusBar().showMessage("Projeto salvo.", 3000)
        return True

    def save_as(self):
        last = self.project.path or os.path.join(
            self.settings.value("last_dir", os.path.expanduser("~")), "projeto.directeur")
        path, _ = QFileDialog.getSaveFileName(self, "Salvar projeto", last, PROJECT_FILTER)
        if not path:
            return False
        if not path.endswith((".directeur", ".ciseaux", ".tesoura")):
            path += ".directeur"
        self.project.path = path
        ok = self.save()
        if ok:
            self._add_recent(path)
        return ok

    # ---------- exportação ----------
    def export(self):
        if not self.project.storyline:
            QMessageBox.information(self, APP_NAME, "A trilha V1 está vazia: não há o que exportar.")
            return
        self.viewer.pause()
        dlg = ExportDialog(self, self.project, self.tl.playhead)
        if dlg.exec_() != QDialog.Accepted:
            return
        spec = dlg.spec()
        kind, ext = spec["kind"], spec["ext"]
        last = self.settings.value("export_dir", self.settings.value("last_dir", os.path.expanduser("~")))
        name = os.path.splitext(os.path.basename(self.project.path or "video"))[0]
        base = os.path.join(last, name)
        try:
            if kind == "image":
                out, _ = QFileDialog.getSaveFileName(self, "Salvar quadro", f"{base}-quadro.{ext}", f"*.{ext}")
                if not out:
                    return
                out = out if out.lower().endswith("." + ext) else out + "." + ext
                from . import formats as F
                W, H = render._out_size(self.project, spec)
                argv = render.build_frame_command(self.project, self.tl.playhead, out, W, H,
                                                  codec_args=F.iformat(spec["ifmt"])[4])
                self._run_export(argv, 0.1, out)
            elif kind == "sequence":
                d = QFileDialog.getExistingDirectory(self, "Pasta para a sequência de imagens", last)
                if not d:
                    return
                out = os.path.join(d, f"{name}_%05d.{ext}")
                argv, total = render.build_export_command(self.project, out, spec)
                self._run_export(argv, total, out)
            elif kind == "audio" and spec.get("stems"):
                d = QFileDialog.getExistingDirectory(self, "Pasta para os stems (uma faixa por trilha)", last)
                if not d:
                    return
                tracks = self._tracks_with_sound()
                if not tracks:
                    QMessageBox.information(self, APP_NAME, "Nenhuma trilha tem som.")
                    return
                for tn in tracks:
                    sp = dict(spec, solo=tn)
                    label = self.project.track(tn).get("name") or tn
                    safe = "".join(ch if ch.isalnum() or ch in " _-" else "_" for ch in label).strip() or tn
                    out = os.path.join(d, f"{name} - {safe}.{ext}")
                    argv, total = render.build_export_command(self.project, out, sp)
                    self._run_export(argv, total, out)
                self.settings.setValue("export_dir", d)
                return
            else:
                title = {"audio": "Salvar áudio", "contact": "Salvar folha de contato"}.get(kind, "Salvar vídeo")
                suffix = "-contato" if kind == "contact" else ""
                out, _ = QFileDialog.getSaveFileName(self, title, f"{base}{suffix}.{ext}", f"*.{ext}")
                if not out:
                    return
                if not out.lower().endswith("." + ext):
                    out += "." + ext
                argv, total = render.build_export_command(self.project, out, spec)
                self._run_export(argv, total, out)
            self.settings.setValue("export_dir", os.path.dirname(out))
        except render.RenderError as ex:
            QMessageBox.warning(self, APP_NAME, str(ex))

    def _tracks_with_sound(self):
        p = self.project
        out = []
        for n in p.track_names():
            if n == "T":
                continue
            if n == "V1":
                clips = p.storyline
            elif n.startswith("V"):
                clips = [c for c in p.overlay if c.lane == int(n[1:]) - 2]
            else:
                clips = [c for c in p.audio if c.lane == int(n[1:]) - 1]
            if any(p.media[c.media_id].has_audio and c.volume > 0.001 for c in clips):
                out.append(n)
        return out

    def _run_export(self, argv, total, out):
        """Exportação em segundo plano: dá para continuar editando."""
        self._export_queue.append((argv, total, out))
        if self._export_job is None:
            self._start_next_export()
        else:
            self.statusBar().showMessage(f"Exportação na fila ({len(self._export_queue)} aguardando).", 4000)

    def _start_next_export(self):
        if not self._export_queue:
            self.exp_bar.hide()
            self.exp_cancel.hide()
            self.pcache.refresh()
            return
        argv, total, out = self._export_queue.pop(0)
        proc = QProcess(self)
        job = dict(proc=proc, out=out, total=total, log=[], canceled=False)
        self._export_job = job
        self._proc = proc
        self.exp_bar.setValue(0)
        self.exp_bar.setFormat(f"{os.path.basename(out)} %p%")
        self.exp_bar.show()
        self.exp_cancel.show()

        def out_ready():
            data = bytes(proc.readAllStandardOutput()).decode(errors="replace")
            for line in data.splitlines():
                fr = render.parse_progress(line, total)
                if fr is not None:
                    self.exp_bar.setValue(int(fr * 1000))

        def err_ready():
            job["log"].append(bytes(proc.readAllStandardError()).decode(errors="replace"))
            del job["log"][:-40]

        def finished(code, status):
            self._export_job = None
            self._proc = None
            if job["canceled"]:
                try:
                    os.remove(out)
                except OSError:
                    pass
                self.statusBar().showMessage("Exportação cancelada.", 4000)
            elif code == 0:
                self.statusBar().showMessage(f"Exportado: {out}", 10000)
            else:
                QMessageBox.critical(self, APP_NAME, f"A exportação de {os.path.basename(out)} falhou.\n\n"
                                     + "".join(job["log"])[-2500:])
            self._start_next_export()

        proc.readyReadStandardOutput.connect(out_ready)
        proc.readyReadStandardError.connect(err_ready)
        proc.finished.connect(finished)
        # a prévia em segundo plano cede a vez durante a exportação
        self.pcache.stop()
        proc.start(argv[0], argv[1:])

    def _cancel_export(self):
        job = self._export_job
        if job is not None:
            job["canceled"] = True
            job["proc"].kill()
        self._export_queue.clear()

    # ---------- prévia fiel ----------
    def _cache_changed(self):
        self.tl.update()
        if self.pcache.enabled and self.pcache.segments:
            pr = self.pcache.progress()
            self.prev_label.setText("Prévia: pronta" if pr >= 0.999 else f"Prévia: {int(pr * 100)}% renderizada")
        else:
            self.prev_label.setText("")
        if self._export_job is not None:
            self.pcache.stop()

    def _toggle_faithful(self, on):
        self.settings.setValue("faithful_preview", bool(on))
        self.pcache.set_enabled(on)
        self.viewer.seek(self.tl.playhead)

    def _preview_quality(self, h, menu, act):
        for a in menu.actions():
            a.setChecked(a is act)
        self.settings.setValue("preview_height", h)
        self.pcache.set_height(h)

    # ---------- escopos ----------
    def _build_scopes(self):
        w = QWidget()
        self.scopes_panel = w
        lay = QVBoxLayout(w)
        lay.setContentsMargins(4, 4, 4, 4)
        self.scope_kind = QComboBox()
        for k, name in (("waveform", "Forma de onda (luma)"), ("parade", "Parada RGB"),
                        ("vectorscope", "Vetorscópio"), ("histogram", "Histograma")):
            self.scope_kind.addItem(name, k)
        self.scope_img = QLabel(alignment=Qt.AlignCenter)
        self.scope_img.setMinimumSize(80, 50)
        self.scope_img.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.scope_img.setStyleSheet("background:#000; border-radius: 8px;")
        lay.addWidget(self.scope_kind)
        lay.addWidget(self.scope_img, 1)
        self._scope_timer = QTimer(self, singleShot=True, interval=250)
        self._scope_timer.timeout.connect(self._update_scope)
        self.scope_kind.currentIndexChanged.connect(lambda _: self._scope_timer.start())
        self._scope_serial = 0

    def _toggle_scopes(self):
        self.shell.show_panel("scopes")
        self._scope_timer.start()

    def _update_scope(self):
        if not self.project.storyline and not self.project.overlay:
            return
        import threading
        import subprocess
        self._scope_serial += 1
        serial = self._scope_serial
        t = self.tl.playhead
        bounds = model.segment_bounds(self.project)
        seg = next(((a, b) for a, b in bounds if a - 1e-6 <= t < b), bounds[-1] if bounds else None)
        if seg is None:
            return
        a, b = seg
        d = tempfile.gettempdir()
        frame = os.path.join(d, f"directeur-scope-{os.getpid()}.png")
        out = os.path.join(d, f"directeur-scope-{os.getpid()}-{serial % 2}.png")
        try:
            argv = render.build_frame_command(model.subproject(self.project, a, b), t - a, frame, 640, 360)
        except Exception:
            return
        kind = self.scope_kind.currentData()
        vf = {"waveform": "waveform=g=green:f=lowpass:i=0.1,scale=512:256",
              "parade": "waveform=d=parade:c=7:i=0.1:f=lowpass,scale=768:256",
              "vectorscope": "format=yuv444p,vectorscope=m=color3:g=green:i=0.1,scale=320:320",
              "histogram": "format=yuv444p,histogram=display_mode=stack:level_height=120,scale=512:-2"}[kind]
        scope_cmd = [mediamod.ffmpeg_bin(), "-v", "error", "-y", "-i", frame, "-vf", vf,
                     "-frames:v", "1", out]

        def work():
            ok = subprocess.run(argv, capture_output=True, timeout=120).returncode == 0
            ok = ok and subprocess.run(scope_cmd, capture_output=True, timeout=60).returncode == 0
            self._thumbs.done.emit("__scope__", out if ok else "")
        threading.Thread(target=work, daemon=True).start()

    # ---------- narração ----------
    def record_voice(self):
        dlg = VoiceDialog(self)
        if dlg.exec_() == QDialog.Accepted and dlg.result_path:
            try:
                m = mediamod.probe(dlg.result_path)
            except ValueError as ex:
                QMessageBox.warning(self, APP_NAME, str(ex))
                return
            self.history.push()
            self.project.media[m.id] = m
            c = model.make_clip_for_media(m)
            c.start = dlg.start_time
            busy = {a.lane for a in self.project.audio
                    if a.start < c.start + c.duration and a.start + a.duration > c.start}
            c.lane = next((i for i in range(model.AUDIO_LANES) if i not in busy), model.AUDIO_LANES - 1)
            self.project.audio.append(c)
            self.rebuild_library()
            self.tl.select(c.id)
            self.on_edited()

    # ---------- sistema de design / modos ----------
    def _mode_changed(self, mode):
        micro = mode == "micro"
        self.menuBar().setVisible(not micro)
        self.statusBar().setVisible(not micro)
        self._apply_tokens()

    def _apply_tokens(self):
        from . import theme as _th
        c = _th.CURRENT
        self._set_transport_icons()
        ic = T["icon"]
        for b_ in (self.b_start, self.b_back, self.b_fwd, self.b_end):
            b_.setIconSize(QSize(ic, ic))
        self.b_play.setIconSize(QSize(int(ic * 1.4), int(ic * 1.4)))
        fm = QFont("monospace")
        fm.setStyleHint(QFont.Monospace)
        fm.setPixelSize(T.font_px("title"))
        self.v_tc.setFont(fm)
        from .qt.QtGui import QFontMetrics
        self.v_tc.setMinimumWidth(QFontMetrics(fm).horizontalAdvance("00:00:00:00") + 26)
        tiny = T.tiny
        for b_ in (self.b_start, self.b_end):
            b_.setVisible(not tiny)
        for b_ in (self.b_loop, self.b_vol, self.b_vfull):
            b_.setIconSize(QSize(ic, ic))
            b_.setVisible(not tiny)
        self.s_vol.setVisible(T.mode not in ("micro", "compact"))
        self.v_tc.setVisible(not tiny or self.shell.width() > 300)
        f = self.font()
        f.setPixelSize(T.font_px("caption"))
        self.lib_tip.setFont(f)
        self.lib_tip.setStyleSheet(f"color:{c.get('dim')};")
        self.lib_tip.setVisible(T.mode not in ("micro", "compact"))
        icon_w = {"micro": 64, "compact": 96, "standard": 128, "wide": 144, "ultra": 196}[T.mode]
        if tiny:
            self.library.setViewMode(QListView.ListMode)
            self.library.setIconSize(QSize(int(icon_w * 0.6), int(icon_w * 0.6 * 9 / 16)))
            self.library.setGridSize(QSize())
        else:
            self.library.setViewMode(QListView.IconMode)
            self.library.setIconSize(QSize(icon_w, int(icon_w * 9 / 16)))
            self.library.setGridSize(QSize(icon_w + 18, int(icon_w * 9 / 16) + 2 * T.font_px("caption") + 18))
        bf = self.font()
        bf.setPixelSize(T.font_px("body"))
        QApplication.instance().setFont(bf)

    def _micro_menu(self, pos):
        m = QMenu(self)
        for a in self.menuBar().actions():
            if a.menu() is not None:
                m.addMenu(a.menu())
        m.exec_(pos)

    def _set_theme(self, key):
        from . import theme as _th
        self.settings.setValue("theme", key)
        _th.apply_theme(QApplication.instance())
        self._apply_tokens()
        self.tl.update()

    def _reset_layout(self):
        s = self.settings
        for k in s.allKeys():
            if k.startswith("layout/") and k != "layout/preset":
                s.remove(k)
        self.shell.build()

    def _toggle_focus_panel(self):
        from .qt.QtGui import QCursor
        w = QApplication.widgetAt(QCursor.pos())
        while w is not None and w.parentWidget() is not None and not (
                w in self.shell.groups.values() or w in self.shell.panels.values()):
            w = w.parentWidget()
        self.shell.toggle_maximize(w)

    # ---------- plugins ----------
    def _load_plugins(self):
        import threading

        def work():
            fx.mark_unavailable(mediamod.ffmpeg_major(), mediamod.ffmpeg_has_filter)
            plugins.load_all()
            plugins.validate_all()
            self._thumbs.done.emit("__plugins__", "")
        threading.Thread(target=work, daemon=True).start()

    def _plugins_ready(self):
        self._plugins_loaded = True
        for br in (self.fx_video, self.fx_audio):
            br.reload()
        st = plugins.STATUS
        self.statusBar().showMessage(f"Plugins: {st.get('frei0r', 0)} frei0r, {st.get('ladspa', 0)} LADSPA, "
                                     f"{st.get('lv2', 0)} LV2 ({len(st.get('broken', []))} incompatíveis ocultos).", 6000)
        self.inspector._fx_sig = None
        self.inspector.refresh()

    # ---------- biblioteca ----------
    def _filter_library(self, text):
        q = text.strip().lower()
        for i in range(self.library.count()):
            it = self.library.item(i)
            it.setHidden(bool(q) and q not in it.text().lower())

    def _library_menu(self, pos):
        it = self.library.itemAt(pos)
        m = QMenu(self)
        if it is None:
            m.addAction("Importar mídia…", self.import_dialog)
            m.exec_(self.library.mapToGlobal(pos))
            return
        mid = it.data(Qt.UserRole)
        med = self.project.media.get(mid)
        if med is None:
            return
        if med.kind != "audio":
            m.addAction("Acrescentar à trilha principal (V1)", lambda: self.tl.append_media(mid))
            m.addAction("Pôr na sobreposição (V2) na agulha", lambda: self.tl.add_media_at(mid, "V2", self.tl.playhead))
        if med.has_audio:
            m.addAction("Pôr só o áudio na A1, na agulha", lambda: self.tl.add_media_at(mid, "A1", self.tl.playhead))
            ex = m.addMenu("Extrair áudio para arquivo")
            for fmt, label in (("wav", "WAV (sem perda)"), ("flac", "FLAC (sem perda, menor)"),
                               ("mp3", "MP3"), ("m4a", "AAC (.m4a)")):
                ex.addAction(label, lambda f=fmt: self.extract_audio(mid, f))
        m.addSeparator()
        m.addAction("Mostrar na pasta", lambda: self._reveal(med.path))
        m.addAction("Propriedades…", lambda: self._media_props(med))
        m.addSeparator()
        m.addAction("Remover da biblioteca", lambda: self._remove_media(mid))
        m.exec_(self.library.mapToGlobal(pos))

    def extract_audio(self, mid, fmt="wav"):
        med = self.project.media.get(mid)
        if med is None or not med.has_audio:
            return
        base = os.path.splitext(med.path)[0] + f"-audio.{fmt}"
        out, _ = QFileDialog.getSaveFileName(self, "Extrair áudio", base, f"*.{fmt}")
        if not out:
            return
        codec = {"wav": ["-c:a", "pcm_s16le"], "flac": ["-c:a", "flac"], "mp3": ["-c:a", "libmp3lame", "-q:a", "2"],
                 "m4a": ["-c:a", "aac", "-b:a", "192k"]}[fmt]
        argv = [mediamod.ffmpeg_bin(), "-y", "-hide_banner", "-nostdin", "-i", med.path, "-vn", "-map", "0:a:0"] + \
            codec + ["-progress", "pipe:1", "-nostats", out]
        self._run_export(argv, med.duration, out)

    def _reveal(self, path):
        from .qt.QtGui import QDesktopServices
        from .qt.QtCore import QUrl
        QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(path)))

    def _media_props(self, med):
        info = (f"<b>{med.name}</b><br>{med.path}<br><br>Tipo: {med.kind}<br>"
                + (f"Duração: {fmt_tc(med.duration, self.project.fps)}<br>" if med.kind != "image" else "")
                + (f"Resolução: {med.width}×{med.height}<br>" if med.width else "")
                + (f"Quadros/s: {med.fps:g}<br>" if med.fps else "")
                + f"Áudio: {'sim' if med.has_audio else 'não'}")
        QMessageBox.information(self, "Propriedades", info)

    def _remove_media(self, mid):
        used = any(c.media_id == mid for c in self.project.storyline + self.project.audio + self.project.overlay)
        if used and QMessageBox.question(self, APP_NAME, "Esta mídia está na linha do tempo. Remover também os clipes?",
                                         QMessageBox.Yes | QMessageBox.No) != QMessageBox.Yes:
            return
        self.history.push()
        p = self.project
        p.storyline = [c for c in p.storyline if c.media_id != mid]
        p.audio = [c for c in p.audio if c.media_id != mid]
        p.overlay = [c for c in p.overlay if c.media_id != mid]
        p.media.pop(mid, None)
        p.clamp_transitions()
        self.rebuild_library()
        self.on_edited()

    # ---------- efeitos e transições ----------
    def _browser_activated(self, kind, ident):
        if kind == "transition":
            c = self._story_clip_for_transition()
            if c is None:
                self.statusBar().showMessage("Selecione um clipe da V1 (que não seja o primeiro) ou ponha a agulha "
                                             "perto de um corte.", 4000)
                return
            self._transition_dropped(c.id, ident)
            return
        targets = [self.project.clip_by_id(x) for x in self.tl.selection() if not str(x).startswith("tr:")]
        targets = [c for c in targets if c is not None and not isinstance(c, model.Title)]
        if not targets:
            self.statusBar().showMessage("Selecione um clipe para aplicar o efeito (ou arraste o efeito até ele).", 4000)
            return
        for c in targets:
            self._effect_dropped(c.id, ident, refresh=False)
        self.on_edited()

    def _effect_dropped(self, cid, eid, refresh=True):
        c = self.project.clip_by_id(cid)
        spec = fx.get(eid)
        if c is None or spec is None or isinstance(c, model.Title):
            return
        m = self.project.media[c.media_id]
        if spec.kind == "video" and (not m.has_video or c in self.project.audio):
            self.statusBar().showMessage("Efeito de vídeo só se aplica a clipes com imagem.", 4000)
            return
        if spec.kind == "audio" and not m.has_audio:
            self.statusBar().showMessage("Esse clipe não tem som para o efeito de áudio.", 4000)
            return
        self.history.push()
        c.effects.append(fx.new_instance(eid))
        self.tl.select(cid)
        self.inspector._fx_sig = None
        self.statusBar().showMessage(f"Efeito “{spec.name}” aplicado.", 3000)
        if refresh:
            self.on_edited()

    def _transition_dropped(self, cid, ttype):
        c = self.project.clip_by_id(cid)
        if c is None or c not in self.project.storyline:
            return
        idx = self.project.storyline.index(c)
        mx = self.project.max_transition(idx)
        if idx == 0 or mx < 0.05:
            self.statusBar().showMessage("Clipes curtos demais para uma transição aqui.", 4000)
            return
        self.history.push()
        if ttype:
            c.transition_type = ttype
        if c.transition <= 0:
            c.transition = min(float(self.settings.value("default_transition", 1.0)), mx)
        self.tl.select("tr:" + c.id)
        self.on_edited()

    # ---------- menus de contexto da linha do tempo ----------
    def _context_menu(self, target, gp):
        m = QMenu(self)
        kind = target[0]
        if kind == "clip":
            c = self.project.clip_by_id(target[1])
            if c is None:
                return
            is_title = isinstance(c, model.Title)
            med = None if is_title else self.project.media.get(c.media_id)
            m.addAction("Cortar na agulha\tB", self.blade)
            m.addAction("Duplicar\tCtrl+D", self.duplicate)
            m.addAction("Apagar\tDelete", self.delete)
            if not is_title:
                m.addSeparator()
                if med is not None and med.has_audio and c in self.project.storyline:
                    m.addAction("Separar áudio para trilha própria\tCtrl+Shift+S", self.detach_audio)
                if med is not None and med.has_audio:
                    ex = m.addMenu("Extrair áudio para arquivo")
                    for fmt, label in (("wav", "WAV"), ("flac", "FLAC"), ("mp3", "MP3"), ("m4a", "AAC")):
                        ex.addAction(label, lambda f=fmt, mid=c.media_id: self.extract_audio(mid, f))
                sp = m.addMenu("Velocidade")
                for v in (0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 4.0):
                    a = sp.addAction(f"{v:g}×", lambda v=v: self._set_speed(v))
                    a.setCheckable(True)
                    a.setChecked(abs(c.speed - v) < 1e-6)
                if med is not None and med.kind == "video":
                    m.addAction("Congelar quadro na agulha\tShift+F", self.freeze_frame)
                    m.addAction("De trás para frente", lambda: self._toggle_attr(c, "reverse"))
                if c in self.project.storyline:
                    idx = self.project.storyline.index(c)
                    if idx > 0:
                        tm = m.addMenu("Transição de entrada")
                        for g, lst in fx.transitions(mediamod.ffmpeg_major() or 99):
                            gm = tm.addMenu(g)
                            for tid, name in lst:
                                gm.addAction(name, lambda tid=tid, cid=c.id: self._transition_dropped(cid, tid))
                if med is not None and med.has_video:
                    m.addAction("Mover entre V1 e sobreposição\tCtrl+Shift+O", self.toggle_overlay)
                em = m.addMenu("Adicionar efeito")
                self.inspector._fill_fx_menu(c, med)
                for a in self.inspector.fx_add.menu().actions():
                    em.addAction(a)
                if c.effects:
                    m.addAction("Remover todos os efeitos", lambda: self._clear_effects(c))
                cm = m.addMenu("Cor da etiqueta")
                from .timeline import LABEL_COLORS
                for key in LABEL_COLORS:
                    cm.addAction(key.capitalize() if key else "Padrão", lambda k=key: self._set_label_color(c, k))
                m.addAction("Renomear clipe…", lambda: self._rename_clip(c))
                m.addAction("Mostrar mídia na biblioteca", lambda: self._show_in_library(c.media_id))
        elif kind == "transition":
            c = self.project.clip_by_id(target[1])
            if c is None:
                return
            for g, lst in fx.transitions(mediamod.ffmpeg_major() or 99):
                gm = m.addMenu(g)
                for tid, name in lst:
                    a = gm.addAction(name, lambda tid=tid: self._transition_dropped(c.id, tid))
                    a.setCheckable(True)
                    a.setChecked(tid == c.transition_type)
            dm = m.addMenu("Duração")
            for d in (0.25, 0.5, 1.0, 1.5, 2.0, 3.0):
                dm.addAction(f"{d:g} s", lambda d=d: self._set_transition_dur(c, d))
            m.addSeparator()
            m.addAction("Usar este tipo e duração em todos os cortes", self.inspector._tr_all)
            m.addAction("Remover transição", self.inspector._tr_remove)
        elif kind == "track":
            name = target[1]
            tr = self.project.track(name)
            if name != "T":
                for k, label in (("mute", "Mudo / oculto"), ("solo", "Solo"), ("lock", "Travar")):
                    a = m.addAction(label, lambda k=k: self._toggle_track(name, k))
                    a.setCheckable(True)
                    a.setChecked(tr.get(k, False))
                m.addAction("Renomear trilha…", lambda: self._rename_track(name))
                m.addAction("Altura padrão", lambda: self._track_height(name, 1.0))
                m.addSeparator()
            m.addAction("Nova trilha de vídeo", lambda: self._add_track("video"))
            m.addAction("Nova trilha de áudio", lambda: self._add_track("audio"))
            if name not in ("V1", "T"):
                m.addAction("Remover esta trilha (vazia)", lambda: self._remove_track(name))
        else:
            t, lane = target[1], target[2]
            m.addAction("Pôr a agulha aqui", lambda: self.goto(t))
            m.addAction("Adicionar título aqui", lambda: (self.goto(t), self.add_title()))
            m.addAction("Adicionar marcador aqui", lambda: (self.goto(t), self.toggle_marker()))
            m.addSeparator()
            m.addAction("Nova trilha de vídeo", lambda: self._add_track("video"))
            m.addAction("Nova trilha de áudio", lambda: self._add_track("audio"))
            m.addAction("Mostrar tudo\tShift+Z", lambda: (self.tl.zoom_to_fit(), self.tl.fit_tracks()))
        m.exec_(gp)

    def _set_speed(self, v):
        c = self.selected_clip()
        if c is None or isinstance(c, model.Title):
            return
        self.history.push()
        c.speed = v
        self.project.clamp_transitions()
        self.on_edited()

    def _toggle_attr(self, c, attr):
        self.history.push()
        setattr(c, attr, not getattr(c, attr))
        self.on_edited()

    def _clear_effects(self, c):
        self.history.push()
        c.effects = []
        self.inspector._fx_sig = None
        self.on_edited()

    def _set_label_color(self, c, key):
        self.history.push()
        c.color = key
        self.on_edited()

    def _rename_clip(self, c):
        from .qt.QtWidgets import QInputDialog
        txt, ok = QInputDialog.getText(self, "Renomear clipe", "Nome:", text=c.label or "")
        if ok:
            self.history.push()
            c.label = txt.strip()
            self.on_edited()

    def _show_in_library(self, mid):
        self.shell.show_panel("library")
        for i in range(self.library.count()):
            it = self.library.item(i)
            if it.data(Qt.UserRole) == mid:
                self.library.setCurrentItem(it)
                self.library.scrollToItem(it)

    def _set_transition_dur(self, c, d):
        idx = self.project.storyline.index(c)
        self.history.push()
        c.transition = min(d, self.project.max_transition(idx))
        self.on_edited()

    def _toggle_track(self, name, k):
        self.history.push()
        tr = self.project.track(name)
        tr[k] = not tr.get(k, False)
        self.on_edited()

    def _rename_track(self, name):
        from .qt.QtWidgets import QInputDialog
        tr = self.project.track(name)
        txt, ok = QInputDialog.getText(self, "Renomear trilha", f"Nome da trilha {name}:", text=tr.get("name", ""))
        if ok:
            self.history.push()
            tr["name"] = txt.strip()
            self.on_edited()

    def _track_height(self, name, f):
        self.project.track(name)["height"] = f
        self.tl.update()
        self.timeline.sync_scroll()

    def _add_track(self, kind):
        self.history.push()
        self.project.add_track(kind)
        self.on_edited()

    def _remove_track(self, name):
        self.history.push()
        if not self.project.remove_track(name):
            self.history.discard_last()
            self.statusBar().showMessage("Só dá para remover uma trilha vazia (e não a última do tipo).", 4000)
            return
        self.on_edited()

    # ---------- painel de títulos ----------
    def _build_titles_panel(self):
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(6, 6, 6, 6)
        grid = QHBoxLayout()
        for label, pos in (("Título central", "center"), ("Legenda inferior", "lower"),
                           ("Topo", "top"), ("Rodapé", "bottom")):
            b_ = QPushButton(label)
            b_.clicked.connect(lambda _=False, pos=pos: self.add_title(pos))
            grid.addWidget(b_)
        v.addLayout(grid)
        row = QHBoxLayout()
        b1 = QPushButton("Importar legendas .srt…")
        b1.clicked.connect(self.import_srt)
        b2 = QPushButton("Exportar .srt…")
        b2.clicked.connect(self.export_srt)
        row.addWidget(b1)
        row.addWidget(b2)
        v.addLayout(row)
        self.titles_list = QListWidget()
        self.titles_list.itemClicked.connect(lambda it: (self.tl.select(it.data(Qt.UserRole)),
                                                          self.goto(self.project.clip_by_id(it.data(Qt.UserRole)).start)))
        v.addWidget(QLabel("Títulos do projeto:"))
        v.addWidget(self.titles_list, 1)
        return w

    def _refresh_titles_list(self):
        if not hasattr(self, "titles_list"):
            return
        self.titles_list.clear()
        for t in sorted(self.project.titles, key=lambda x: x.start):
            it = QListWidgetItem(f"{fmt_tc(t.start, self.project.fps)}  {t.text.splitlines()[0] if t.text else '(vazio)'}")
            it.setData(Qt.UserRole, t.id)
            self.titles_list.addItem(it)

    # ---------- componentes e atualizações ----------
    def show_components(self):
        from . import components as comp
        dlg = QDialog(self)
        dlg.setWindowTitle("Componentes e atualizações")
        dlg.resize(min(760, self.width()), min(520, self.height()))
        v = QVBoxLayout(dlg)
        info = QLabel(comp.about_text().replace("\n", "<br>"))
        info.setWordWrap(True)
        v.addWidget(info)
        lst = QListWidget()
        v.addWidget(lst, 1)

        def fill():
            lst.clear()
            for label, ok, det, pkgs in comp.status():
                it = QListWidgetItem(f"{'✔' if ok else '○'}  {label} — {det}" +
                                     (f"   [{' '.join(pkgs)}]" if pkgs and not ok else ""))
                lst.addItem(it)
        fill()
        msg = QLabel("O Directeur e seus componentes são atualizados pela central de atualizações do sistema "
                     "(Boutique no pouOS; Discover, GNOME Software ou Atualizações no Debian e Ubuntu).")
        msg.setWordWrap(True)
        v.addWidget(msg)
        row = QHBoxLayout()
        b_check = QPushButton("Verificar atualizações")
        b_store = QPushButton("Abrir a central de atualizações")
        b_inst = QPushButton("Instalar componentes que faltam")
        b_close = QPushButton("Fechar")
        for b_ in (b_check, b_store, b_inst):
            row.addWidget(b_)
        row.addStretch(1)
        row.addWidget(b_close)
        v.addLayout(row)
        b_close.clicked.connect(dlg.accept)
        miss = comp.missing_packages()
        b_inst.setEnabled(bool(miss))
        b_store.setEnabled(comp.store_command() is not None)

        def check():
            QApplication.setOverrideCursor(Qt.WaitCursor)
            try:
                ups = comp.check_updates()
            finally:
                QApplication.restoreOverrideCursor()
            if ups is None:
                msg.setText("Não foi possível consultar o gerenciador de pacotes deste sistema.")
            elif not ups:
                msg.setText("Tudo em dia: nenhum componente do Directeur tem atualização no catálogo do sistema.")
            else:
                msg.setText("Atualizações disponíveis: " + ", ".join(f"{p} {a} → {b}" for p, a, b in ups) +
                            ". Abra a central de atualizações para instalar.")

        def store():
            cmd = comp.store_command()
            if cmd:
                QProcess.startDetached(cmd[0], cmd[1:])

        def install():
            cmd = comp.install_command(miss)
            if cmd is None:
                return
            if cmd[0] in ("pkexec", "sudo"):
                proc = QProcess(dlg)
                proc.finished.connect(lambda *a: (plugins.load_all(force=True), fill(),
                                                  msg.setText("Instalação concluída. Os novos plugins já aparecem "
                                                              "nos painéis de efeitos.") if proc.exitCode() == 0
                                                  else msg.setText("A instalação não foi concluída."),
                                                  self._plugins_ready()))
                proc.start(cmd[0], cmd[1:])
                msg.setText("Instalando… (o sistema vai pedir a senha de administrador)")
            else:
                msg.setText("Rode no terminal, como administrador:\n" + " ".join(cmd))
                msg.setTextInteractionFlags(Qt.TextSelectableByMouse)
        b_check.clicked.connect(check)
        b_store.clicked.connect(store)
        b_inst.clicked.connect(install)
        dlg.exec_()

    # ---------- assistentes ----------
    def _run_bg(self, label, fn, done):
        """Executa fn() numa thread e chama done(resultado ou exceção) na interface."""
        import threading
        self.statusBar().showMessage(label + "…")
        QApplication.setOverrideCursor(Qt.BusyCursor)
        box = {}

        def work():
            try:
                box["r"] = fn()
            except Exception as ex:
                box["r"] = ex
            self._thumbs.done.emit("__bg__", "")
        self._bg_done = lambda: (QApplication.restoreOverrideCursor(), done(box.get("r")))
        threading.Thread(target=work, daemon=True).start()

    def _story_clip_at_playhead(self):
        c = self.selected_clip()
        if c in self.project.storyline:
            return c
        t = self.tl.playhead
        for cc, s in self.project.storyline_layout():
            if s <= t < s + cc.duration:
                return cc
        return None

    def auto_scenes(self, cut=False):
        p = self.project
        jobs = []
        for c, s in p.storyline_layout():
            m = p.media[c.media_id]
            if m.kind == "video":
                jobs.append((c.id, s, m.path, c.src_in, c.span, c.speed))
        if not jobs:
            self.statusBar().showMessage("Não há vídeos na V1 para analisar.", 4000)
            return

        def fn():
            out = []
            for cid, s, path, src_in, span, sp in jobs:
                for t in detect_scenes(path, src_in, span):
                    if 0.3 < t < span - 0.3:
                        out.append(s + t / sp)
            return sorted(out)

        def done(r):
            if isinstance(r, Exception) or r is None:
                QMessageBox.warning(self, APP_NAME, f"A detecção falhou: {r}")
                return
            if not r:
                self.statusBar().showMessage("Nenhuma troca de cena encontrada.", 5000)
                return
            self.history.push()
            if cut:
                n = sum(model.blade(p, t, only_storyline=True) for t in r)
                self.statusBar().showMessage(f"{n} cortes feitos nas trocas de cena.", 6000)
            else:
                for t in r:
                    if not any(abs(t - mk) < 0.05 for mk in p.markers):
                        p.markers.append(round(t, 4))
                p.markers.sort()
                self.statusBar().showMessage(f"{len(r)} marcadores nas trocas de cena.", 6000)
            self.on_edited()
        self._run_bg("Detectando cenas", fn, done)

    def auto_silence(self):
        c = self._story_clip_at_playhead()
        if c is None:
            self.statusBar().showMessage("Selecione um clipe da V1 com som.", 4000)
            return
        m = self.project.media[c.media_id]
        if not m.has_audio:
            self.statusBar().showMessage("Esse clipe não tem som.", 4000)
            return
        cid, path, src_in, span, sp = c.id, m.path, c.src_in, c.span, c.speed

        def done(r):
            if isinstance(r, Exception) or r is None:
                QMessageBox.warning(self, APP_NAME, f"A análise falhou: {r}")
                return
            sil = [(a, b) for a, b in r if b - a >= 0.6]
            if not sil:
                self.statusBar().showMessage("Nenhum silêncio longo encontrado.", 5000)
                return
            p = self.project
            cl = p.clip_by_id(cid)
            if cl is None or cl not in p.storyline:
                return
            self.history.push()
            # corta nas bordas de cada silêncio (de trás para frente) e apaga os trechos silenciosos
            base = dict((x.id, st) for x, st in p.storyline_layout())[cid]
            pad = 0.12
            removed = 0
            for a, b in reversed(sil):
                ta, tb = base + (a + pad) / sp, base + (b - pad) / sp
                if tb - ta < 0.2:
                    continue
                model.blade(p, tb, only_storyline=True)
                model.blade(p, ta, only_storyline=True)
                for x, st in p.storyline_layout():
                    if abs(st - ta) < 0.02 and x.media_id == cl.media_id:
                        p.storyline.remove(x)
                        removed += 1
                        break
            p.clamp_transitions()
            self.statusBar().showMessage(f"{removed} trechos de silêncio removidos.", 6000)
            self.on_edited()
        self._run_bg("Procurando silêncios", lambda: detect_silences(path, src_in, span), done)

    def auto_subtitles(self):
        c = self._story_clip_at_playhead()
        if c is None:
            c = next((x for x in self.project.audio), None)
        if c is None:
            self.statusBar().showMessage("Selecione um clipe com fala.", 4000)
            return
        m = self.project.media[c.media_id]
        if not m.has_audio:
            self.statusBar().showMessage("Esse clipe não tem som.", 4000)
            return
        if not whisper_cmd():
            QMessageBox.information(self, APP_NAME, "As legendas automáticas usam o whisper.cpp, que roda no próprio "
                                    "computador (sem internet). Instale-o em Ajuda → Componentes e atualizações e "
                                    "coloque um modelo (ggml-*.bin) em ~/.local/share/directeur/models.")
            return
        start = self.clip_start(c)
        path, src_in, span, sp = m.path, c.src_in, c.span, c.speed

        def done(r):
            if isinstance(r, Exception) or r is None:
                QMessageBox.warning(self, APP_NAME, str(r))
                return
            self.history.push()
            items = [(start + a / sp, start + b / sp, t) for a, b, t in r]
            self.project.titles.extend(srtmod.to_titles(items))
            self.statusBar().showMessage(f"{len(items)} legendas criadas na trilha T.", 6000)
            self.on_edited()
        self._run_bg("Transcrevendo a fala", lambda: transcribe(path, src_in, span), done)

    def _fill_ext_assistants(self):
        self.ext_menu.clear()
        ms = manifests()
        if not ms:
            a = self.ext_menu.addAction("Nenhum assistente conectado")
            a.setEnabled(False)
        for mf in ms:
            self.ext_menu.addAction(mf["name"] + (" (online)" if mf.get("online") else ""),
                                    lambda mf=mf: self._ask_assistant(mf))
        self.ext_menu.addSeparator()
        self.ext_menu.addAction("Recarregar lista", self._fill_ext_assistants)

    def _ask_assistant(self, mf):
        from .qt.QtWidgets import QInputDialog
        txt, ok = QInputDialog.getMultiLineText(self, mf["name"], mf.get("description", "Pedido ao assistente:"))
        if not ok:
            return
        snap = self.project.to_dict()
        sel = self.tl.selection()

        def done(r):
            if isinstance(r, Exception) or r is None:
                QMessageBox.warning(self, mf["name"], str(r))
                return
            if isinstance(r, dict) and r.get("project"):
                self.history.push()
                try:
                    path = self.project.path
                    self.project.load_dict(r["project"])
                    self.project.path = path
                except Exception as ex:
                    self.history.undo()
                    QMessageBox.warning(self, mf["name"], f"Resposta inválida: {ex}")
                    return
                self.after_history()
            if isinstance(r, dict) and r.get("message"):
                QMessageBox.information(self, mf["name"], r["message"])
        self._run_bg(f"Consultando {mf['name']}",
                     lambda: call_assistant(mf, "request", snap, sel, self.tl.playhead, txt), done)

    def _assistant_help(self):
        QMessageBox.information(self, "Conectar um assistente", (
            "<p>Assistentes do sistema (por exemplo, as IAs do pouOS) se conectam ao Directeur por um "
            "manifesto JSON em <code>~/.local/share/directeur/assistants/</code> ou "
            "<code>/usr/local/share/directeur/assistants/</code>:</p>"
            "<pre>{\"name\": \"Meu assistente\", \"command\": [\"programa\", \"--directeur\"],\n"
            " \"description\": \"o que ele faz\", \"online\": false}</pre>"
            "<p>O Directeur envia o projeto, a seleção, a posição da agulha e o pedido em JSON pela entrada "
            "padrão; o assistente responde com <code>{\"message\": \"…\"}</code> e, se quiser editar, "
            "<code>\"project\"</code> com o projeto alterado (a edição pode ser desfeita).</p>"))

    def _shutdown(self):
        """Para players, renderizações e processos antes de o Qt encerrar."""
        try:
            self.pcache.stop()
            self.viewer.stop_all()
            for job in [self._export_job] if self._export_job else []:
                job["proc"].kill()
        except Exception:
            pass

    # ---------- utilidades de tempo ----------
    def clip_start(self, c):
        if c in self.project.storyline:
            return dict((x.id, st) for x, st in self.project.storyline_layout())[c.id]
        return c.start

    def clip_local_time(self, c):
        return max(0.0, min(c.duration, self.tl.playhead - self.clip_start(c)))

    # ---------- ajuda ----------
    def show_shortcuts(self):
        QMessageBox.information(self, "Atalhos de teclado", """<table cellpadding=3>
<tr><td><b>Espaço</b></td><td>Reproduzir / pausar</td></tr>
<tr><td><b>← / →</b></td><td>Quadro anterior / próximo</td></tr>
<tr><td><b>Shift+← / →</b></td><td>Voltar / avançar 1 s</td></tr>
<tr><td><b>↑ / ↓</b></td><td>Corte anterior / próximo</td></tr>
<tr><td><b>Home / End</b></td><td>Início / fim</td></tr>
<tr><td><b>B</b></td><td>Cortar na agulha</td></tr>
<tr><td><b>Q / W</b></td><td>Aparar início / fim do clipe até a agulha</td></tr>
<tr><td><b>E</b></td><td>Acrescentar mídia selecionada ao fim</td></tr>
<tr><td><b>T / Shift+T</b></td><td>Adicionar / remover transição</td></tr>
<tr><td><b>Delete</b></td><td>Apagar clipe (a trilha V1 fecha o buraco)</td></tr>
<tr><td><b>Ctrl+D</b></td><td>Duplicar clipe</td></tr>
<tr><td><b>N</b></td><td>Ligar / desligar ímã</td></tr>
<tr><td><b>J / K / L</b></td><td>Voltar 5 s / pausar / reproduzir</td></tr>
<tr><td><b>[ / ] / Ctrl+0</b></td><td>Mais lento / mais rápido / velocidade normal</td></tr>
<tr><td><b>Ctrl+T / Ctrl+Shift+T</b></td><td>Novo título / nova legenda</td></tr>
<tr><td><b>M</b>, Ctrl+← / →</td><td>Marcador; ir ao marcador anterior / próximo</td></tr>
<tr><td><b>I / O / Alt+X</b></td><td>Entrada / saída do intervalo / limpar</td></tr>
<tr><td><b>Ctrl+Shift+S</b></td><td>Separar o áudio do clipe</td></tr>
<tr><td><b>Ctrl+Shift+E</b></td><td>Exportar o quadro atual como imagem</td></tr>
<tr><td><b>Shift+F</b></td><td>Congelar o quadro na agulha (2 s)</td></tr>
<tr><td><b>Ctrl+Shift+O</b></td><td>Mover o clipe entre V1 e V2 (sobreposição)</td></tr>
<tr><td><b>Ctrl+Shift+R</b></td><td>Gravar narração</td></tr>
<tr><td><b>Ctrl+Shift+W</b></td><td>Escopos (forma de onda, parada RGB, vetorscópio, histograma)</td></tr>
<tr><td><b>= / -</b>, Ctrl+roda</td><td>Zoom da linha do tempo</td></tr>
<tr><td><b>Shift+Z</b></td><td>Mostrar projeto inteiro</td></tr>
<tr><td><b>Ctrl+Z / Ctrl+Shift+Z</b></td><td>Desfazer / refazer</td></tr>
<tr><td><b>Ctrl+I / Ctrl+E</b></td><td>Importar / exportar</td></tr>
</table>
<p>Arraste as bordas de um clipe para aparar. Na trilha V1 os clipes ficam sempre
encostados; arraste um clipe para mudar a ordem. Nas trilhas A1/A2 o áudio fica onde você soltar.
Títulos ficam na trilha T, por cima do vídeo. A trilha V2 sobrepõe vídeos e imagens (picture-in-picture,
logotipos, chroma key), com posição, escala, opacidade e movimento.</p>""")

    def about(self):
        QMessageBox.about(self, f"Sobre o {APP_NAME}",
                          f"<h3>{APP_NAME} {__version__}</h3>"
                          "<p>Editor de vídeo não linear, livre e leve.</p>"
                          "<p>Python + Qt5, renderização com FFmpeg.<br>Licença GPL-3.0-ou-posterior.</p>")

    def closeEvent(self, e):
        if self._proc is not None:
            QMessageBox.warning(self, APP_NAME, "Aguarde ou cancele a exportação em andamento.")
            e.ignore()
            return
        if self.confirm_discard():
            self.viewer.stop_all()
            self.pcache.stop()
            self.clear_autosave()
            e.accept()
        else:
            e.ignore()


def apply_dark_theme(app):
    app.setStyle("Fusion")
    p = QPalette()
    base, alt, text = QColor(37, 38, 42), QColor(28, 29, 32), QColor(225, 225, 228)
    p.setColor(QPalette.Window, base)
    p.setColor(QPalette.WindowText, text)
    p.setColor(QPalette.Base, alt)
    p.setColor(QPalette.AlternateBase, base)
    p.setColor(QPalette.ToolTipBase, alt)
    p.setColor(QPalette.ToolTipText, text)
    p.setColor(QPalette.Text, text)
    p.setColor(QPalette.Button, QColor(50, 51, 56))
    p.setColor(QPalette.ButtonText, text)
    p.setColor(QPalette.Highlight, QColor(214, 120, 40))
    p.setColor(QPalette.HighlightedText, QColor(255, 255, 255))
    p.setColor(QPalette.Disabled, QPalette.Text, QColor(110, 110, 115))
    p.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(110, 110, 115))
    app.setPalette(p)
