"""Prévia fiel: renderiza a linha do tempo em trechos, em segundo plano, com o mesmo
motor da exportação. Assim a pré-visualização mostra exatamente o vídeo final."""
import glob
import hashlib
import json
import os
import shutil
import subprocess
import threading
import time

from .qt.QtCore import QObject, QProcess, QTimer, pyqtSignal

from . import __version__
from . import model, render
from .media import cache_dir

PREVIEW_HEIGHTS = {"360p": 360, "540p": 540, "720p": 720}


def preview_dir():
    d = os.path.join(cache_dir(), "preview")
    os.makedirs(d, exist_ok=True)
    return d


class Segment:
    __slots__ = ("a", "b", "key", "path", "state")

    def __init__(self, a, b, key, path, state):
        self.a, self.b, self.key, self.path, self.state = a, b, key, path, state


class PreviewCache(QObject):
    changed = pyqtSignal()
    frameReady = pyqtSignal(str, float, int)   # caminho, tempo, número do pedido
    _frameDone = pyqtSignal(str, float, int, bool)

    def __init__(self, project, parent=None):
        super().__init__(parent)
        self.project = project
        self.enabled = True
        self.height = 360
        self.focus = 0.0
        self.segments = []
        self.proc = None
        self.current = None
        self._tmp = None
        self._debounce = QTimer(self, singleShot=True, interval=700)
        self._debounce.timeout.connect(self.refresh)
        self._frame_serial = 0
        self._frame_busy = False
        self._frame_pending = None
        self._frameDone.connect(self._frame_finished)
        self._cleanup_old()

    # ---------- configuração ----------
    def size(self):
        h = min(self.height, self.project.height)
        w = int(round(self.project.width * h / self.project.height))
        return max(2, w // 2 * 2), max(2, h // 2 * 2)

    def set_enabled(self, on):
        self.enabled = bool(on)
        if not on:
            self.stop()
        self.refresh()

    def set_height(self, h):
        self.height = int(h)
        self.stop()
        self.refresh()

    def invalidate(self):
        """Chamar depois de qualquer edição: recalcula após uma pausa curta."""
        self._debounce.start()

    def clear(self):
        self.stop()
        for f in glob.glob(os.path.join(preview_dir(), "*")):
            try:
                os.remove(f)
            except OSError:
                pass
        self.refresh()

    def _cleanup_old(self, days=7):
        lim = time.time() - days * 86400
        for f in glob.glob(os.path.join(preview_dir(), "*")):
            try:
                if os.path.getmtime(f) < lim:
                    os.remove(f)
            except OSError:
                pass

    # ---------- trechos ----------
    def _key(self, sub, w, h):
        d = sub.to_dict()
        d.pop("markers", None)
        s = d.get("settings", {})
        s.pop("range_in", None)
        s.pop("range_out", None)
        used = {c["media_id"] for c in d["storyline"] + d["audio"] + d["overlay"]}
        d["media"] = [m for m in d["media"] if m["id"] in used]
        stamps = []
        for m in d["media"]:
            try:
                stamps.append(os.path.getmtime(m["path"]))
            except OSError:
                stamps.append(0)
        for c in d["storyline"] + d["audio"] + d["overlay"]:
            c.pop("id", None)
            c.pop("start", None) if c in d["storyline"] else None
            if c.get("lut"):
                try:
                    c["lut_mtime"] = os.path.getmtime(c["lut"])
                except OSError:
                    pass
        for t in d["titles"]:
            t.pop("id", None)
        blob = json.dumps([d, stamps, w, h, __version__, sub.pad_to,
                           [(getattr(t, "cut_in", False), getattr(t, "cut_out", False)) for t in sub.titles]],
                          sort_keys=True, ensure_ascii=False)
        return hashlib.sha1(blob.encode()).hexdigest()

    def refresh(self):
        if not self.enabled or not self.project.storyline and not self.project.overlay:
            self.segments = []
            self.changed.emit()
            return
        w, h = self.size()
        segs = []
        for a, b in model.segment_bounds(self.project):
            sub = model.subproject(self.project, a, b)
            key = self._key(sub, w, h)
            path = os.path.join(preview_dir(), key + ".mp4")
            state = "ready" if os.path.exists(path) else "pending"
            if self.current is not None and self.current.key == key and state != "ready":
                state = "rendering"
            segs.append(Segment(a, b, key, path, state))
        self.segments = segs
        self.changed.emit()
        self._next()

    def segment_index_at(self, t):
        for i, s in enumerate(self.segments):
            if s.a - 1e-6 <= t < s.b - 1e-6:
                return i
        if self.segments and abs(t - self.segments[-1].b) < 0.05:
            return len(self.segments) - 1
        return None

    def ready_segment_at(self, t):
        i = self.segment_index_at(t)
        if i is not None and self.segments[i].state == "ready" and os.path.exists(self.segments[i].path):
            return i, self.segments[i]
        return None, None

    def progress(self):
        if not self.segments:
            return 1.0
        tot = sum(s.b - s.a for s in self.segments)
        ok = sum(s.b - s.a for s in self.segments if s.state == "ready")
        return ok / tot if tot > 0 else 1.0

    # ---------- fila de renderização ----------
    def _pick(self):
        pend = [s for s in self.segments if s.state == "pending"]
        if not pend:
            return None
        ahead = [s for s in pend if s.b > self.focus]
        pool = ahead or pend
        return min(pool, key=lambda s: abs(max(s.a, self.focus) - self.focus))

    def _next(self):
        if not self.enabled or self.proc is not None:
            return
        seg = self._pick()
        if seg is None:
            return
        w, h = self.size()
        sub = model.subproject(self.project, seg.a, seg.b)
        self._tmp = seg.path[:-4] + ".part.mp4"
        try:
            argv, _ = render.build_command(sub, self._tmp, "__preview__", width=w, height=h)
        except Exception:
            seg.state = "error"
            self.changed.emit()
            QTimer.singleShot(0, self._next)
            return
        argv = [a for a in argv]
        i = argv.index("-progress")
        del argv[i:i + 2]
        if shutil.which("nice"):
            argv = ["nice", "-n", "10"] + argv
        self.current = seg
        seg.state = "rendering"
        self.changed.emit()
        self.proc = QProcess(self)
        self.proc.setProcessChannelMode(QProcess.MergedChannels)
        self.proc.finished.connect(self._finished)
        self.proc.start(argv[0], argv[1:])

    def _finished(self, code, status):
        seg, tmp = self.current, self._tmp
        self.proc.deleteLater()
        self.proc = None
        self.current = None
        if code == 0 and tmp and os.path.exists(tmp):
            os.replace(tmp, seg.path)
            for s in self.segments:
                if s.key == seg.key:
                    s.state = "ready"
        else:
            if tmp and os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass
            for s in self.segments:
                if s.key == seg.key:
                    s.state = "error" if code != 0 else "pending"
        self.changed.emit()
        QTimer.singleShot(0, self._next)

    def stop(self):
        if self.proc is not None:
            p = self.proc
            self.proc = None
            try:
                p.finished.disconnect()
            except TypeError:
                pass
            p.kill()
            p.waitForFinished(2000)
            p.deleteLater()
            if self._tmp and os.path.exists(self._tmp):
                try:
                    os.remove(self._tmp)
                except OSError:
                    pass
            if self.current is not None:
                self.current.state = "pending"
            self.current = None

    # ---------- quadro exato (pausado) ----------
    def request_frame(self, t):
        """Gera em segundo plano o quadro exato no tempo t; emite frameReady."""
        self._frame_serial += 1
        self._frame_pending = (t, self._frame_serial)
        if not self._frame_busy:
            self._start_frame()
        return self._frame_serial

    def _start_frame(self):
        if self._frame_pending is None:
            return
        t, serial = self._frame_pending
        self._frame_pending = None
        bounds = model.segment_bounds(self.project)
        seg = next(((a, b) for a, b in bounds if a - 1e-6 <= t < b), bounds[-1] if bounds else None)
        if seg is None:
            return
        a, b = seg
        w, h = self.size()
        out = os.path.join(preview_dir(), f"frame-{serial % 4}.png")
        try:
            sub = model.subproject(self.project, a, b)
            argv = render.build_frame_command(sub, t - a, out, w, h)
        except Exception:
            return
        self._frame_busy = True

        def work():
            ok = subprocess.run(argv, capture_output=True, timeout=120).returncode == 0
            self._frameDone.emit(out, t, serial, ok)
        threading.Thread(target=work, daemon=True).start()

    def _frame_finished(self, path, t, serial, ok):
        self._frame_busy = False
        if ok and serial == self._frame_serial:
            self.frameReady.emit(path, t, serial)
        if self._frame_pending is not None:
            self._start_frame()
