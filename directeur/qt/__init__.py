"""Camada de compatibilidade Qt: usa PyQt6 (Qt 6, padrão do pouOS) e recorre ao PyQt5.

Escolha forçada: DIRECTEUR_QT=6 ou DIRECTEUR_QT=5.
Em PyQt6 os enums são "promovidos" (Qt.AlignCenter volta a funcionar ao lado de
Qt.AlignmentFlag.AlignCenter), então o resto do código escreve uma só vez."""
import enum
import importlib
import os

_want = os.environ.get("DIRECTEUR_QT", "").strip()
_order = {"5": ("PyQt5",), "6": ("PyQt6",)}.get(_want, ("PyQt6", "PyQt5"))

API = None
for _name in _order:
    try:
        importlib.import_module(_name + ".QtWidgets")
        # pouOS Légère (i386) traz uma camada que expõe o PyQt5 com o nome PyQt6 para as
        # ferramentas do sistema; por baixo é Qt 5, então o Directeur usa a API do PyQt5.
        if _name == "PyQt6" and not importlib.import_module("PyQt6.QtCore").QT_VERSION_STR.startswith("6"):
            continue
        API = _name
        break
    except Exception:
        continue
if API is None:
    raise ImportError("Directeur precisa do PyQt6 (ou PyQt5).")

QT6 = API == "PyQt6"


def _mod(sub):
    return importlib.import_module(f"{API}.{sub}")


def _promote(mod):
    """Copia os membros dos enums para a classe que os define (só PyQt6)."""
    for name in dir(mod):
        cls = getattr(mod, name, None)
        if not isinstance(cls, type):
            continue
        for attr in list(vars(cls)):
            val = vars(cls)[attr]
            if isinstance(val, type) and issubclass(val, enum.Enum):
                # __members__ inclui os aliases (ex.: AlignCenter = AlignHCenter|AlignVCenter)
                for mname, m in val.__members__.items():
                    if mname not in vars(cls):
                        try:
                            setattr(cls, mname, m)
                        except (AttributeError, TypeError):
                            pass


_core = _mod("QtCore")
_gui = _mod("QtGui")
_widgets = _mod("QtWidgets")
_mm = _mmw = None
try:
    if not os.environ.get("DIRECTEUR_NO_MULTIMEDIA") and not os.environ.get("TESOURA_NO_MULTIMEDIA"):
        _mm = _mod("QtMultimedia")
        _mmw = _mod("QtMultimediaWidgets")
except Exception:
    _mm = _mmw = None

if QT6:
    for _m in (_core, _gui, _widgets, _mm, _mmw):
        if _m is not None:
            _promote(_m)
    # classes que mudaram de módulo e métodos renomeados no Qt 6
    _widgets.QAction = _gui.QAction
    _widgets.QShortcut = _gui.QShortcut
    _widgets.QActionGroup = _gui.QActionGroup
    for _cls in (_widgets.QApplication, _widgets.QDialog, _widgets.QMenu, _core.QCoreApplication,
                 _gui.QGuiApplication, _widgets.QMessageBox, _widgets.QFileDialog,
                 _widgets.QColorDialog, _widgets.QInputDialog):
        if not hasattr(_cls, "exec_"):
            _cls.exec_ = _cls.exec

QT_VERSION = _core.QT_VERSION_STR
PYQT_VERSION = _core.PYQT_VERSION_STR
HAVE_MULTIMEDIA = _mm is not None


def epos(e):
    """Posição (QPointF) de um evento de mouse, roda ou arrastar, em Qt 5 e Qt 6."""
    for meth in ("position", "posF", "pos"):
        f = getattr(e, meth, None)
        if f is not None:
            p = f()
            return _core.QPointF(p)
    return _core.QPointF()


def gpos(e):
    """Posição global (QPoint) de um evento de mouse."""
    f = getattr(e, "globalPosition", None)
    if f is not None:
        return f().toPoint()
    return e.globalPos()


# volume de monitoração (controle do visualizador): vale para todos os players da prévia
MONITOR = {"gain": 1.0, "mute": False}


class MediaPlayer(_core.QObject if _core else object):
    """Player com a mesma interface em Qt 5 e Qt 6 (volume 0..100, setMedia(caminho))."""

    def __init__(self, parent=None, video=False):
        super().__init__(parent)
        if _mm is None:
            raise RuntimeError("QtMultimedia indisponível")
        if QT6:
            self.p = _mm.QMediaPlayer(self)
            self.ao = _mm.QAudioOutput(self)
            self.p.setAudioOutput(self.ao)
        else:
            self.p = _mm.QMediaPlayer(self, _mm.QMediaPlayer.VideoSurface if video else _mm.QMediaPlayer.Flags())
            self.ao = None
        self.mediaStatusChanged = self.p.mediaStatusChanged
        self._vol = 100

    def setMedia(self, path):
        url = _core.QUrl.fromLocalFile(path) if path else _core.QUrl()
        if QT6:
            self.p.setSource(url)
        else:
            self.p.setMedia(_mm.QMediaContent(url) if path else _mm.QMediaContent())

    def setVideoOutput(self, out):
        self.p.setVideoOutput(out)

    def setVolume(self, v):
        v = int(max(0, min(100, v)))
        self._vol = v
        g = 0.0 if MONITOR["mute"] else MONITOR["gain"]
        if QT6:
            self.ao.setVolume(min(1.0, v / 100.0 * g))
        else:
            self.p.setVolume(int(min(100, v * g)))

    def reapply_volume(self):
        self.setVolume(getattr(self, "_vol", 100))

    def volume(self):
        return self._vol

    def setMuted(self, m):
        (self.ao if QT6 else self.p).setMuted(bool(m))

    def state(self):
        return self.p.playbackState() if QT6 else self.p.state()

    def mediaStatus(self):
        return self.p.mediaStatus()

    def position(self):
        return self.p.position()

    def setPosition(self, ms):
        self.p.setPosition(int(ms))

    def playbackRate(self):
        return self.p.playbackRate()

    def setPlaybackRate(self, r):
        self.p.setPlaybackRate(float(r))

    def play(self):
        self.p.play()

    def pause(self):
        self.p.pause()

    def stop(self):
        self.p.stop()

    def errorString(self):
        return self.p.errorString()


if _mm is not None:
    PlayingState = _mm.QMediaPlayer.PlayingState
    LoadedMedia = _mm.QMediaPlayer.LoadedMedia
    BufferedMedia = _mm.QMediaPlayer.BufferedMedia
    BufferingMedia = _mm.QMediaPlayer.BufferingMedia
    EndOfMedia = _mm.QMediaPlayer.EndOfMedia
    GraphicsVideoItem = _mmw.QGraphicsVideoItem
