"""Estrutura da janela: painéis, divisórias recolhíveis e layouts que se reorganizam
conforme o modo de tela do sistema de design (micro → ultra)."""
import json

from ..qt.QtCore import Qt, QSettings, QSize, QTimer, pyqtSignal
from ..qt.QtGui import QPainter, QColor, QPen
from ..qt.QtWidgets import (QWidget, QFrame, QSplitter, QSplitterHandle, QVBoxLayout, QHBoxLayout,
                            QLabel, QToolButton, QStackedWidget, QTabBar, QSizePolicy, QMenu)

from .tokens import T, mode_for
from .icons import icon
from .. import theme

PRESETS = {
    "Edição": dict(left=["library", "effects", "transitions", "audiofx", "titles"],
                   right=["inspector", "mixer", "scopes"],
                   sizes={"h": [22, 53, 25], "v": [58, 42]}),
    "Cor": dict(left=["effects", "library"], right=["inspector", "scopes", "mixer"],
                sizes={"h": [16, 50, 34], "v": [66, 34]}),
    "Áudio": dict(left=["audiofx", "library"], right=["mixer", "inspector"],
                  sizes={"h": [22, 46, 32], "v": [42, 58]}),
    "Legendagem": dict(left=["titles", "library"], right=["inspector", "mixer"],
                       sizes={"h": [26, 50, 24], "v": [60, 40]}),
    "Linha do tempo grande": dict(left=["library", "effects", "transitions"], right=["inspector", "mixer"],
                                  sizes={"h": [20, 55, 25], "v": [35, 65]}),
}


class _Handle(QSplitterHandle):
    """Alça visível: pegador ao centro, destaque ao passar o mouse, duplo clique recolhe."""

    def __init__(self, orient, parent):
        super().__init__(orient, parent)
        self.setMouseTracking(True)
        self._hover = False
        self.setToolTip("Arraste para redimensionar · duplo clique para recolher ou restaurar")

    def enterEvent(self, e):
        self._hover = True
        self.update()

    def leaveEvent(self, e):
        self._hover = False
        self.update()

    def paintEvent(self, e):
        c = theme.CURRENT
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        col = QColor(c.get("accent")) if self._hover else QColor(c.get("border", "#353845"))
        p.fillRect(self.rect(), QColor(c.get("win", "#1E2027")))
        p.setPen(QPen(Qt.NoPen))
        p.setBrush(col)
        w, h = self.width(), self.height()
        if self.orientation() == Qt.Horizontal:
            p.drawRoundedRect(int(w / 2 - 1), int(h / 2 - 18), 3, 36, 1.5, 1.5)
        else:
            p.drawRoundedRect(int(w / 2 - 18), int(h / 2 - 1), 36, 3, 1.5, 1.5)

    def mouseDoubleClickEvent(self, e):
        sp = self.splitter()
        idx = sp.indexOf(self)
        sp.toggle_collapse(idx)


class Splitter(QSplitter):
    def __init__(self, orient, name, parent=None):
        super().__init__(orient, parent)
        self.name = name
        self.setChildrenCollapsible(True)
        self._restore = {}
        self.setHandleWidth(T["handle"])
        T.changed.connect(self._tok)     # método ligado: o Qt desconecta sozinho ao destruir

    def _tok(self):
        self.setHandleWidth(T["handle"])

    def createHandle(self):
        return _Handle(self.orientation(), self)

    def toggle_collapse(self, handle_index):
        """Recolhe o painel menor dos dois lados da alça, ou restaura o que estava recolhido."""
        sizes = self.sizes()
        a, b = handle_index - 1, handle_index
        if a < 0 or b >= len(sizes):
            return
        for i in (a, b):
            if sizes[i] == 0 and i in self._restore:
                tot = sizes[a] + sizes[b]
                want = min(self._restore.pop(i), tot - 40)
                sizes[i] = want
                sizes[b if i == a else a] = tot - want
                self.setSizes(sizes)
                return
        # recolhe o lado que não é o visualizador/linha do tempo (o menor)
        i = a if sizes[a] <= sizes[b] else b
        self._restore[i] = sizes[i]
        other = b if i == a else a
        sizes[other] += sizes[i]
        sizes[i] = 0
        self.setSizes(sizes)

    def set_ratios(self, ratios, total=None):
        tot = total or sum(self.sizes()) or (self.width() if self.orientation() == Qt.Horizontal else self.height())
        if tot <= 0 or not ratios:
            return
        s = sum(ratios)
        self.setSizes([int(tot * r / s) for r in ratios])


class PanelGroup(QFrame):
    """Grupo de painéis com abas e botões de maximizar/recolher. Usado em todos os modos."""
    maximizeRequested = pyqtSignal(object)

    def __init__(self, name, parent=None):
        super().__init__(parent)
        self.name = name
        self.keys = []
        self.titles = []
        self.setObjectName("panelGroup")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        self.bar = QWidget()
        bl = QHBoxLayout(self.bar)
        bl.setContentsMargins(4, 2, 4, 2)
        bl.setSpacing(2)
        self.tabs = QTabBar()
        self.tabs.setDrawBase(False)
        self.tabs.setExpanding(False)
        self.tabs.setUsesScrollButtons(True)
        self.tabs.setElideMode(Qt.ElideRight)
        self.max_btn = QToolButton()
        self.max_btn.setIcon(icon("maximize"))
        self.max_btn.setToolTip("Maximizar este painel (`)")
        self.max_btn.setAutoRaise(True)
        bl.addWidget(self.tabs, 1)
        bl.addWidget(self.max_btn)
        self.stack = QStackedWidget()
        lay.addWidget(self.bar)
        lay.addWidget(self.stack, 1)
        self.tabs.currentChanged.connect(self.stack.setCurrentIndex)
        self.max_btn.clicked.connect(lambda: self.maximizeRequested.emit(self))
        self._apply()
        T.changed.connect(self._apply)

    def _apply(self):
        c = theme.CURRENT
        f = self.font()
        f.setPixelSize(T.font_px("label"))
        self.tabs.setFont(f)
        self.bar.setFixedHeight(max(16, T["row"]))
        self.setStyleSheet(f"#panelGroup {{ background: {c.get('panel')}; border: 1px solid {c.get('border')};"
                           f" border-radius: {T['radius']}px; }}")

    def add(self, key, title, widget):
        self.keys.append(key)
        self.titles.append(title)
        self.tabs.addTab(icon(Shell.ICONS.get(key, key)), title)
        self.tabs.setTabToolTip(self.tabs.count() - 1, title)
        self.stack.addWidget(widget)
        self._fit_tabs()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit_tabs()

    def _fit_tabs(self):
        """Com pouca largura, as abas mostram só o ícone (o nome fica na dica)."""
        if not self.keys:
            return
        isz = max(10, T["icon"] - 2)
        self.tabs.setIconSize(QSize(isz, isz))
        need = sum(self.fontMetrics().horizontalAdvance(t) + isz + 28 for t in self.titles)
        compact = need > self.width() - 40
        for i, t in enumerate(self.titles):
            self.tabs.setTabText(i, "" if compact else t)

    def take_all(self):
        out = []
        while self.stack.count():
            w = self.stack.widget(0)
            self.stack.removeWidget(w)
            w.setParent(None)
            out.append(w)
        while self.tabs.count():
            self.tabs.removeTab(0)
        self.keys = []
        self.titles = []
        return out

    def show_key(self, key):
        if key in self.keys:
            self.tabs.setCurrentIndex(self.keys.index(key))
            return True
        return False


class Shell(QWidget):
    """Monta os painéis segundo o modo. Painéis: viewer, timeline, library, effects,
    transitions, audiofx, titles, inspector, scopes."""
    modeChanged = pyqtSignal(str)
    menuRequested = pyqtSignal(object)      # posição global para o menu ☰ no modo micro

    TITLES = {"library": "Biblioteca", "effects": "Efeitos", "transitions": "Transições",
              "audiofx": "Áudio", "titles": "Títulos", "inspector": "Inspetor", "scopes": "Escopos",
              "mixer": "Mixer", "angles": "Ângulos",
              "viewer": "Visualizador", "timeline": "Linha do tempo"}
    ICONS = {k: k for k in ("viewer", "timeline", "library", "effects", "transitions", "audiofx", "titles",
                            "inspector", "scopes", "mixer", "angles")}
    ICONS["audiofx"] = "audio"

    def __init__(self, panels, parent=None):
        super().__init__(parent)
        self.panels = panels                 # key -> QWidget
        self.preset = QSettings("Pou", "Directeur").value("layout/preset", "Edição")
        self.left_keys = list(PRESETS.get(self.preset, PRESETS["Edição"])["left"])
        self.right_keys = list(PRESETS.get(self.preset, PRESETS["Edição"])["right"])
        self.mode = None
        self.root = None
        self.splitters = {}
        self.groups = {}
        self._max = None
        self._lay = QVBoxLayout(self)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setSpacing(0)
        self._resize_timer = QTimer(self, singleShot=True, interval=60)
        self._resize_timer.timeout.connect(self._check_mode)
        self.setMinimumSize(200, 120)

    # ---------- modo ----------
    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.mode is None:
            self._check_mode()
        else:
            self._resize_timer.start()

    def _check_mode(self):
        m = mode_for(self.width(), self.height())
        if m != self.mode:
            if self.mode is not None:
                self.save_sizes()
            self.mode = m
            T.set_mode(m)
            self.build()
            self.modeChanged.emit(m)

    def family(self):
        return {"micro": "micro", "compact": "compact"}.get(self.mode, "full")

    # ---------- construção ----------
    def _detach_all(self):
        for g in self.groups.values():
            g.take_all()
        for w in self.panels.values():
            w.setParent(None)
        if self.root is not None:
            self._lay.removeWidget(self.root)
            self.root.deleteLater()
        self.root = None
        self.splitters = {}
        self.groups = {}
        self._max = None

    def _group(self, name, keys):
        g = PanelGroup(name)
        for k in keys:
            if k in self.panels:
                g.add(k, self.TITLES[k], self.panels[k])
        g.maximizeRequested.connect(self.toggle_maximize)
        self.groups[name] = g
        return g

    def build(self):
        self._detach_all()
        fam = self.family()
        if fam == "micro":
            self.root = self._build_micro()
        elif fam == "compact":
            self.root = self._build_compact()
        else:
            self.root = self._build_full()
        self._lay.addWidget(self.root)
        for k in ("viewer", "timeline"):
            w = self.panels.get(k)
            if w is not None and self.family() != "micro":
                w.setVisible(True)
        self.root.show()
        self.restore_sizes()
        QTimer.singleShot(30, self.restore_sizes)

    def _build_full(self):
        v = Splitter(Qt.Vertical, "v")
        h = Splitter(Qt.Horizontal, "h")
        left = self._group("left", self.left_keys)
        right_keys = list(self.right_keys)
        scopes_col = self.mode in ("wide", "ultra") and "scopes" in right_keys and len(right_keys) > 1
        if scopes_col:
            right_keys.remove("scopes")
        right = self._group("right", right_keys)
        h.addWidget(left)
        h.addWidget(self.panels["viewer"])
        h.addWidget(right)
        if scopes_col:
            h.addWidget(self._group("scopes", ["scopes"]))
        for i in range(h.count()):
            h.setStretchFactor(i, 3 if h.widget(i) is self.panels["viewer"] else 1)
        v.addWidget(h)
        v.addWidget(self.panels["timeline"])
        v.setStretchFactor(0, 3)
        v.setStretchFactor(1, 2)
        self.splitters = {"v": v, "h": h}
        return v

    def _build_compact(self):
        h = Splitter(Qt.Horizontal, "h")
        side = self._group("side", self.left_keys + [k for k in self.right_keys if k not in self.left_keys])
        side.show_key("library")
        v = Splitter(Qt.Vertical, "v")
        v.addWidget(self.panels["viewer"])
        v.addWidget(self.panels["timeline"])
        h.addWidget(side)
        h.addWidget(v)
        h.setStretchFactor(1, 3)
        self.splitters = {"v": v, "h": h}
        return h

    def _build_micro(self):
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        bar = QWidget()
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(2, 1, 2, 1)
        bl.setSpacing(1)
        self.micro_stack = QStackedWidget()
        self.micro_keys = ["viewer", "timeline", "library", "effects", "transitions", "audiofx", "titles",
                           "inspector", "mixer", "angles", "scopes"]
        self.micro_btns = {}
        menu_btn = QToolButton()
        menu_btn.setIcon(icon("menu"))
        menu_btn.setAutoRaise(True)
        menu_btn.setToolTip("Menu")
        menu_btn.clicked.connect(lambda: self.menuRequested.emit(menu_btn.mapToGlobal(menu_btn.rect().bottomLeft())))
        bl.addWidget(menu_btn)
        for k in self.micro_keys:
            if k not in self.panels:
                continue
            self.micro_stack.addWidget(self.panels[k])
            b = QToolButton()
            b.setIcon(icon(self.ICONS[k]))
            b.setToolTip(self.TITLES[k])
            b.setCheckable(True)
            b.setAutoRaise(True)
            b.clicked.connect(lambda _=False, k=k: self.show_panel(k))
            bl.addWidget(b)
            self.micro_btns[k] = b
        bl.addStretch(1)
        isz = max(10, T["icon"])
        for b in [menu_btn] + list(self.micro_btns.values()):
            b.setIconSize(QSize(isz, isz))
            b.setFixedSize(isz + 8, isz + 6)
            b.setStyleSheet("QToolButton { border: none; border-radius: 6px; padding: 1px; }"
                            "QToolButton:checked { background: palette(highlight); }")
        lay.addWidget(bar)
        lay.addWidget(self.micro_stack, 1)
        self.show_panel("viewer")
        return box

    # ---------- painéis ----------
    def show_panel(self, key):
        fam = self.family()
        if fam == "micro":
            if key in self.panels:
                self.micro_stack.setCurrentWidget(self.panels[key])
                for k, b in self.micro_btns.items():
                    b.setChecked(k == key)
            return
        for attempt in (0, 1):
            for g in self.groups.values():
                if g.show_key(key):
                    sp = self.splitters.get("h")
                    if sp is not None:
                        i = sp.indexOf(g)
                        if i >= 0 and sp.sizes()[i] == 0:
                            sp.toggle_collapse(i if i > 0 else 1)
                    return
            # painel fora do layout atual: entra como aba no grupo lateral
            g = self.groups.get("right") or self.groups.get("side")
            if g is None or key not in self.panels or attempt:
                return
            g.add(key, self.TITLES.get(key, key), self.panels[key])
            if g is self.groups.get("right"):
                self.right_keys.append(key)

    def toggle_maximize(self, w=None):
        """Mostra só um painel (ou volta ao layout). Tecla `."""
        if self.family() == "micro":
            return
        if self._max is not None:
            for x, vis in self._max:
                x.setVisible(vis)
            self._max = None
            return
        if w is None:
            return
        keep = set()
        x = w
        while x is not None and x is not self.root:
            keep.add(x)
            x = x.parentWidget()
        hidden = []
        for sp in self.splitters.values():
            for i in range(sp.count()):
                c = sp.widget(i)
                if c not in keep:
                    hidden.append((c, c.isVisible()))
                    c.setVisible(False)
        self._max = hidden

    def apply_preset(self, name):
        if name not in PRESETS:
            return
        self.save_sizes()
        self.preset = name
        QSettings("Pou", "Directeur").setValue("layout/preset", name)
        pr = PRESETS[name]
        self.left_keys, self.right_keys = list(pr["left"]), list(pr["right"])
        self.build()
        QTimer.singleShot(30, lambda: self._ratios(pr["sizes"]))

    def _ratios(self, sizes):
        W, H = max(1, self.width()), max(1, self.height())
        for k, r in sizes.items():
            sp = self.splitters.get(k)
            if sp is not None and k == "h" and sp.count() == 4 and len(r) == 3:
                r = r[:2] + [r[2] * 0.6, r[2] * 0.4]
            if sp is not None and len(r) == sp.count():
                sp.set_ratios(r, W if k == "h" else H)

    # ---------- persistência ----------
    def _key(self):
        return f"layout/{self.preset}/{self.family()}/{self.mode}"

    def _essential(self, w):
        """O visualizador e a linha do tempo nunca podem ficar com tamanho zero."""
        ess = (self.panels.get("viewer"), self.panels.get("timeline"))
        x = w
        if x in ess:
            return True
        return any(e is not None and w.isAncestorOf(e) for e in ess)

    def _sane(self, d):
        for k, sizes in d.items():
            sp = self.splitters.get(k)
            if sp is None or len(sizes) != sp.count():
                return False
            for i, v in enumerate(sizes):
                if v < 40 and self._essential(sp.widget(i)):
                    return False
        return True

    def save_sizes(self):
        if not self.splitters or self.mode is None:
            return
        d = {k: sp.sizes() for k, sp in self.splitters.items()}
        if self._sane(d) and self._max is None:
            QSettings("Pou", "Directeur").setValue(self._key(), json.dumps(d))

    def restore_sizes(self):
        raw = QSettings("Pou", "Directeur").value(self._key(), "")
        try:
            d = json.loads(raw) if raw else None
        except ValueError:
            d = None
        if d and self._sane(d):
            for k, sizes in d.items():
                sp = self.splitters.get(k)
                if sp is not None and len(sizes) == sp.count() and sum(sizes) > 0:
                    sp.setSizes(sizes)
            return
        pr = PRESETS.get(self.preset, PRESETS["Edição"])
        W, H = max(1, self.width()), max(1, self.height())
        if self.family() == "full":
            for k, r in pr["sizes"].items():
                sp = self.splitters.get(k)
                if sp is None:
                    continue
                if k == "h" and sp.count() == 4 and len(r) == 3:
                    r = r[:2] + [r[2] * 0.6, r[2] * 0.4]
                if len(r) == sp.count():
                    sp.set_ratios(r, W if k == "h" else H)
        elif self.family() == "compact":
            self.splitters["h"].set_ratios([30, 70], W)
            self.splitters["v"].set_ratios([55, 45], H)
