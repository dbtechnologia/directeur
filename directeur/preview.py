"""Visualizador: compõe a linha do tempo (dois players A/B, imagens, títulos, fades)
numa cena gráfica sincronizada a um relógio."""
import os
import threading

from .qt.QtCore import Qt, QTimer, QElapsedTimer, QUrl, pyqtSignal, QObject, QRectF, QSizeF, QPointF
from .qt.QtGui import QPixmap, QImage, QColor, QBrush, QTransform, QPainter, QPen
from .qt.QtWidgets import (QGraphicsView, QGraphicsScene, QGraphicsPixmapItem, QGraphicsRectItem,
                             QGraphicsSimpleTextItem, QFrame, QSizePolicy)

from . import media as mediamod
from .model import AUDIO_LANES

from .qt import HAVE_MULTIMEDIA as HAVE_MM, epos
if HAVE_MM:
    from .qt import (MediaPlayer, PlayingState, LoadedMedia, BufferedMedia, BufferingMedia,
                     EndOfMedia, GraphicsVideoItem as QGraphicsVideoItem)

    class QMediaPlayer:          # nomes usados no restante do arquivo
        PlayingState = PlayingState
        LoadedMedia = LoadedMedia
        BufferedMedia = BufferedMedia
        BufferingMedia = BufferingMedia
        EndOfMedia = EndOfMedia

DRIFT_MS = 300


class _FrameBridge(QObject):
    ready = pyqtSignal(bytes, int)


class _Slot:
    """Um player ligado a uma trilha/canal."""

    def __init__(self, player):
        self.player = player
        self.path = None
        self.pending = None
        self.scrub = False

    def load(self, path):
        if path != self.path:
            self.path = path
            self.player.setMedia(path)
            return True
        return False


GUIDES = [("safe", "Áreas seguras (ação 93 %, títulos 90 %)"), ("thirds", "Regra dos terços"),
          ("center", "Centro"), ("social", "Zonas da interface de apps verticais")]


class _Guides(QGraphicsRectItem):
    """Guias sobre a imagem: áreas seguras, terços, centro e zonas cobertas pela interface
    de apps de vídeo vertical (perfil, legenda e botões). Não saem na exportação."""

    def __init__(self):
        super().__init__()
        self.on = set()
        self.setZValue(70)
        self.setPen(QPen(Qt.NoPen))

    def paint(self, p, opt, widget=None):
        if not self.on:
            return
        r = self.rect()
        W, H = r.width(), r.height()
        lw = max(1.0, min(W, H) / 400)
        pen = QPen(QColor(255, 255, 255, 170), lw, Qt.DashLine)
        pen.setCosmetic(False)
        p.setBrush(Qt.NoBrush)
        if "safe" in self.on:
            p.setPen(pen)
            p.drawRect(QRectF(W * 0.035, H * 0.035, W * 0.93, H * 0.93))
            p.setPen(QPen(QColor(255, 216, 74, 190), lw, Qt.DashLine))
            p.drawRect(QRectF(W * 0.05, H * 0.05, W * 0.90, H * 0.90))
        if "thirds" in self.on:
            p.setPen(QPen(QColor(255, 255, 255, 120), lw))
            for k in (1, 2):
                p.drawLine(QPointF(W * k / 3, 0), QPointF(W * k / 3, H))
                p.drawLine(QPointF(0, H * k / 3), QPointF(W, H * k / 3))
        if "center" in self.on:
            p.setPen(QPen(QColor(255, 255, 255, 200), lw))
            c = min(W, H) * 0.03
            p.drawLine(QPointF(W / 2 - c, H / 2), QPointF(W / 2 + c, H / 2))
            p.drawLine(QPointF(W / 2, H / 2 - c), QPointF(W / 2, H / 2 + c))
        if "social" in self.on:
            fill = QColor(217, 75, 75, 85)
            p.setPen(QPen(QColor(217, 75, 75, 160), lw))
            p.setBrush(fill)
            if H > W * 1.05:            # vertical: topo, rodapé e coluna de botões
                p.drawRect(QRectF(0, 0, W, H * 0.12))
                p.drawRect(QRectF(0, H * 0.78, W, H * 0.22))
                p.drawRect(QRectF(W * 0.86, H * 0.42, W * 0.14, H * 0.36))
            else:                        # horizontal/quadrado: barra de controles
                p.drawRect(QRectF(0, H * 0.88, W, H * 0.12))


class Viewer(QGraphicsView):
    timeChanged = pyqtSignal(float)
    playingChanged = pyqtSignal(bool)

    def __init__(self, project, parent=None):
        super().__init__(parent)
        self.project = project
        self.playing = False
        self.rate = 1.0          # J/K/L: −8…8 (negativo = para trás)
        self.loop = False        # repetir (projeto inteiro ou o intervalo em reprodução)
        self.range = None        # (início, fim) da reprodução atual (I→O, ao redor da agulha)
        self.base_t = 0.0
        self.clock = QElapsedTimer()
        self.timer = QTimer(self, interval=33)
        self.timer.timeout.connect(self._tick)
        self.pixcache = {}
        self.title_png = None  # função injetada: (title, W, H) -> caminho
        self.proxy_for = None  # função injetada: (media) -> caminho do proxy ou None
        self.cache = None      # PreviewCache (prévia fiel), injetado
        self.render_active = False
        self.setMinimumSize(48, 27)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setBackgroundBrush(QColor(12, 12, 13))
        self.setRenderHints(QPainter.SmoothPixmapTransform | QPainter.Antialiasing)

        self.scene_ = QGraphicsScene(self)
        self.setScene(self.scene_)
        self.canvas = QGraphicsRectItem()
        self.canvas.setBrush(QBrush(Qt.black))
        self.canvas.setPen(QPen(Qt.NoPen))
        self.scene_.addItem(self.canvas)

        self.pitems = [QGraphicsPixmapItem() for _ in range(3)]   # 0/1 = V1 A/B, 2 = V2
        for it in self.pitems:
            it.setTransformationMode(Qt.SmoothTransformation)
            it.setVisible(False)
            self.scene_.addItem(it)
        self.vitems, self.vslots, self.aslots = [], [], []
        if HAVE_MM:
            for _ in range(3):
                vi = QGraphicsVideoItem()
                vi.setAspectRatioMode(Qt.KeepAspectRatio)
                vi.setVisible(False)
                self.scene_.addItem(vi)
                sl = _Slot(MediaPlayer(self, video=True))
                sl.player.setVideoOutput(vi)
                self.vitems.append(vi)
                self.vslots.append(sl)
            self.aslots = [_Slot(MediaPlayer(self)) for _ in range(AUDIO_LANES)]
            for s in self.vslots + self.aslots:
                s.player.mediaStatusChanged.connect(lambda st, s=s: self._status(s, st))
        self.titems = []          # pool de itens de título
        self._last_target = {}
        self.fade_rect = QGraphicsRectItem()
        self.fade_rect.setBrush(QBrush(Qt.black))
        self.fade_rect.setPen(QPen(Qt.NoPen))
        self.fade_rect.setZValue(50)
        self.fade_rect.setOpacity(0)
        self.scene_.addItem(self.fade_rect)
        # prévia renderizada (fiel): dois players alternados + quadro exato
        self.ritems, self.rslots = [], []
        if HAVE_MM:
            for _ in range(2):
                vi = QGraphicsVideoItem()
                vi.setAspectRatioMode(Qt.KeepAspectRatio)
                vi.setZValue(55)
                vi.setVisible(False)
                self.scene_.addItem(vi)
                sl = _Slot(MediaPlayer(self, video=True))
                sl.player.setVideoOutput(vi)
                sl.player.mediaStatusChanged.connect(lambda st, s=sl: self._status(s, st))
                self.ritems.append(vi)
                self.rslots.append(sl)
        self.exact = QGraphicsPixmapItem()
        self.exact.setZValue(57)
        self.exact.setTransformationMode(Qt.SmoothTransformation)
        self.exact.setVisible(False)
        self.scene_.addItem(self.exact)
        self._exact_t = None
        self._exact_timer = QTimer(self, singleShot=True, interval=120)
        self._exact_timer.timeout.connect(self._ask_exact)
        self.guides = _Guides()
        self.scene_.addItem(self.guides)
        self.hint = QGraphicsSimpleTextItem("Importe mídia e arraste para a linha do tempo")
        self.hint.setBrush(QColor(130, 130, 135))
        self.hint.setZValue(60)
        self.scene_.addItem(self.hint)
        self._geom = None
        self.update_geometry()

        # modo alternativo (sem QtMultimedia): quadros via ffmpeg
        self._bridge = _FrameBridge()
        self._bridge.ready.connect(self._frame_ready)
        self._grab_busy = False
        self._grab_seq = 0
        self._grab_timer = QTimer(self, singleShot=True, interval=90)
        self._grab_timer.timeout.connect(self._grab_now)
        self._grab_req = None
        self._grab_key = None

    # ---------- geometria ----------
    def update_geometry(self):
        W, H = self.project.width, self.project.height
        if self._geom == (W, H, self.project.bg_color):
            return
        self._geom = (W, H, self.project.bg_color)
        r = QRectF(0, 0, W, H)
        self.canvas.setBrush(QBrush(QColor(self.project.bg_color)))
        self.scene_.setSceneRect(r)
        self.canvas.setRect(r)
        self.fade_rect.setRect(r)
        self.guides.setRect(r)
        for vi in self.vitems[:2] + self.ritems:
            vi.setSize(QSizeF(W, H))
        f = self.hint.font()
        f.setPixelSize(max(12, H // 28))
        self.hint.setFont(f)
        br = self.hint.boundingRect()
        self.hint.setPos((W - br.width()) / 2, (H - br.height()) / 2)
        self.pixcache_scaled = {}
        self.titems_cache = {}
        self._fit()

    def set_guide(self, key, on):
        (self.guides.on.add if on else self.guides.on.discard)(key)
        self.guides.update()

    def _fit(self):
        self.fitInView(self.scene_.sceneRect(), Qt.KeepAspectRatio)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit()

    def showEvent(self, e):
        super().showEvent(e)
        self._fit()

    # ---------- relógio ----------
    def current_time(self):
        if self.playing:
            return max(0.0, self.base_t + self.clock.elapsed() / 1000.0 * self.rate)
        return self.base_t

    def play(self):
        if self.playing:
            return
        dur = self.project.duration()
        if dur <= 0:
            return
        if self.base_t >= dur - 0.05 and self.rate > 0:
            self.base_t = 0.0
        self.playing = True
        self.clock.start()
        self.timer.start()
        self.sync(self.base_t, force=True)
        self.playingChanged.emit(True)

    def pause(self):
        if not self.playing:
            return
        self.base_t = self.current_time()
        self.playing = False
        self.rate = 1.0
        self.range = None
        self.timer.stop()
        for s in self.vslots + self.aslots + self.rslots:
            s.player.pause()
        self.sync(self.base_t, force=True)
        self.playingChanged.emit(False)

    def toggle(self):
        self.pause() if self.playing else self.play()

    def seek(self, t):
        self.base_t = max(0.0, t)
        if self.playing:
            self.clock.restart()
        self.sync(self.base_t, force=True)

    def stop_all(self):
        self.pause()
        for s in self.vslots + self.aslots + self.rslots:
            s.player.stop()
            s.load(None)

    def set_rate(self, r):
        """Velocidade de reprodução (J/K/L). Reinicia o relógio no tempo atual."""
        t = self.current_time()
        self.rate = max(-8.0, min(8.0, r)) or 1.0
        self.base_t = t
        if not self.playing:
            self.play()
        else:
            self.clock.restart()
            self.sync(t, force=True)

    def play_range(self, a, b):
        """Toca de a até b (e repete se `loop` estiver ligado)."""
        dur = self.project.duration()
        a, b = max(0.0, a), min(dur, b)
        if b - a < 0.05:
            return
        self.pause()
        self.rate = 1.0
        self.base_t = a
        self.play()
        self.range = (a, b)

    def _tick(self):
        t = self.current_time()
        dur = self.project.duration()
        a, b = self.range if self.range else (0.0, dur)
        if self.rate > 0 and t >= b:
            if self.loop:
                rng = self.range
                self.base_t = a
                self.clock.restart()
                self.range = rng
                self.sync(a, force=True)
                self.timeChanged.emit(a)
                return
            self.pause()
            self.seek(b)
            self.timeChanged.emit(b)
            return
        if self.rate < 0 and t <= a + 1e-3:
            if self.loop:
                self.base_t = b
                self.clock.restart()
                self.sync(b, force=True)
                self.timeChanged.emit(b)
                return
            self.pause()
            self.seek(a)
            self.timeChanged.emit(a)
            return
        self.sync(t)
        self.timeChanged.emit(t)

    # ---------- composição ----------
    def _active(self, t):
        """[(índice, clipe, início)] ativos em t (no máximo 2, durante transições)."""
        lay = self.project.storyline_layout()
        act = [(i, c, s) for i, (c, s) in enumerate(lay) if s <= t < s + c.duration]
        if not act and lay:
            c, s = lay[-1]
            if abs(t - (s + c.duration)) < 0.05:
                act = [(len(lay) - 1, c, s)]
        return act[-2:]

    def _src(self, m):
        if self.proxy_for is not None and m.kind == "video":
            p = self.proxy_for(m)
            if p:
                return p
        return m.path

    @staticmethod
    def _motion_transform(c, frac, W, H, overlay=False):
        """Transformação do item para a posição/escala do clipe."""
        x, y, z = c.motion_at(frac)
        if overlay:
            z = max(0.02, z)
            ox = (W - W * z) / 2 + x * W / 2
            oy = (H - H * z) / 2 + y * H / 2
            return QTransform(z, 0, 0, z, ox, oy)
        z = max(1.0, z)
        x0 = (W - W / z) / 2 * (1 + x)
        y0 = (H - H / z) / 2 * (1 + y)
        return QTransform(z, 0, 0, z, -x0 * z, -y0 * z)

    def set_cache(self, cache):
        self.cache = cache
        cache.frameReady.connect(self._exact_ready)
        cache.changed.connect(self._cache_changed)

    def _cache_changed(self):
        if not self.playing:
            self.sync(self.base_t, force=False)

    def _render_sync(self, t, force):
        """Usa o trecho renderizado se existir. Retorna True se assumiu a imagem."""
        if self.cache is None or not self.cache.enabled or not HAVE_MM:
            return False
        self.cache.focus = t
        i, seg = self.cache.ready_segment_at(t)
        if seg is None:
            return False
        k = i % 2
        sl = self.rslots[k]
        self._drive(sl, seg.path, max(0.0, t - seg.a), 1.0, 1.0, force)
        self.ritems[k].setZValue(56)
        self.ritems[1 - k].setZValue(55)
        # os dois ficam "visíveis" (alguns back-ends só entregam quadros a itens visíveis);
        # o inativo fica transparente
        for it in self.ritems:
            it.setVisible(True)
        self.ritems[k].setOpacity(1.0)
        ready = (sl.pending is None and sl.player.mediaStatus() in
                 (QMediaPlayer.LoadedMedia, QMediaPlayer.BufferedMedia, QMediaPlayer.BufferingMedia))
        o = self.rslots[1 - k]
        # pré-carrega o próximo trecho no outro player
        nxt = self.cache.segments[i + 1] if i + 1 < len(self.cache.segments) else None
        if nxt is not None and nxt.state == "ready" and seg.b - t < 1.5:
            if o.load(nxt.path):
                o.pending = 0
            o.player.pause()
        else:
            o.player.pause()
        # o trecho anterior continua visível até o novo ter imagem (sem piscar)
        self.ritems[1 - k].setOpacity(0.0 if ready else 1.0)
        return True

    def _hide_live(self):
        for it in self.pitems + self.vitems + self.titems:
            it.setVisible(False)
        self.fade_rect.setOpacity(0)

    def _hide_render(self):
        for vi, sl in zip(self.ritems, self.rslots):
            vi.setVisible(False)
            sl.player.pause()

    def _pause_live(self):
        for sl in self.vslots + self.aslots:
            sl.player.pause()

    def _ask_exact(self):
        if self.cache is not None and self.cache.enabled and not self.playing:
            self._exact_t = self.base_t
            self.cache.request_frame(self.base_t)

    def _exact_ready(self, path, t, serial):
        if self.playing or abs(t - self.base_t) > 1e-3:
            return
        pm = QPixmap(path)
        self.exact._key = None
        self._place(self.exact, pm)
        self.exact.setVisible(True)

    def sync(self, t, force=False):
        self.update_geometry()
        self.render_active = self._render_sync(t, force)
        if self.render_active:
            self._pause_live()
            self._hide_live()
            self.exact.setVisible(False)
            self.hint.setVisible(False)
            return
        self._hide_render()
        if force or self.playing:
            self.exact.setVisible(False)
        if not self.playing and force and self.cache is not None and self.cache.enabled:
            self._exact_timer.start()
        self._sync_live(t, force)

    def _sync_live(self, t, force=False):
        act = self._active(t)
        self.hint.setVisible(not self.project.storyline)
        used = set()
        n = len(act)
        for k, (i, c, s) in enumerate(act):
            slot = i % 2
            used.add(slot)
            m = self.project.media[c.media_id]
            lt = min(t - s, c.duration - 0.04)
            alpha = 1.0
            if n == 2 and k == 1 and c.transition > 0:
                alpha = max(0.0, min(1.0, (t - s) / c.transition))
            z = 10 + k
            local = c.src_in + lt * (c.speed if m.kind == "video" else 1.0)
            W, H = self.project.width, self.project.height
            flip = QTransform()
            if c.hflip or c.vflip:
                flip = QTransform(-1 if c.hflip else 1, 0, 0, -1 if c.vflip else 1,
                                  W if c.hflip else 0, H if c.vflip else 0)
            if c.has_motion():
                flip = flip * self._motion_transform(c, (t - s) / max(c.duration, 1e-6), W, H)
            if c.reverse and m.kind == "video":
                local = c.src_out - lt * c.speed
            if m.kind == "image" or not HAVE_MM:
                if HAVE_MM:
                    self.vitems[slot].setVisible(False)
                    self.vslots[slot].player.pause()
                pi = self.pitems[slot]
                fit = c.fit or self.project.fit_mode
                if m.kind == "image":
                    self._set_pixmap(pi, ("img", m.path, fit), lambda m=m: self._pix(m.path), fit)
                else:
                    self._request_frame(slot, m.path, local, force)
                pi.setTransform(flip)
                pi.setZValue(z)
                pi.setOpacity(alpha)
                pi.setVisible(True)
            else:
                self.pitems[slot].setVisible(False)
                vi = self.vitems[slot]
                vi.setAspectRatioMode({"fill": Qt.KeepAspectRatioByExpanding,
                                       "stretch": Qt.IgnoreAspectRatio}.get(c.fit or self.project.fit_mode,
                                                                            Qt.KeepAspectRatio))
                vi.setTransform(flip)
                vi.setZValue(z)
                vi.setOpacity(alpha)
                vi.setVisible(True)
                vol = c.volume * (alpha if k == 1 else (1 - self._alpha_in(act, t)))
                if not self.project.audible("V1"):
                    vol = 0.0
                if c.reverse:
                    vol = 0.0   # som invertido só na exportação
                vol *= self._gain("V1")
                self._drive(self.vslots[slot], self._src(m), local, vol, c.speed, force,
                            scrub=c.reverse)
        for slot in (0, 1):
            if slot not in used:
                self.pitems[slot].setVisible(False)
                if HAVE_MM:
                    self.vitems[slot].setVisible(False)
                    self.vslots[slot].player.pause()
        self._sync_overlay(t, force)
        self._sync_titles(t)
        self._sync_fade(t)
        if HAVE_MM:
            self._sync_audio(t, force)

    def _sync_overlay(self, t, force):
        oc = next((c for c in sorted(self.project.overlay, key=lambda x: (-x.lane, -x.start))
                   if c.start <= t < c.start + c.duration and self.project.visible(f"V{c.lane + 2}")), None)
        pi = self.pitems[2]
        vi = self.vitems[2] if HAVE_MM else None
        if oc is None:
            pi.setVisible(False)
            if vi is not None:
                vi.setVisible(False)
                self.vslots[2].player.pause()
            return
        m = self.project.media[oc.media_id]
        W, H = self.project.width, self.project.height
        lt = t - oc.start
        tr = QTransform()
        if oc.hflip or oc.vflip:
            tr = QTransform(-1 if oc.hflip else 1, 0, 0, -1 if oc.vflip else 1,
                            W if oc.hflip else 0, H if oc.vflip else 0)
        tr = tr * self._motion_transform(oc, lt / max(oc.duration, 1e-6), W, H, overlay=True)
        a = oc.opacity
        if oc.fade_in > 0 and lt < oc.fade_in:
            a *= lt / oc.fade_in
        if oc.fade_out > 0 and oc.duration - lt < oc.fade_out:
            a *= max(0.0, (oc.duration - lt) / oc.fade_out)
        if m.kind == "image" or vi is None:
            if vi is not None:
                vi.setVisible(False)
                self.vslots[2].player.pause()
            if m.kind == "image":
                self._set_pixmap(pi, ("img", m.path), lambda: self._pix(m.path))
            pi.setTransform(tr)
            pi.setZValue(20)
            pi.setOpacity(a)
            pi.setVisible(m.kind == "image")
            return
        pi.setVisible(False)
        vi.setSize(QSizeF(W, H))
        vi.setTransform(tr)
        vi.setZValue(20)
        vi.setOpacity(a)
        vi.setVisible(True)
        local = (oc.src_out - lt * oc.speed) if oc.reverse else (oc.src_in + lt * oc.speed)
        self._drive(self.vslots[2], self._src(m), local, oc.volume * self._gain(f"V{oc.lane + 2}"), oc.speed, force,
                    scrub=oc.reverse)

    @staticmethod
    def _alpha_in(act, t):
        if len(act) == 2:
            i, c, s = act[1]
            if c.transition > 0:
                return max(0.0, min(1.0, (t - s) / c.transition))
        return 0.0

    def _gain(self, track):
        """Ganho da trilha × saída geral (o mixer), como fator linear para a prévia ao vivo."""
        tr = self.project.tracks.get(track, {})
        db = float(tr.get("gain", 0.0) or 0.0) + float(getattr(self.project, "master_gain", 0.0) or 0.0)
        return 0.0 if db <= -59.9 else 10 ** (db / 20.0)

    def set_monitor(self, gain=None, mute=None):
        from .qt import MONITOR
        if gain is not None:
            MONITOR["gain"] = max(0.0, float(gain))
        if mute is not None:
            MONITOR["mute"] = bool(mute)
        for sl in self.vslots + self.aslots + self.rslots:
            try:
                sl.player.reapply_volume()
            except Exception:
                pass

    def _sync_audio(self, t, force):
        while len(self.aslots) < self.project.audio_tracks:
            sl = _Slot(MediaPlayer(self))
            sl.player.mediaStatusChanged.connect(lambda st, s=sl: self._status(s, st))
            self.aslots.append(sl)
        for lane, slot in enumerate(self.aslots):
            if not self.project.audible(f"A{lane + 1}"):
                slot.player.pause()
                continue
            ac = next((c for c in self.project.audio
                       if c.lane == lane and c.start <= t < c.start + c.duration), None)
            if ac:
                m = self.project.media[ac.media_id]
                vol = ac.volume
                lt = t - ac.start
                if ac.fade_in > 0 and lt < ac.fade_in:
                    vol *= lt / ac.fade_in
                rem = ac.duration - lt
                if ac.fade_out > 0 and rem < ac.fade_out:
                    vol *= max(0.0, rem / ac.fade_out)
                if ac.reverse:
                    vol = 0.0
                vol *= self._gain(f"A{lane + 1}")
                self._drive(slot, self._src(m), ac.src_in + lt * ac.speed, vol, ac.speed, force)
            else:
                slot.player.pause()

    def _sync_titles(self, t):
        act = [ti for ti in self.project.titles if ti.start <= t < ti.start + ti.duration
               and ti.text.strip()]
        while len(self.titems) < len(act):
            it = QGraphicsPixmapItem()
            it.setZValue(30)
            it.setTransformationMode(Qt.SmoothTransformation)
            self.scene_.addItem(it)
            self.titems.append(it)
        W, H = self.project.width, self.project.height
        for k, it in enumerate(self.titems):
            if k >= len(act) or self.title_png is None:
                it.setVisible(False)
                continue
            ti = act[k]
            anim = getattr(ti, "animation", "none") or "none"
            lt = t - ti.start
            if anim == "roll":
                path = self.title_png(ti, W, H, roll=True)
                if getattr(it, "_key", None) != ("roll", path):
                    it._key = ("roll", path)
                    it.setPixmap(self._pix(path))
                    it.setOffset(0, 0)
                h = it.pixmap().height()
                it.setPos(0, H - lt / max(ti.duration, 1e-6) * (H + h))
            else:
                path = self.title_png(ti, W, H)
                self._set_pixmap(it, ("title", path), lambda p=path: self._pix(p))
                ad = max(0.2, min(ti.fade * 2 if ti.fade > 0 else 0.6, ti.duration / 2))
                e = 1 - (1 - min(1.0, lt / ad)) ** 3
                dx, dy = {"slide_up": (0, H * 0.12 * (1 - e)), "slide_left": (W * 0.15 * (1 - e), 0),
                          "slide_right": (-W * 0.15 * (1 - e), 0)}.get(anim, (0, 0))
                it.setPos(dx, dy)
            fd = min(ti.fade, ti.duration / 2)
            a = 1.0
            if fd > 0:
                a = min(1.0, lt / fd, (ti.duration - lt) / fd)
            it.setOpacity(max(0.0, a))
            it.setVisible(True)

    def _sync_fade(self, t):
        p = self.project
        a = 0.0
        if p.fade_in > 0 and t < p.fade_in:
            a = 1 - t / p.fade_in
        total = p.duration()
        if p.fade_out > 0 and t > total - p.fade_out:
            a = max(a, 1 - (total - t) / p.fade_out)
        self.fade_rect.setOpacity(max(0.0, min(1.0, a)))

    def _drive(self, slot, path, local_s, volume, speed, force, scrub=False):
        target = int(local_s * 1000)
        self._last_target[id(slot)] = target
        if self.playing and abs(self.rate - 1.0) > 1e-3:
            if self.rate < 0 or speed * self.rate > 4.0:
                scrub = True              # para trás ou muito rápido: busca de quadros, sem som
            else:
                speed = speed * self.rate
        slot.scrub = scrub
        if scrub:   # clipe invertido: anda por busca de quadros, sempre pausado
            slot.player.setVolume(0)
            if slot.load(path):
                slot.pending = target
            elif abs(slot.player.position() - target) > 40:
                slot.player.setPosition(target)
            slot.player.pause()
            return
        slot.player.setVolume(int(max(0, min(100, volume * 100))))
        if abs(slot.player.playbackRate() - speed) > 1e-3:
            slot.player.setPlaybackRate(speed)
        if slot.load(path):
            slot.pending = target
        else:
            pos = slot.player.position()
            if force or abs(pos - target) > DRIFT_MS * max(1.0, speed):
                if slot.player.mediaStatus() in (QMediaPlayer.LoadedMedia, QMediaPlayer.BufferedMedia,
                                                 QMediaPlayer.BufferingMedia, QMediaPlayer.EndOfMedia):
                    slot.player.setPosition(target)
                else:
                    slot.pending = target
        if self.playing:
            if slot.player.state() != QMediaPlayer.PlayingState:
                slot.player.play()
        else:
            slot.player.pause()

    def _status(self, slot, st):
        if st in (QMediaPlayer.LoadedMedia, QMediaPlayer.BufferedMedia) and slot.pending is not None:
            slot.player.setPosition(slot.pending)
            slot.pending = None
            if self.playing and not slot.scrub:
                slot.player.play()
            else:
                # alguns back-ends só mostram o quadro depois de tocar um instante
                slot.player.setMuted(True)
                slot.player.play()
                QTimer.singleShot(80, lambda s=slot: self._settle(s))

    def _settle(self, slot):
        if not self.playing:
            pos = slot.pending if slot.pending is not None else None
            slot.player.pause()
            if pos is None and self._last_target.get(id(slot)) is not None:
                slot.player.setPosition(self._last_target[id(slot)])
        slot.player.setMuted(False)

    # ---------- imagens ----------
    def _pix(self, path):
        pm = self.pixcache.get(path)
        if pm is None:
            pm = QPixmap(path)
            self.pixcache[path] = pm
            if len(self.pixcache) > 64:
                self.pixcache.pop(next(iter(self.pixcache)))
        return pm

    def _set_pixmap(self, item, key, loader, fit="fit"):
        if getattr(item, "_key", None) == key:
            return
        pm = loader()
        item._key = key
        self._place(item, pm, fit)

    def _place(self, item, pm, fit="fit"):
        """Encaixa o pixmap no quadro do projeto conforme o enquadramento."""
        W, H = self.project.width, self.project.height
        item.setPos(0, 0)
        if pm is None or pm.isNull():
            item.setPixmap(QPixmap())
            return
        if fit == "stretch":
            pm = pm.scaled(int(W), int(H), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        elif fit == "fill":
            sc = max(W / pm.width(), H / pm.height())
            pm = pm.scaled(int(pm.width() * sc + 0.5), int(pm.height() * sc + 0.5), Qt.KeepAspectRatio,
                           Qt.SmoothTransformation)
            x, y = (pm.width() - W) // 2, (pm.height() - H) // 2
            pm = pm.copy(int(x), int(y), int(W), int(H))
        elif fit == "blur":
            sc = max(W / pm.width(), H / pm.height())
            small = pm.scaled(max(1, int(pm.width() * sc / 16)), max(1, int(pm.height() * sc / 16)),
                              Qt.KeepAspectRatio, Qt.SmoothTransformation)
            bg = small.scaled(int(W) + 2, int(H) + 2, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
            out = QPixmap(int(W), int(H))
            out.fill(QColor(self.project.bg_color))
            from .qt.QtGui import QPainter
            pa = QPainter(out)
            pa.drawPixmap(int((W - bg.width()) / 2), int((H - bg.height()) / 2), bg)
            sc2 = min(W / pm.width(), H / pm.height())
            fg = pm.scaled(int(pm.width() * sc2), int(pm.height() * sc2), Qt.KeepAspectRatio,
                           Qt.SmoothTransformation)
            pa.drawPixmap(int((W - fg.width()) / 2), int((H - fg.height()) / 2), fg)
            pa.end()
            pm = out
        else:
            sc = min(W / pm.width(), H / pm.height())
            if abs(sc - 1) > 1e-3:
                pm = pm.scaled(int(pm.width() * sc), int(pm.height() * sc), Qt.KeepAspectRatio,
                               Qt.SmoothTransformation)
        item.setPixmap(pm)
        item.setOffset((W - pm.width()) / 2, (H - pm.height()) / 2)

    # ---------- modo alternativo: quadros via ffmpeg ----------
    def _request_frame(self, slot, path, t, force):
        self._grab_req = (slot, path, t)
        if self.playing and not force:
            if not self._grab_busy:
                self._grab_now()
        else:
            self._grab_timer.start()

    def _grab_now(self):
        if not self._grab_req or self._grab_busy:
            return
        slot, path, t = self._grab_req
        self._grab_busy = True
        self._grab_seq += 1
        seq = self._grab_seq
        self._grab_key = slot

        def work():
            data = mediamod.grab_frame(path, t, 960) or b""
            self._bridge.ready.emit(data, seq)
        threading.Thread(target=work, daemon=True).start()

    def _frame_ready(self, data, seq):
        self._grab_busy = False
        if data:
            img = QImage.fromData(data, "JPG")
            it = self.pitems[self._grab_key or 0]
            it._key = ("frame", seq)
            self._place(it, QPixmap.fromImage(img))
