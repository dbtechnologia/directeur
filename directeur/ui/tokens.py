"""Sistema de design do Directeur (padrão pouOS).

Tudo o que tem tamanho na interface (fontes, ícones, espaçamentos, raios, alturas de
trilha, alças de painel) vem daqui. A janela, as ferramentas e os plugins consultam o
modo atual e se reorganizam do 144p (256×144) ao 4K e além.

Modos, pela área útil da janela em pixels lógicos:
    micro     abaixo de 640×400   um painel por vez, barra de ícones, transporte sobreposto
    compact   até 1200×700         visualizador + linha do tempo; demais painéis em gaveta lateral
    standard  até 1800×1000        biblioteca | visualizador | inspetor sobre a linha do tempo
    wide      até 2800×1600        + escopos em coluna própria, inspetor mais largo
    ultra     acima                tipografia e ícones ampliados para 4K sem escala do sistema
"""
from ..qt.QtCore import QSettings, QObject, pyqtSignal

MODES = ("micro", "compact", "standard", "wide", "ultra")
_LIMITS = {"micro": (640, 400), "compact": (1200, 700), "standard": (1800, 1000), "wide": (2800, 1600)}

# valores-base por modo (antes da escala escolhida pelo usuário)
BASE = {
    #            fonte(px) ícone  esp. raio  trilha  cabeç. régua  alça  linha
    "micro":    dict(font=9, icon=14, space=3, radius=6, track=30, header=34, ruler=18, handle=5, row=20),
    "compact":  dict(font=11, icon=16, space=4, radius=8, track=48, header=96, ruler=22, handle=6, row=24),
    "standard": dict(font=12, icon=18, space=6, radius=10, track=64, header=128, ruler=26, handle=7, row=28),
    "wide":     dict(font=13, icon=20, space=8, radius=12, track=72, header=150, ruler=28, handle=8, row=30),
    "ultra":    dict(font=16, icon=26, space=10, radius=16, track=96, header=190, ruler=34, handle=10, row=38),
}
TYPE_SCALE = {"caption": 0.85, "body": 1.0, "label": 0.92, "title": 1.18, "display": 1.6}


def mode_for(w, h):
    for m in ("micro", "compact", "standard", "wide"):
        lw, lh = _LIMITS[m]
        if w < lw or h < lh:
            return m
    return "ultra"


class Tokens(QObject):
    """Estado global do sistema de design. Emite `changed` quando o modo ou a escala mudam."""
    changed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.mode = "standard"
        s = QSettings("Pou", "Directeur")
        self.user_scale = float(s.value("ui_scale", 1.0))     # 0.75 .. 2.0
        self.density = s.value("density", "comfortable")      # compact | comfortable

    def set_mode(self, mode):
        if mode != self.mode:
            self.mode = mode
            self.changed.emit()

    def set_scale(self, sc):
        self.user_scale = max(0.6, min(2.5, float(sc)))
        QSettings("Pou", "Directeur").setValue("ui_scale", self.user_scale)
        self.changed.emit()

    def set_density(self, d):
        self.density = d
        QSettings("Pou", "Directeur").setValue("density", d)
        self.changed.emit()

    def __getitem__(self, key):
        v = BASE[self.mode][key] * self.user_scale
        if self.density == "compact" and key in ("space", "track", "row"):
            v *= 0.8
        return max(1, int(round(v)))

    def font_px(self, role="body"):
        return max(7, int(round(self["font"] * TYPE_SCALE.get(role, 1.0))))

    @property
    def tiny(self):
        return self.mode == "micro"


T = Tokens()
